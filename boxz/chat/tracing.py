"""One place that says what a reply *is*.

Two callers produce replies -- ``ChatEngine.reply`` and
``ChatEngine.reply_stream`` -- and a third reads them: the demo UI.  Before this
module there was no shared vocabulary, so the UI inferred "the model answered"
from the absence of ``tools.used_math``.  That inference is wrong for every
conversation-layer turn, because those reply with ``tools.conversation`` and no
``used_math`` key at all, and it is wrong for a planner turn, which is a tool
route that is not math.  The UI said "model" for both.

The fix is not a better guess in the UI; it is for the engine to *state* what
happened.  :func:`classify_turn` derives the answer from the ``finish_reason``
the reply already carries, which is the engine's own contract, so there is no
second source of truth to drift.  :func:`trace` then builds the payload the UI
renders, including whether the weights were invoked and how many tokens they
actually produced -- reported as ``None`` when the reply did not run them,
rather than as a zero that looks like a measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Optional

#: Every reply is exactly one of these.  The names are the UI's vocabulary and
#: the tests' vocabulary, so a new route has to be added here to be rendered.
CONVERSATION = "conversation"
TOOL = "tool"
MODEL = "model"

#: ``finish_reason`` prefixes the engine sets, and the route each belongs to.
#: ``conversation_<mode>`` is emitted only by the conversation layer; a planner
#: or template turn is a tool; everything else came out of the weights.
_CONVERSATION_PREFIX = "conversation_"
_TOOL_PREFIXES = ("plan_", "coding_", "clarification")
_TOOL_EXACT = {"math_engine"}

#: The tools dict key each route uses, so a caller does not have to know both.
_TOOL_KEYS = ("conversation", "clarification", "used_math", "used_coding")


def classify_turn(finish_reason: Optional[str],
                  tools: Optional[Dict[str, Any]] = None) -> str:
    """Return :data:`CONVERSATION`, :data:`TOOL` or :data:`MODEL`.

    ``finish_reason`` decides it.  ``tools`` is only consulted to catch a caller
    that built a reply by hand without a recognisable reason -- and it is
    consulted by *presence of a tool payload*, never by its absence, because the
    absence of one tool says nothing about whether another ran.
    """
    reason = (finish_reason or "").strip()
    if reason.startswith(_CONVERSATION_PREFIX):
        return CONVERSATION
    if reason in _TOOL_EXACT or reason.startswith(_TOOL_PREFIXES):
        return TOOL
    if not reason and isinstance(tools, dict) and any(k in tools for k in _TOOL_KEYS):
        return TOOL
    return MODEL


@dataclass
class TurnTrace:
    """What the UI is allowed to say about a reply, and nothing more."""

    #: conversation | tool | model
    source: str = MODEL
    #: The engine's own reason, verbatim.  Never rewritten.
    finish_reason: str = ""
    #: True only when the weights generated this reply.
    model_invoked: bool = False
    #: Tokens the weights produced, or ``None`` when they did not run.  ``None``
    #: is the honest value: a conversation turn generating 0 tokens is not a
    #: measurement of anything, and rendering "0 tokens" invites the reader to
    #: think it was.
    tokens_generated: Optional[int] = None
    #: Prompt tokens, same rule.
    prompt_tokens: Optional[int] = None
    #: Wall-clock seconds spent, or ``None`` if the engine did not time it.
    seconds: Optional[float] = None
    #: The tool payload's own name (``conversation``, ``clarification``, ...).
    tool: str = ""
    #: The conversation layer's action (``chat``/``ask``/``proceed``/``build``).
    conversation_action: str = ""
    #: Set when the conversation layer *also* ran the planner.  A build handoff
    #: is honestly both: the layer decided to build, and a tool composed it.  The
    #: UI needs to show the handoff, not pick one of the two.
    handoff_outcome: str = ""
    #: A short human sentence for the trace line.  Built here so the UI and the
    #: tests render the same words.
    summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "finish_reason": self.finish_reason,
            "model_invoked": self.model_invoked,
            "tokens_generated": self.tokens_generated,
            "prompt_tokens": self.prompt_tokens,
            "seconds": self.seconds,
            "tool": self.tool,
            "conversation_action": self.conversation_action,
            "handoff_outcome": self.handoff_outcome,
            "summary": self.summary,
        }


def trace(reply: Any) -> TurnTrace:
    """Build the trace for a ``ChatReply``-shaped object.

    Written against the four fields it needs rather than the class, so a streamed
    reply and a buffered one can be described by the same function.
    """
    finish_reason = str(getattr(reply, "finish_reason", "") or "")
    tools = getattr(reply, "tools", None) or {}
    source = classify_turn(finish_reason, tools)
    model_invoked = source == MODEL

    tool_name = ""
    action = ""
    handoff = ""
    if source == CONVERSATION:
        record = tools.get("conversation") if isinstance(tools, dict) else None
        if isinstance(record, dict):
            action = str(record.get("action") or "")
        plan = record.get("reply") if isinstance(record, dict) else None
        if action == "build" or isinstance(plan, dict):
            tool_name = "conversation+planner"
            if isinstance(plan, dict) and plan.get("outcome"):
                handoff = str(plan["outcome"])
        else:
            tool_name = "conversation"
    elif source == TOOL:
        for key in _TOOL_KEYS:
            if isinstance(tools, dict) and key in tools:
                tool_name = key
                break
        if not tool_name:
            # A tool route whose payload is empty still ran a tool; name it by
            # the reason rather than claiming the model spoke.
            tool_name = finish_reason.split("_")[0] or "tool"

    # Only a model reply has token counts worth showing.  A routed reply reports
    # None so nothing downstream can print a fabricated zero.
    tokens = int(getattr(reply, "tokens_generated", 0) or 0) if model_invoked else None
    prompt_tokens = (int(getattr(reply, "prompt_tokens", 0) or 0)
                     if model_invoked else None)
    seconds = float(getattr(reply, "seconds", 0.0) or 0.0) if model_invoked else None

    return TurnTrace(
        source=source,
        finish_reason=finish_reason,
        model_invoked=model_invoked,
        tokens_generated=tokens,
        prompt_tokens=prompt_tokens,
        seconds=seconds,
        tool=tool_name,
        conversation_action=action,
        handoff_outcome=handoff,
        summary=_summarise(source, finish_reason, tool_name, action, tokens,
                           handoff),
    )


def _summarise(source: str, finish_reason: str, tool: str, action: str,
               tokens: Optional[int], handoff: str = "") -> str:
    if source == CONVERSATION:
        mode = finish_reason[len(_CONVERSATION_PREFIX):] or "chat"
        base = f"conversation layer · {mode}"
        if action and action != mode:
            base = f"{base} · {action}"
        if handoff:
            # "build: verified" -- the layer handed off and the planner says
            # the artifact passed its own checks.  Two facts, both true.
            base = f"{base} → planner {handoff}"
        return base
    if source == TOOL:
        return f"tool route · {tool or finish_reason}" if finish_reason \
            else f"tool route · {tool}"
    if tokens is None:
        return "model"
    return f"model · {tokens} tokens"


def summarise_sources(traces: Iterable[TurnTrace]) -> Dict[str, int]:
    """Counts by source, for a status panel or a test assertion."""
    counts = {CONVERSATION: 0, TOOL: 0, MODEL: 0}
    for item in traces:
        counts[item.source] = counts.get(item.source, 0) + 1
    return counts
