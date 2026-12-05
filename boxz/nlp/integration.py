"""Where the Language Understanding Engine joins the request pipeline.

The pipeline the brief specifies is:

    User Input -> LUE -> Clarification Check -> Structured Meaning
               -> Decision Engine -> Skill Composer -> Execution -> Testing

This module is the first arrow.  It sits *in front of* ``DecisionEngine``, and
it is deliberately thin: it interprets, it asks, or it passes the corrected text
on.  It never chooses skills -- that stays with the planner, because a language
layer that also plans is two systems disagreeing about what a skill is.

Three integration decisions worth stating, because the existing architecture
forced them:

1. **The planner's own ``understand()`` is not replaced.**  ``DecisionEngine``
   still calls ``boxz.plan.understanding.understand()``.  What changes is that
   it now receives *corrected* text and a structured meaning, so the same
   deterministic rules see better input.  Replacing that module would have
   rewritten working architecture, which the brief forbids.

2. **Clarification blocks before the planner runs.**  A pending question means
   no plan is proposed.  The brief is explicit that the neural model must not
   bypass a clarification state, and the simplest way to guarantee that is to
   never call it until the state is resolved.

3. **Negations and user names are forwarded explicitly.**  A ``don't add
   enemies`` survives as ``negated_requirements=["enemies"]``, and a name the
   user typed survives as an entity with ``preserved`` set, rather than being
   recovered by the planner from prose it was never told to look for.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional

from .clarification import ClarificationStore
from .engine import LanguageUnderstandingEngine
from .schema import STATUS_CLARIFY, STATUS_INVALID, STATUS_READY, StructuredUnderstanding

__all__ = ["LanguageFirstPipeline", "LanguageTurn"]


@dataclass
class LanguageTurn:
    """One turn's outcome, with everything a caller or a test needs."""

    understanding: StructuredUnderstanding
    #: "ask" when the user must answer, "proceed" when the planner may run,
    #: "invalid" when the request could not be read at all.
    action: str = "proceed"
    text: str = ""
    #: The planner's reply, when one was produced.
    reply: Any = None
    resolved_from: str = ""

    @property
    def asks(self) -> bool:
        return self.action == "ask"

    def to_dict(self) -> dict:
        return {"action": self.action, "text": self.text,
                "resolved_from": self.resolved_from,
                "understanding": self.understanding.to_dict(),
                "reply": (self.reply.to_dict() if hasattr(self.reply, "to_dict")
                          else None)}


class LanguageFirstPipeline:
    """LUE in front of an existing planner, without rewriting the planner."""

    def __init__(self, engine: LanguageUnderstandingEngine,
                 planner: Any = None,
                 store: Optional[ClarificationStore] = None) -> None:
        self.engine = engine
        self.planner = planner
        #: One store per pipeline: two conversations must not share a question.
        self.store = store or ClarificationStore()
        self._project_id = ""

    # ------------------------------------------------------------------
    def handle(self, message: str,
               context: Optional[Mapping[str, Any]] = None,
               project_id: str = "") -> LanguageTurn:
        """Run one user turn through understanding, then planning."""
        if project_id:
            self._project_id = project_id
        ctx = dict(context or {})

        # A pending question takes precedence: the next message is an answer.
        pending = self.store.pending()
        if pending is not None:
            resolved = self.store.resolve(message, self.engine, context=ctx,
                                          project_id=self._project_id)
            if resolved is not None:
                # An answer that still cannot be understood is asked about
                # again -- it is not silently turned into a build.
                if resolved.status != STATUS_CLARIFY:
                    return self._finish(resolved, ctx,
                                        resolved_from=pending.original_request)
                # The "answer" did not resolve anything.  If it reads as a
                # complete request in its own right, it is a new request and the
                # stale question must be dropped; otherwise it is a genuine
                # failed answer and deserves a re-ask, never silence.
                own = self.engine.understand(message, context=ctx)
                if own.status == STATUS_READY and (
                        own.implied_skills or own.entities):
                    self.store.clear()
                    return self._finish(own, ctx)
                # keep the question outstanding so an answer is still possible
                self.store.ask(resolved, project_id=self._project_id)
                return self._finish(resolved, ctx,
                                    resolved_from=pending.original_request)

        understanding = self.engine.understand(message, context=ctx)
        return self._finish(understanding, ctx)

    # ------------------------------------------------------------------
    def _finish(self, understanding: StructuredUnderstanding,
                ctx: Dict[str, Any], resolved_from: str = "") -> LanguageTurn:
        if understanding.status == STATUS_CLARIFY:
            self.store.ask(understanding, project_id=self._project_id)
            return LanguageTurn(understanding=understanding, action="ask",
                                text=understanding.clarification.question
                                if understanding.clarification else
                                understanding.summary(),
                                resolved_from=resolved_from)

        if understanding.status == STATUS_INVALID:
            question = (understanding.clarification.question
                        if understanding.clarification else
                        understanding.summary())
            return LanguageTurn(understanding=understanding, action="ask",
                                text=question, resolved_from=resolved_from)

        if self.planner is None:
            return LanguageTurn(understanding=understanding, action="proceed",
                                text=understanding.summary(),
                                resolved_from=resolved_from)

        # The planner gets the corrected text plus a context that carries the
        # engine's reading.  It keeps its own understanding step; the extra
        # fields are additive, so nothing that worked before changes behaviour.
        planner_context = dict(ctx)
        planner_context["lue"] = understanding.to_dict(include_trace=False)
        planner_context.setdefault(
            "negated_requirements", list(understanding.negated_requirements))
        planner_context.setdefault(
            "preserved_terms", list(understanding.preserved_terms))

        reply = self.planner.handle(understanding.corrected_text,
                                    planner_context)
        return LanguageTurn(understanding=understanding, action="proceed",
                            text=getattr(reply, "text", ""), reply=reply,
                            resolved_from=resolved_from)

    # ------------------------------------------------------------------
    def acknowledge(self, turn: LanguageTurn) -> str:
        """A short, natural acknowledgement of a clear request.

        The brief asks Boxz to briefly say what it understood and then proceed.
        It must not expose confidence numbers, skill ids or JSON -- those are
        for ``turn.understanding.to_dict()``, which is a developer surface.
        """
        if turn.action == "ask":
            return turn.text
        u = turn.understanding
        text = u.corrected_text.strip()
        if text:
            text = text[0].upper() + text[1:]
            if not text.endswith((".", "!", "?")):
                text += "."
            return f"Got it -- {text}"
        return "Got it."

    # ------------------------------------------------------------------
    def clear(self) -> None:
        """Drop any pending question (new project, or the user cancelled)."""
        self.store.clear()
