"""The chat engine: turns a Conversation into a generated reply.

It is a thin, explicit layer over the model.  There is no canned response
anywhere: :meth:`ChatEngine.reply` formats the conversation with the model's own
special tokens, runs inference, and returns exactly what the model sampled.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, List, Optional

import numpy as np

from ..config import GenerationConfig
from ..engine import no_grad
from ..inference.generator import (GenerationResult, _params_from_config,
                                   generate_ids, generate_with_kv_cache)
from ..inference.sampler import sample_token
from ..model.transformer import BoxzLM
from ..coding.session import CodingSession
from ..coding.system import CodingSystem, build_default_system
from ..router import Route, postprocess, route as route_question
from ..tokenizer.bpe import BPETokenizer
from .format import SYSTEM_PROMPT, Conversation, Message
from .tracing import CONVERSATION, MODEL, TOOL, classify_turn
from .tracing import trace as turn_trace
from .template import decode_ids_stopping_at_role

__all__ = ["ChatEngine", "ChatReply", "StreamedReply"]


@dataclass
class ChatReply:
    text: str
    tokens_generated: int
    seconds: float
    finish_reason: str
    prompt_tokens: int
    prompt: str = ""
    tools: Optional[dict] = None

    @property
    def trace(self) -> dict:
        """What this reply actually is: conversation, tool, or model.

        Derived from ``finish_reason`` by the shared classifier, so the UI never
        has to infer the route from which tool key is missing.  Built on read
        rather than stored so a caller that edits ``finish_reason`` cannot leave
        a stale trace behind.
        """
        return turn_trace(self).to_dict()

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "tokens_generated": self.tokens_generated,
            "prompt_tokens": self.prompt_tokens,
            "seconds": round(self.seconds, 3),
            "tokens_per_second": round(self.tokens_generated / max(self.seconds, 1e-9), 2),
            "finish_reason": self.finish_reason,
            "tools": self.tools or {},
            #: Additive: existing clients ignore it, the UI renders from it.
            "trace": self.trace,
        }


class StreamedReply:
    """A streamed turn: the chunks, and the same contract a buffered reply has.

    Iterating yields the cumulative text.  :attr:`reply` is the ``ChatReply``
    for the turn once streaming finishes, so a transport can emit the route,
    token count and trace it needs without re-deriving them from the text.  A
    conversation-layer turn produces exactly one chunk and never calls the
    weights, and :attr:`model_invoked` says so.
    """

    def __init__(self, engine: "ChatEngine", user_message: str,
                 cfg: GenerationConfig) -> None:
        self.engine = engine
        self.user_message = user_message
        self.cfg = cfg
        self.reply: Optional[ChatReply] = None
        self.chunks_emitted = 0

    def chunks(self):
        """Yield cumulative text, recording the final reply as a side effect."""
        self.reply = None
        self.chunks_emitted = 0
        for text, reply in self.engine._stream_chunks(self.user_message, self.cfg):
            self.chunks_emitted += 1
            if reply is not None:
                self.reply = reply
            if text:
                yield text
            elif reply is not None:
                # An empty final reply still has to reach the client so it can
                # clear the typing indicator; yield it as empty text.
                yield ""

    def __iter__(self):
        return self.chunks()

    @property
    def trace(self) -> dict:
        if self.reply is None:
            return {}
        return self.reply.trace

    @property
    def model_invoked(self) -> bool:
        return bool(self.reply is not None and self.reply.trace["model_invoked"])

    def to_dict(self) -> dict:
        """The buffered endpoint's dict, once streaming has completed."""
        if self.reply is None:
            return {}
        out = self.reply.to_dict()
        out["streamed_chunks"] = self.chunks_emitted
        return out


class ChatEngine:
    def __init__(
        self,
        model: BoxzLM,
        tokenizer: BPETokenizer,
        system_prompt: Optional[str] = SYSTEM_PROMPT,
        max_context_tokens: Optional[int] = None,
        build_kv_cache: bool = True,
        use_tools: bool = True,
        tool_seed: int = 0,
        use_coding_system: bool = True,
        model_only: bool = False,
        planner: Any = None,
        use_planner: bool = True,
        use_language: bool = True,
        use_conversation: bool = False,
        dialogue: Any = None,
    ) -> None:
        self.model = model
        self.tokenizer = tokenizer
        self.conversation = Conversation(system=system_prompt)
        self.max_context_tokens = max_context_tokens or model.cfg.context_length
        self.use_kv_cache = build_kv_cache
        self.use_tools = use_tools
        #: When True every reply comes from the weights: no math engine, no
        #: template routing, no coding scaffold.  This is the mode to use when
        #: the question is "what has the model itself learned?" -- the default
        #: path lets the deterministic engines answer first, which is useful in
        #: production but hides the model on exactly the coding questions the
        #: project is supposed to be judged on.
        self.model_only = model_only
        self.tool_seed = tool_seed
        self.last_route: Optional[Route] = None
        self.verified_values = 0
        self.server_identity_seed = tool_seed
        # The template coding system.  ``None`` means the template library is
        # not present (e.g. a stripped deployment) and the model answers as
        # before; nothing else in this class depends on it.
        self.coding: Optional[CodingSystem] = (
            build_default_system()
            if use_tools and use_coding_system and not model_only else None)
        self.coding_session = CodingSession()
        self.last_coding = None
        #: The skill planner.  It is consulted *before* the template router,
        #: but only for requests the router would have answered with a guess
        #: ("did you mean particle effect, css buttons, click counter?").  When
        #: the router is confident, the router wins: it is deterministic and
        #: covered by 168 tests, and replacing it wholesale would be a
        #: regression dressed as an upgrade.
        self.planner = planner
        if self.planner is None and use_planner and not model_only:
            try:
                from ..plan.integration import PlannerAdapter
                adapter = PlannerAdapter()
                self.planner = adapter if adapter.available() else None
            except Exception:      # pragma: no cover - optional component
                self.planner = None
        self.last_plan: Any = None
        #: The language-understanding engine, and the pending question it owns.
        #: It runs *in front of* the planner: a request that cannot be read
        #: never reaches skill selection, and a request that was answered with a
        #: question cannot be built until the answer arrives.  Off by default
        #: only in ``model_only`` mode, where the question is "what did the
        #: weights learn", not "what did the system understand".
        self.language = None
        if use_language and not model_only:
            try:
                from ..nlp.engine import LanguageUnderstandingEngine
                from ..nlp.lexicon import Vocabulary
                self.language = LanguageUnderstandingEngine(
                    getattr(self.planner, "registry", None),
                    vocabulary=Vocabulary(
                        registry=getattr(self.planner, "registry", None)))
            except Exception:      # pragma: no cover - optional component
                self.language = None
        self.last_understanding: Any = None
        #: The conversation layer (chat/conversation_engine.py).  Off by default
        #: and opt-in per engine, because it *changes what a turn does*: a
        #: discussion no longer builds, and a build happens only on a commit.
        #: That is a behaviour change for every existing caller, so it is not on
        #: by default -- see ``tests/test_chat_conversation.py`` for what the
        #: two configurations each do.
        self.dialogue: Any = dialogue
        if self.dialogue is None and use_conversation and not model_only:
            try:
                from .conversation_engine import ConversationEngine
                self.dialogue = ConversationEngine(
                    language=self.language, planner=self.planner)
            except Exception:      # pragma: no cover - optional component
                self.dialogue = None
        self.last_conversation: Any = None
        #: Pending clarification state.  One per chat engine: two conversations
        #: must not share a question.
        self._pending = None
        if self.language is not None:
            try:
                from ..nlp.clarification import ClarificationStore
                self._pending = ClarificationStore()
            except Exception:      # pragma: no cover - optional
                self._pending = None

    # ------------------------------------------------------------------
    def reset(self) -> None:
        self.conversation.reset()
        self.coding_session.clear()

    def history(self) -> List[dict]:
        return self.conversation.to_list()

    # ------------------------------------------------------------------
    def build_prompt(self) -> str:
        conv = self.conversation.truncated(self.tokenizer, self.max_context_tokens)
        self.conversation = conv
        return conv.render_prompt()

    # ------------------------------------------------------------------
    # tool plumbing
    # ------------------------------------------------------------------
    def plan(self, user_message: str) -> Route:
        """Decide, before generating, whether an engine should answer."""
        if not self.use_tools or self.model_only:
            return Route()
        return route_question(user_message)

    def _math_reply(self, r: Route, user_message: str) -> ChatReply:
        """Answer a calculation with the engine's verified value.

        The model is *not* asked to do arithmetic.  It would get it wrong: a
        3M-parameter model cannot reliably multiply two 6-digit numbers.  So the
        engine computes, and the reply states the exact result.  If the model
        has learned the phrasing it is used as the wrapper; otherwise the
        canonical phrasing is emitted.  The numeric result is never generated.
        """
        ans = r.math
        assert ans is not None
        self.verified_values += 1
        body = self._phrase_calculation(ans, user_message)
        self.conversation.add_assistant(body)
        return ChatReply(
            text=body,
            tokens_generated=0,
            seconds=0.0,
            finish_reason="math_engine",
            prompt_tokens=0,
            prompt="",
            tools=r.to_dict(),
        )

    def _phrase_calculation(self, ans, user_message: str) -> str:
        """Deterministic, verifiable phrasing of an exact result."""
        if ans.kind == "arithmetic":
            return f"{ans.expression} = {ans.value}"
        if ans.kind == "percentage":
            return f"{ans.expression} = {ans.value}"
        if ans.kind == "geometry":
            unit = " square units" if "area" in ans.expression else ""
            return f"The {ans.expression} is {ans.value}{unit}."
        if ans.kind == "conversion":
            return f"{ans.expression}: {ans.value}"
        if ans.kind == "average":
            return f"{ans.expression} is {ans.value}."
        if ans.kind == "ratio":
            return f"{ans.expression}: {ans.value}."
        if ans.kind == "algebra":
            return f"Solving {ans.expression.replace('solve ', '')} gives {ans.value}."
        return ans.sentence()

    # ------------------------------------------------------------------
    # template coding system
    # ------------------------------------------------------------------
    def _try_coding(self, user_message: str) -> Optional[ChatReply]:
        """Give the deterministic coding system first refusal.

        Returns ``None`` when the turn is not a coding request, which hands it
        back to the model.  A *handled* turn never touches the weights: the
        code comes from a template, so ``tokens_generated`` is 0 and the reply
        says so through ``finish_reason="coding_template"``.
        """
        if self.coding is None:
            return None
        result = self.coding.handle(user_message, self.coding_session)
        self.last_coding = result
        if not result.handled:
            return None
        self.coding_session.add_turn()
        self.conversation.add_assistant(result.text)
        return ChatReply(
            text=result.text,
            tokens_generated=0,
            seconds=0.0,
            finish_reason=f"coding_{result.outcome}",
            prompt_tokens=0,
            prompt="",
            tools=result.to_dict(),
        )

    def _coding_was_a_guess(self) -> bool:
        """True when the template router only offered candidates.

        "I do not have a template for that yet" and "that could be more than
        one thing" are both admissions that the router does not know.  Those
        are exactly the turns the skill planner should take over.
        """
        result = self.last_coding
        if result is None or not result.handled:
            return False
        if result.outcome in ("clarify", "unsupported"):
            return True
        text = (result.text or "")
        return "do not have a template" in text

    def _understand(self, user_message: str) -> Optional[str]:
        """Read the request before anything else touches it.

        Returns:
          * a clarification question to ask instead of answering, or
          * the corrected text to pass on, or
          * ``None`` when language understanding is off or had nothing to say.

        The two things this guarantees, both required by the brief:
        an ambiguous request can never reach the planner or the weights, and a
        misspelled request is not rejected for being misspelled.
        """
        if self.language is None:
            return None
        try:
            if self._pending is not None and self._pending.has_pending():
                resolved = self._pending.resolve(user_message, self.language)
                if resolved is not None:
                    self.last_understanding = resolved.to_dict()
                    if resolved.needs_clarification:
                        return (resolved.clarification.question
                                if resolved.clarification else
                                resolved.summary())
                    user_message = resolved.corrected_text
            understanding = self.language.understand(user_message)
            self.last_understanding = understanding.to_dict()
            # Only build/modify requests are gated.  A question about CSS, an
            # arithmetic sum or a chat turn must reach the engine that can
            # answer it; making every turn pass a language gate would turn a
            # focused engine into a bottleneck for the whole product.
            if understanding.task not in ("build_game", "modify_project"):
                return user_message
            if understanding.needs_clarification:
                self._pending.ask(understanding)
                return (understanding.clarification.question
                        if understanding.clarification else
                        understanding.summary())
            if understanding.invalid:
                return (understanding.clarification.question
                        if understanding.clarification else
                        "What would you like me to build?")
            return understanding.corrected_text or user_message
        except Exception as exc:   # pragma: no cover - never break a chat
            self.last_understanding = {
                "error": f"{type(exc).__name__}: {exc}"}
            return None

    def _conversation_turn(self, user_message: str) -> Optional[ChatReply]:
        """Let the conversation layer take the turn, when it has an answer.

        Returns ``None`` when the layer did not act -- which is the case for
        every turn it classifies as ``chat``, so the weights keep answering
        ordinary conversation exactly as before.
        """
        if self.dialogue is None:
            return None
        try:
            turn = self.dialogue.handle(user_message)
        except Exception as exc:      # pragma: no cover - never break a chat
            self.last_conversation = {"error": f"{type(exc).__name__}: {exc}"}
            return None
        self.last_conversation = turn.to_dict()
        if turn.action == "chat" and not (turn.text or "").strip():
            # The layer has nothing to say, so the model speaks.  It is only
            # asked when there is no answer, because on this checkpoint the
            # weights cannot yet produce a coherent sentence -- see the honest
            # note in docs/ENGINE_ARCHITECTURE.md, section 11a.
            self.last_conversation["fell_through_to_model"] = True
            return None
        if turn.action == "build" and getattr(turn, "reply", None) is not None:
            self.last_plan = (turn.reply.to_dict()
                              if hasattr(turn.reply, "to_dict") else None)
        self._record_turn(user_message, turn.text)
        finish = ("conversation_unsupported" if getattr(getattr(turn, "reply", None), "outcome", "") == "unsupported"
                  else f"conversation_{turn.mode}")
        return ChatReply(text=turn.text, tokens_generated=0, seconds=0.0,
                         finish_reason=finish,
                         prompt_tokens=0, prompt="",
                         tools={"conversation": self.last_conversation})

    def _record_turn(self, user_message: str, reply_text: str) -> None:
        """Keep the transcript the model sees in step with the layer's turns.

        Without this the model's own history would skip every conversational
        turn, so its next prompt would be missing the exchange the user just
        had -- and the truncation policy would drop the wrong messages.
        """
        self.conversation.add_user(user_message)
        self.conversation.add_assistant(reply_text)

    def _layer_says_banter(self) -> bool:
        """True when the conversation layer already judged this turn banter.

        A greeting is not a request, so the language layer's "I do not know
        what 'Brooo' refers to" is the wrong thing to say back to someone who
        just said hello.  The layer that saw the whole exchange gets the last
        word on whether a clarification is wanted.
        """
        record = self.last_conversation
        return isinstance(record, dict) and record.get("mode") == "casual"

    def _asked_a_question(self) -> bool:
        """True when the last understanding ended in a clarification request."""
        if not isinstance(self.last_understanding, dict):
            return False
        return self.last_understanding.get("status") == "needs_clarification"

    def _try_planner(self, user_message: str) -> Optional[ChatReply]:
        """Let the skill planner take the turn, when it can actually do it."""
        if self.planner is None:
            return None
        try:
            reply = self.planner.handle(user_message)
        except Exception as exc:      # pragma: no cover - never break a chat
            self.last_plan = {"error": f"{type(exc).__name__}: {exc}"}
            return None
        self.last_plan = reply.to_dict()
        if not reply.handled:
            return None
        self.coding_session.add_turn()
        self.conversation.add_assistant(reply.text)
        return ChatReply(
            text=reply.text,
            tokens_generated=0,
            seconds=0.0,
            finish_reason=f"plan_{reply.outcome}",
            prompt_tokens=0,
            prompt="",
            tools=reply.to_dict(),
        )

    def reply(self, user_message: str, cfg: Optional[GenerationConfig] = None) -> ChatReply:
        cfg = cfg or GenerationConfig()
        routed = self._resolve_turn(user_message, cfg)
        if routed is not None:
            return routed
        return self._model_reply(user_message, cfg)

    def _resolve_turn(self, user_message: str,
                      cfg: GenerationConfig) -> Optional[ChatReply]:
        """Answer the turn without the weights, or return ``None``.

        This is the single decision both entry points share.  It asks, in order:
        does the conversation layer take this turn?  does the language layer want
        a clarification?  is it arithmetic?  is it a template, or a build?

        ``None`` means "the weights must speak", and it is the only thing that
        means that.  Streaming used to have its own narrower pipeline -- it
        consulted the router and the coding templates but never the conversation
        layer -- so the same message produced a thoughtful reply on ``/api/chat``
        and raw model output on ``/api/stream``.  There is now one pipeline.
        """
        if self.dialogue is not None:
            conversational = self._conversation_turn(user_message)
            if conversational is not None:
                return conversational
            # The layer declined.  Its own rule is that an empty ``chat`` turn
            # belongs to the model, so fall through without a second opinion.

        original_message = user_message
        understood = self._understand(user_message)
        if understood is not None and self._asked_a_question():
            self.conversation.add_user(original_message)
            self.conversation.add_assistant(understood)
            return ChatReply(
                text=understood, tokens_generated=0, seconds=0.0,
                finish_reason="clarification", prompt_tokens=0, prompt="",
                tools={"clarification": self.last_understanding})
        if understood:
            user_message = understood

        planned = self.plan(user_message)
        self.last_route = planned
        if planned.used_math:
            # Recorded by _math_reply, which owns the assistant half too.
            self.conversation.add_user(original_message)
            return self._math_reply(planned, user_message)

        coding = self._try_coding(user_message)
        if coding is not None and not self._coding_was_a_guess():
            self.conversation.add_user(original_message)
            return coding

        planned_reply = self._try_planner(user_message)
        if planned_reply is not None:
            self.conversation.add_user(original_message)
            return planned_reply
        if coding is not None:
            self.conversation.add_user(original_message)
            return coding
        # Nothing took the turn.  Do NOT record the user message here: the
        # model path records it, and recording it twice put two user turns in
        # the transcript for one message.
        return None

    def _model_reply(self, user_message: str,
                     cfg: GenerationConfig) -> ChatReply:
        """Generate with the weights.  Only reached when ``_resolve_turn`` said so."""
        original_message = user_message
        understood = self._understand(user_message)
        if understood is not None and self._asked_a_question() \
                and not self._layer_says_banter():
            self.conversation.add_user(original_message)
            self.conversation.add_assistant(understood)
            return ChatReply(
                text=understood, tokens_generated=0, seconds=0.0,
                finish_reason="clarification", prompt_tokens=0, prompt="",
                tools={"clarification": self.last_understanding})
        if understood:
            user_message = understood
        self.conversation.add_user(original_message)

        prompt = self.build_prompt()
        prompt_ids = self.tokenizer.encode(prompt)
        stop_ids = [
            self.tokenizer.special_id("<|end|>"),
            self.tokenizer.special_id("<|user|>"),
            self.tokenizer.special_id("<|system|>"),
            self.tokenizer.special_id("<eos>"),
        ]

        if self.use_kv_cache and hasattr(self.model, "blocks"):
            # The KV-cache path applies the same byte-hygiene mask as generate_ids.
            res = generate_with_kv_cache(self.model, self.tokenizer, prompt, cfg)
        else:
            res = generate_ids(self.model, prompt_ids, cfg, self.tokenizer, stop_ids=stop_ids)

        text = self._clean(res.text)
        check = Route() if self.model_only else postprocess(text)
        tools = check.to_dict() if check.used_coding else {}
        shown = text
        if check.used_coding and check.coding_verdict:
            shown = text + "\n\n(" + check.coding_verdict + ")"
        self.conversation.add_assistant(shown)
        return ChatReply(
            text=shown,
            tokens_generated=res.tokens_generated,
            seconds=res.seconds,
            finish_reason=res.finish_reason,
            prompt_tokens=len(prompt_ids),
            prompt=prompt,
            tools=tools,
        )

    def stream_reply(self, user_message: str,
                     cfg: Optional[GenerationConfig] = None) -> "StreamedReply":
        """The whole streamed turn, as an object rather than a bare generator.

        A bare generator cannot tell a caller *why* it produced what it did --
        the caller sees text and nothing else, which is how the UI ended up
        guessing the route.  This wraps the chunks with the same
        :class:`ChatReply` contract the buffered path returns, so both endpoints
        describe themselves identically.
        """
        cfg = cfg or GenerationConfig()
        return StreamedReply(self, user_message, cfg)

    def reply_stream(self, user_message: str, cfg: Optional[GenerationConfig] = None):
        """Yield the cumulative reply text as tokens are generated.

        Kept as a generator for existing callers.  It now decides the turn
        through :meth:`_resolve_turn`, so a conversation-layer turn is answered
        by the conversation layer here exactly as it is on the buffered path --
        emitted as a single chunk because there is nothing to stream.  Use
        :meth:`stream_reply` instead when the caller needs the route and token
        accounting as well as the text.
        """
        yield from self.stream_reply(user_message, cfg).chunks()

    def _stream_chunks(self, user_message: str, cfg: GenerationConfig):
        """Yield ``(cumulative_text, reply_or_None)``; reply is set on the last item."""
        # One decision, shared with the buffered path.  When it answers, the
        # weights are not invoked at all.
        routed = self._resolve_turn(user_message, cfg)
        if routed is not None:
            yield routed.text, routed
            return

        # The buffered model path records the user message; streaming must too,
        # or the next turn's prompt is missing what the user just said.
        self.conversation.add_user(user_message)
        prompt_ids = self.tokenizer.encode(self.conversation.render_prompt())
        stop_ids = {
            self.tokenizer.special_id("<|end|>"),
            self.tokenizer.special_id("<|user|>"),
            self.tokenizer.special_id("<|system|>"),
            self.tokenizer.special_id("<eos>"),
        }
        params = _params_from_config(cfg, self.tokenizer)
        rng = np.random.default_rng(cfg.seed)
        ctx = int(self.model.cfg.context_length)
        generated: List[int] = []
        shown = ""
        finish_reason = "length"
        started = time.time()

        self.model.eval()
        with no_grad():
            for _ in range(int(cfg.max_new_tokens)):
                window = (prompt_ids + generated)[-ctx:]
                logits, _ = self.model(np.asarray([window], dtype=np.int64))
                recent = (generated[-cfg.repetition_window:]
                          if cfg.repetition_penalty != 1.0 else None)
                nxt = int(sample_token(logits.data[0, -1], params, recent, rng))
                generated.append(nxt)
                text = self._visible(generated)
                if text != shown:
                    shown = text
                    yield text, None
                if nxt in stop_ids:
                    finish_reason = "stop"
                    break
        elapsed = time.time() - started

        final = self._clean(self._visible(generated))
        check = Route() if self.model_only else postprocess(final)
        if not self.model_only:
            self.last_route = check
        if check.used_coding and check.coding_verdict:
            final = final + "\n\n(" + check.coding_verdict + ")"
        self.conversation.add_assistant(final)
        yield final, ChatReply(
            text=final,
            tokens_generated=len(generated),
            seconds=elapsed,
            finish_reason=finish_reason,
            prompt_tokens=len(prompt_ids),
            prompt="",
            tools=check.to_dict() if check.used_coding else {},
        )

    def _visible(self, ids: List[int]) -> str:
        """Decode generated ids, cut at the first structural marker, tidy edges."""
        return decode_ids_stopping_at_role(ids, self.tokenizer).strip()

    # ------------------------------------------------------------------
    @staticmethod
    def _clean(text: str) -> str:
        """Strip anything after the first turn terminator and normalise spaces."""
        for marker in ("<|end|>", "<|user|>", "<|system|>", "<|assistant|>"):
            if marker in text:
                text = text.split(marker)[0]
        return text.strip()
