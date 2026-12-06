"""What a conversation remembers, and why it is not "append everything".

The chat engine already keeps the literal transcript (``chat.format.Conversation``)
and truncates it to fit the context window.  That is the right thing for replaying
a dialogue and the wrong thing for *remembering* one: the oldest turns are
dropped first, which is exactly where a decision the user made twenty turns ago
lives, and every turn costs prompt tokens whether or not it is relevant.

This module is the second, structured half:

``recent``     the last few turns, verbatim, for local coherence
``records``    typed items with a source: a confirmed decision, a temporary
               idea, an open question, a stated preference, a project fact
``retrieval``  scored lookup, so a turn only carries the records that bear on it

Three properties the brief asks for and this module enforces:

**A source on everything.**  Each record names the turn it came from and the
user's own words.  A summary you cannot trace is a claim, not a memory.

**A decision is not an idea.**  ``confirmed`` records are decisions the user
stated or agreed to; ``idea`` records are possibilities that were floated.  The
two are never merged, and only confirmed decisions are ready to build from.

**Superseding keeps history.**  When the user changes their mind, the old record
becomes ``superseded`` with a pointer to what replaced it.  It stops being
current and stays retrievable: "you said a dragon earlier" is a useful thing for
Boxz to be able to say, and silently deleting it would make the change
invisible.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "MemoryKind",
    "MemoryItem",
    "MemoryStore",
    "RECENT_TURNS",
    "STOPWORDS",
]

#: The kinds of thing worth remembering.  Deliberately a closed set: an
#: open-ended tag list becomes a pile of one-off labels nobody can query.
MemoryKind = str
KINDS = (
    "topic",        # what the conversation is about
    "decision",     # a confirmed choice ("the villain is a dragon")
    "idea",         # a possibility, not a commitment ("what about lasers?")
    "question",     # something the user was asked or asked, still unanswered
    "preference",   # how the user wants things ("keep it 2D", "make it hard")
    "fact",         # project context ("it is a platformer with 3 enemies")
    "superseded",   # a decision that a later turn replaced
)

#: How many verbatim turns are kept.  Small on purpose: the transcript is for
#: local coherence ("instead", "yes"), not for remembering decisions -- that is
#: what the records are for.
RECENT_TURNS = 12

#: Words that carry no retrieval signal.  Without this, "make it a robot
#: instead" scores against every record containing "make" or "it" and retrieves
#: the whole conversation.
STOPWORDS = frozenset("""
a an the and or but if then than that this these those it its it's i i'm im me
my we our you your he she they them his her their is are was were be been being
do does did doing done have has had having will would can could should may might
make makes made making get gets got let lets let's just also very really so too
of to in on at for with without from by as about into over under again more most
some any no not now new old what which who whom when where why how
""".split())

_TOKEN_RE = re.compile(r"[a-z0-9']+")


def _terms(text: str) -> List[str]:
    """Content terms of a string, for overlap scoring."""
    out: List[str] = []
    for word in _TOKEN_RE.findall((text or "").lower()):
        word = word.strip("'")
        if not word or word in STOPWORDS or len(word) < 3:
            continue
        if word not in out:
            out.append(word)
    return out


@dataclass
class MemoryItem:
    """One remembered thing, with where it came from and whether it still holds.

    ``slot`` is what makes supersession possible: "the villain" is a slot that
    can hold one value at a time, so a new value replaces the old one instead of
    sitting beside it.  Items with no slot (a preference, an open question) are
    never superseded by each other.
    """

    id: str
    kind: MemoryKind
    text: str
    #: The user's own words, kept so the record can be shown back verbatim.
    source_text: str = ""
    turn: int = 0
    slot: str = ""
    value: str = ""
    #: True when the user stated it rather than Boxz inferring it.
    confirmed: bool = True
    #: Id of the item that replaced this one, for ``superseded`` records.
    superseded_by: str = ""
    #: Relevance to the current project (0-1).  Project facts start high.
    importance: float = 0.5
    #: The project this record belongs to ("adventure").  Empty when the record
    #: is about the conversation rather than one build.  Used to stop a decision
    #: about one project following the user to another.
    project: str = ""
    created: float = field(default_factory=time.time)

    # ------------------------------------------------------------------
    @property
    def current(self) -> bool:
        return self.kind != "superseded"

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "text": self.text,
                "source_text": self.source_text, "turn": self.turn,
                "slot": self.slot, "value": self.value,
                "confirmed": self.confirmed,
                "superseded_by": self.superseded_by,
                "importance": round(self.importance, 3),
                "project": self.project,
                "created": self.created}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MemoryItem":
        return cls(**{k: v for k, v in (data or {}).items()
                      if k in cls.__dataclass_fields__})

    def render(self) -> str:
        mark = "" if self.current else " (superseded)"
        return f"{self.kind}: {self.text}{mark}"


class MemoryStore:
    """Typed records plus a bounded recent-turn buffer, with scored retrieval.

    The store is owned by one conversation.  Nothing here is global: two chats
    in one process must not remember each other, the same reason
    :class:`~boxz.nlp.clarification.ClarificationStore` is per-conversation.
    """

    def __init__(self, recent_limit: int = RECENT_TURNS) -> None:
        self.recent_limit = recent_limit
        #: ``(role, text, turn)`` for the last few turns.
        self.recent: List[Tuple[str, str, int]] = []
        self.records: List[MemoryItem] = []
        self._turn = 0

    # ------------------------------------------------------------------ turns
    def next_turn(self) -> int:
        self._turn += 1
        return self._turn

    @property
    def turn(self) -> int:
        return self._turn

    def add_turn(self, role: str, text: str) -> None:
        """Append to the recent buffer, dropping the oldest beyond the limit.

        The *records* survive this; only the verbatim text is dropped.  That
        asymmetry is the point of the module.
        """
        self.recent.append((role, text, self._turn))
        if len(self.recent) > self.recent_limit:
            self.recent = self.recent[-self.recent_limit:]

    # ---------------------------------------------------------------- records
    def remember(self, kind: MemoryKind, text: str, *,
                 source_text: str = "", slot: str = "", value: str = "",
                 confirmed: bool = True, importance: float = 0.5,
                 turn: Optional[int] = None,
                 project: str = "") -> MemoryItem:
        """Add a record.  Returns it, with a fresh id."""
        if kind not in KINDS:
            raise ValueError(f"unknown memory kind {kind!r}; known: {KINDS}")
        item = MemoryItem(
            id=f"m-{uuid.uuid4().hex[:8]}", kind=kind, text=text,
            source_text=source_text or text,
            turn=self._turn if turn is None else turn,
            slot=slot, value=value, confirmed=confirmed,
            importance=importance, project=project)
        self.records.append(item)
        return item

    def supersede(self, old: MemoryItem, new: MemoryItem) -> MemoryItem:
        """Mark ``old`` as replaced by ``new``, keeping both.

        The old record keeps its text and its source: a reader can still see
        what was decided before, and when.  Deleting it would make the user's
        change of mind indistinguishable from never having said it.
        """
        old.kind = "superseded"
        old.superseded_by = new.id
        return old

    def by_slot(self, slot: str) -> List[MemoryItem]:
        """Every record that ever held ``slot``, newest last."""
        key = (slot or "").lower()
        return [r for r in self.records if r.slot.lower() == key]

    def current_value(self, slot: str) -> Optional[MemoryItem]:
        """The single item that holds ``slot`` now, or ``None``.

        Only *confirmed, current* records count: an idea that was floated and
        never agreed to does not become a decision by being the most recent
        thing said.
        """
        held = [r for r in self.by_slot(slot) if r.current and r.confirmed]
        return held[-1] if held else None

    def confirmed_decisions(self) -> List[MemoryItem]:
        return [r for r in self.records
                if r.kind == "decision" and r.confirmed]

    def open_questions(self) -> List[MemoryItem]:
        return [r for r in self.records if r.kind == "question"]

    def resolve_question(self, question: MemoryItem,
                         answer: str = "") -> None:
        """An open question stops being open.

        It is not deleted: the answer becomes a ``decision`` when the user gave
        one, and the question is superseded so the record of having asked
        survives.
        """
        replacement = self.remember(
            "decision", answer or f"answered: {question.text}",
            source_text=answer, importance=0.6, confirmed=True)
        self.supersede(question, replacement)

    # -------------------------------------------------------------- retrieval
    def retrieve(self, query: str, limit: int = 5,
                 kinds: Optional[Sequence[MemoryKind]] = None,
                 include_superseded: bool = False) -> List[MemoryItem]:
        """The records that bear on ``query``, best first.

        Scoring is deliberately simple and inspectable:

        ``overlap``     shared content terms with the query, normalised
        ``importance``  a prior (project facts and decisions outrank chit-chat)
        ``recency``     a small bonus, so a tie goes to the newer record

        A record with **no** term overlap is not returned at all, however
        important it is.  Retrieving an unrelated project fact because it is
        important is how a memory system makes a conversation feel like it is
        answering a different question.
        """
        wanted = set(_terms(query))
        allowed = set(kinds) if kinds else None
        scored: List[Tuple[float, MemoryItem]] = []
        for item in self.records:
            if allowed is not None and item.kind not in allowed:
                continue
            if not include_superseded and not item.current:
                continue
            # The slot and value are part of the query surface: "make it a
            # robot instead" must reach the villain record through "villain".
            haystack = " ".join([item.text, item.source_text, item.slot,
                                 item.value])
            shared = wanted & set(_terms(haystack))
            if not shared:
                continue
            overlap = len(shared) / max(1, len(wanted))
            recency = 1.0 / (1.0 + max(0, self._turn - item.turn) * 0.1)
            score = 0.6 * overlap + 0.3 * item.importance + 0.1 * recency
            scored.append((score, item))
        scored.sort(key=lambda pair: (-pair[0], -pair[1].turn))
        return [item for _, item in scored[:limit]]

    def summary(self, max_items: int = 8) -> str:
        """A compact, source-attributed rendering for a prompt or a log.

        Superseded records are summarised as a change, because "the villain was
        a dragon, now a robot" is more useful than either fact alone.
        """
        lines: List[str] = []
        current = [r for r in self.records if r.current and r.kind != "topic"]
        current.sort(key=lambda r: (-r.importance, r.turn))
        for item in current[:max_items]:
            lines.append(f"- {item.text} (turn {item.turn})")
        for item in self.records:
            if item.kind != "superseded":
                continue
            newer = next((r for r in self.records
                          if r.id == item.superseded_by), None)
            if newer is not None and newer.current:
                lines.append(f"- changed: {item.text} -> {newer.text}")
        return "\n".join(lines)

    # ----------------------------------------------------------- persistence
    def to_dict(self) -> dict:
        return {"turn": self._turn, "recent_limit": self.recent_limit,
                "recent": [list(r) for r in self.recent],
                "records": [r.to_dict() for r in self.records]}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MemoryStore":
        store = cls(recent_limit=int(data.get("recent_limit") or RECENT_TURNS))
        store._turn = int(data.get("turn") or 0)
        store.recent = [(str(role), str(text), int(turn))
                        for role, text, turn in (data.get("recent") or [])]
        store.records = [MemoryItem.from_dict(r)
                         for r in data.get("records") or []]
        return store

    def clear(self) -> None:
        self.recent.clear()
        self.records.clear()
        self._turn = 0
