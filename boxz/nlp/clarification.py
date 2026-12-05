"""Clarification as real conversation state.

A question is only useful if the answer lands somewhere.  This module keeps the
pending question, the request that caused it, and the candidate readings, so
that a bare "two different queens" can be resolved against the original request
instead of being read as a new one.

Two failure modes it is built to prevent, both named in the brief:

1. **Stale state leaking into a later project.**  Every entry records the
   project it belongs to.  When the project changes, the pending question is
   dropped rather than applied to the wrong game.
2. **The answer being treated as a new request.**  ``resolve()`` folds the
   answer into the stored request and returns the *merged* understanding.

State is in-memory and owned by the caller, not global: two conversations in one
process must not share a pending question.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .schema import StructuredUnderstanding

__all__ = ["PendingClarification", "ClarificationStore"]


@dataclass
class PendingClarification:
    """One unanswered question and everything needed to use the answer."""

    question: str
    original_request: str
    ambiguity_type: str
    options: List[str] = field(default_factory=list)
    #: The understanding that could not be completed.  Serialised so it can be
    #: persisted by the caller if it wants to.
    understanding: Dict[str, Any] = field(default_factory=dict)
    #: The project the question was asked about, used to detect staleness.
    project_id: str = ""
    created: float = field(default_factory=time.time)
    #: How many times this request has been asked about.  A user who has been
    #: asked twice deserves a different response, not the same question again.
    ask_count: int = 1

    def to_dict(self) -> dict:
        return {"question": self.question,
                "original_request": self.original_request,
                "ambiguity_type": self.ambiguity_type,
                "options": list(self.options),
                "understanding": dict(self.understanding),
                "project_id": self.project_id,
                "created": self.created,
                "ask_count": self.ask_count}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PendingClarification":
        return cls(**{k: data[k] for k in data
                      if k in cls.__dataclass_fields__})


class ClarificationStore:
    """Holds at most one pending question per conversation."""

    def __init__(self) -> None:
        self._pending: Optional[PendingClarification] = None

    # ------------------------------------------------------------------
    def ask(self, understanding: StructuredUnderstanding,
            project_id: str = "") -> PendingClarification:
        """Record that a question was asked about this understanding."""
        clarification = understanding.clarification
        question = clarification.question if clarification else ""
        previous = self._pending
        count = 1
        if previous and previous.original_request == understanding.raw_input:
            count = previous.ask_count + 1
        self._pending = PendingClarification(
            question=question,
            original_request=understanding.raw_input,
            ambiguity_type=(clarification.ambiguity_type if clarification else ""),
            options=list(clarification.options) if clarification else [],
            understanding=understanding.to_dict(),
            project_id=project_id,
            ask_count=count)
        return self._pending

    def pending(self) -> Optional[PendingClarification]:
        return self._pending

    def has_pending(self) -> bool:
        return self._pending is not None

    def clear(self) -> None:
        self._pending = None

    # ------------------------------------------------------------------
    def is_stale(self, project_id: str) -> bool:
        """True when the pending question belongs to a different project.

        A question about the previous game must never be answered by events in
        the new one, so a changed project id invalidates it.
        """
        if self._pending is None:
            return False
        if not self._pending.project_id:
            return False
        return self._pending.project_id != project_id

    def resolve(self, answer: str, engine: Any,
                context: Optional[Dict[str, Any]] = None,
                project_id: str = "") -> Optional[StructuredUnderstanding]:
        """Interpret ``answer`` against the pending request.

        Returns ``None`` when there is nothing pending (so the caller can treat
        the text as an ordinary request) or when the question is stale.
        """
        pending = self._pending
        if pending is None:
            return None
        if self.is_stale(project_id):
            self._pending = None
            return None

        stored = StructuredUnderstanding.from_dict(pending.understanding)
        self._pending = None           # one question, one answer

        # The stored ambiguities are what the answer resolves.  Do not re-derive
        # them by re-reading the request: by now the engine may have learned the
        # disputed names as user vocabulary (which it must, so they survive
        # later turns), and a second reading would no longer see them as unknown
        # -- so the engine would silently conclude there was nothing to resolve.
        # That re-derivation made the answer depend on which order the user's
        # turns happened to arrive in.
        if not stored.ambiguities:
            stored.ambiguities = list(engine.understand(
                pending.original_request, context=context).ambiguities)
        if not stored.clarification and pending.question:
            from .schema import Clarification as _Clarification
            stored.clarification = _Clarification(
                question=pending.question,
                ambiguity_type=pending.ambiguity_type,
                original_request=pending.original_request,
                options=list(pending.options))
        return engine.understand(answer, context=context, pending=stored)
