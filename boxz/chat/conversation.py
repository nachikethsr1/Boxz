"""Conversation state: where a discussion is, and what it has settled on.

Every part of Boxz before this module treats a message as a *request*.  A
conversation is not a sequence of requests: "Bro, I want to make a game" is an
opening, "an adventure game with quests and enemies" is a specification, "make
the villain a dragon" is a decision, and "actually, a robot instead" is a
revision of that decision.  None of the middle two should build anything, and
the last one must not leave two villains in the state.

This module owns that.  It is deliberately *not* a second language engine and
*not* a second planner:

* the reading comes from :class:`~boxz.nlp.engine.LanguageUnderstandingEngine`,
  including its existing pronoun resolution -- this module's job is to maintain
  the ``context`` that resolution reads;
* the planner is invoked only when the state says the user decided to build;
* a build's requirements are handed to
  :mod:`boxz.plan.task_state`, which is the existing reasoning core.

The mode is never a sequence.  ``casual -> discuss -> plan -> build`` is the
common path, not a requirement: a user may open with "build me a platformer",
drop to "what is a platformer anyway?" mid-build, and return.  Nothing here
locks a mode.

The single most important rule is the last one in the brief and the first one in
the code: **a temporary suggestion is not a confirmed decision.**  An idea is
recorded as an idea, and only a turn that states or accepts a choice creates a
decision that a build may be started from.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .memory import MemoryItem, MemoryStore

__all__ = [
    "MODES",
    "STAGES",
    "ConversationState",
    "ConversationTurn",
    "MODE_DESCRIPTIONS",
]

#: What kind of exchange this turn is.  Closed and exhaustive: an open mode set
#: makes "which mode are we in" unanswerable, and every consumer would have to
#: handle an unknown string.
MODES = (
    "casual",       # greeting, banter, thanks -- no task
    "brainstorm",   # throwing out possibilities, explicitly not committing
    "discuss",      # developing an idea that is already on the table
    "question",     # the user asked Boxz something
    "research",     # the user asked for outside information
    "plan",         # working out what to build, not building it yet
    "build",        # the user decided: produce a project
    "explain",      # explain something about the project or a concept
    "debug",        # something is wrong with what exists
)

MODE_DESCRIPTIONS = {
    "casual": "no task; talk",
    "brainstorm": "possibilities on the table, nothing committed",
    "discuss": "developing an idea already on the table",
    "question": "the user asked a question",
    "research": "the user wants outside information",
    "plan": "requirements being settled, nothing built yet",
    "build": "the user decided to build",
    "explain": "an explanation was asked for",
    "debug": "something existing is wrong",
}

#: The stage of the *discussion* (not of a mode sequence -- this never gates
#: what the user may say next, it only describes where they are).
STAGES = (
    "opening",      # nothing concrete yet
    "exploring",    # a broad idea exists
    "specifying",   # concrete parts are being named
    "decided",      # the user committed to something buildable
    "building",     # a project exists
    "revising",     # changing the existing project
)

#: Turn shapes that ask for a build outright.  Checked against the user's words,
#: because "let's make the villain a dragon" contains "make" and is not a build
#: request -- it is a decision about one part.
_BUILD_NOW = re.compile(
    r"\b(?:go ahead|start building|start it|let'?s build|let'?s start|"
    r"build it|make it now|ship it|go for it|build (?:me )?(?:a|an|the)\b|"
    r"make (?:me )?(?:a|an|the)\s+\w+\s+game|create (?:me )?(?:a|an|the)\b)\b"
    r"|^(?:build|create|make|generate|code)\s+(?:it|this|that|now)\b",
    re.I,
)

#: An explicit decision about a part, with no commit to building yet.
_DECIDES_A_PART = re.compile(
    r"\b(?:let'?s make|let'?s have|i want|make (?:the|it|him|her)|"
    r"the \w+ (?:is|should be|will be)|it should be|use)\b", re.I)

#: Hedged language: a possibility, not a commitment.
_HEDGE = re.compile(
    r"\b(?:maybe|perhaps|might|could|what if|how about|what about|"
    r"we could|i was thinking|thinking about|consider|imagine|"
    r"should we|do you think|any chance|possibly|not sure)\b", re.I)

#: Revisions.  A turn containing one of these *replaces* a decision rather than
#: adding another, which is why it is checked before the decision patterns.
#: Wanting to make something is not asking Boxz to make it.  "I want to make an
#: adventure game" opens a conversation; "make me an adventure game" starts one.
#: Without this the two were the same turn, and every user who began by saying
#: what they wanted got a game built before they had finished describing it.
_INTENT_ONLY = re.compile(
    r"\b(?:i|we)\s*(?:would like to|'?d like to|want to|wanna|am thinking of|"
    r"were thinking of|plan to|hope to|need to)\s+"
    r"(?:make|build|create|code|design|start)\b", re.I)

_REVISION = re.compile(
    r"\b(?:instead|actually|on second thought|change (?:it|that|the)|"
    r"rather than|no wait|scratch that|forget that|make it a|"
    r"switch (?:it|that)|replace)\b", re.I)

#: Casual openings and closings.  Short, and matched only for short messages, so
#: "thanks, now build the maze" is not read as pure banter.
_CASUAL = re.compile(
    r"^\s*(?:hi|hey|hello|yo|sup|what'?s up|how'?s it going|good (?:morning|"
    r"evening|afternoon)|thanks|thank you|thx|nice|awesome|cool|ok|okay|"
    r"haha|lol|bro|dude|sure|alright|bye|goodbye|see you)\b", re.I)

_DEBUG = re.compile(
    r"\b(?:not working|broken|error|bug|crash(?:es|ed)?|fails?|failed|"
    r"doesn'?t work|won'?t work|isn'?t working|stuck|wrong)\b", re.I)

#: A noun that names a role in a game rather than a specific object.  Used to
#: decide whether a decision is *about* an existing thing ("the villain") or
#: introduces a new one ("a dragon").
#: Words that carry no design content.  A message made only of these is a
#: greeting, whatever the LUE makes of it.
_CONTENT_TERMS = re.compile(
    r"\b(?:game|platformer|shooter|runner|snake|maze|puzzle|adventure|rpg|"
    r"spaceship|level|player|enemy|villain|hero|dragon|robot|quest|story|"
    r"level|boss|coin|jump|shoot|run|build|make|create|add|change|remove|"
    r"explain|why|how|what|which|when|where|should|would|could|can|"
    r"red|blue|green|big|small|fast|slow|dark|light)\b", re.I)

#: A question about the game under discussion rather than about the world.
_PROJECT_QUESTION = re.compile(
    r"\b(?:its|it|the (?:game|player|villain|hero|level|combat)|ability|"
    r"special|mechanic|system|design|story|quest)\b", re.I)

#: Turning back before a build.  A commit that follows must not be honoured
#: until the user commits again.
_INTERRUPT = re.compile(
    r"\b(?:wait|hold on|hang on|before (?:you )?build(?:ing)?|not yet|"
    r"one more thing|first)\b", re.I)

_ASK_ABILITY = re.compile(r"\bability\b", re.I)

#: Pronouns that stand in for a slot rather than naming one.
_PRONOUN_SLOTS = frozenset({"it", "that", "this", "him", "her", "them"})

_ROLE_NOUNS = frozenset({
    "villain", "hero", "player", "enemy", "boss", "character", "npc",
    "protagonist", "antagonist", "monster", "opponent", "avatar", "guy",
})

#: A slot whose value a later turn can replace.  "the villain" is one; "enemies"
#: (a plural population) is not, because three enemies can legitimately be three.
_SETTING_A = re.compile(
    r"\b(?:make|let'?s make|set|use)\s+(?:the\s+|it\s+)?"
    r"(?P<slot>[a-z][a-z ]{1,24}?)\s+(?:a|an|to be a|as|into a)\s+"
    r"(?P<value>[a-z][a-z0-9 \-']{1,30}?)\s*(?:[.,!]|$|instead|rather)",
    re.I)

_COPULA = re.compile(
    r"\bthe\s+(?P<slot>[a-z][a-z ]{1,24}?)\s+(?:is|should be|will be|becomes)"
    r"\s+(?:a|an)?\s*(?P<value>[a-z][a-z0-9 \-']{1,30}?)\s*(?:[.,!]|$|instead)",
    re.I)

#: Which part of the conversation a decision belongs to.  Kept small: these are
#: the aspects a game request actually settles, and a longer list would be a
#: vocabulary nobody maintains.
_SLOT_ALIASES = {
    "villain": "role:villain",
    "enemy": "role:villain",
    "hero": "role:hero",
    "player": "role:hero",
    "character": "role:hero",
    "protagonist": "role:hero",
    "boss": "role:villain",
}


@dataclass
class ConversationTurn:
    """One processed turn, with everything a caller needs to act on it.

    ``action`` is the contract with the chat layer:

    ``chat``        answer conversationally; no engine ran
    ``ask``         a question was asked; the reply *is* the question
    ``proceed``     the user's meaning was read and something may act on it
    ``build``       the planner ran; ``reply`` holds its result
    """

    message: str
    turn: int = 0
    mode: str = "casual"
    stage: str = "opening"
    action: str = "chat"
    text: str = ""
    understanding: Any = None
    #: Memory items this turn created or changed.
    remembered: List[MemoryItem] = field(default_factory=list)
    reply: Any = None
    trace: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"message": self.message, "turn": self.turn, "mode": self.mode,
                "stage": self.stage, "action": self.action, "text": self.text,
                "remembered": [m.id for m in self.remembered],
                "understanding": (self.understanding.to_dict()
                                  if self.understanding is not None else None),
                "reply": (self.reply.to_dict()
                          if hasattr(self.reply, "to_dict") else None),
                "trace": list(self.trace)}


@dataclass
class ConversationState:
    """Where the conversation is, and what it has settled on."""

    id: str = field(default_factory=lambda: f"conv-{uuid.uuid4().hex[:10]}")
    mode: str = "casual"
    stage: str = "opening"
    topic: str = ""
    #: The project under discussion.  Set when a request names a genre, cleared
    #: when the user starts a different one.
    project: str = ""
    goal: str = ""
    #: What the conversation should do next, in the state's own words.
    next_action: str = "reply"
    memory: MemoryStore = field(default_factory=MemoryStore)
    #: Ids of the last few turns, so a caller can trace a claim to a turn.
    turns: List[int] = field(default_factory=list)

    # ------------------------------------------------------------------ views
    @property
    def decided(self) -> List[MemoryItem]:
        return self.memory.confirmed_decisions()

    @property
    def open_questions(self) -> List[MemoryItem]:
        return self.memory.open_questions()

    def slot_value(self, slot: str) -> str:
        item = self.memory.current_value(slot)
        return item.value if item else ""

    def preferences(self) -> List[MemoryItem]:
        return [r for r in self.memory.records if r.kind == "preference"]

    # ------------------------------------------- context for other components
    def planner_context(self) -> Dict[str, Any]:
        """The ``context`` the LUE's pronoun resolver and the planner read.

        This is the join to everything that already exists.  ``target`` and
        ``characters`` are what ``boxz.nlp.intent.resolve_reference`` consumes,
        which is why "make it a robot instead" resolves "it" here without any
        new reference-resolution code.
        """
        ctx: Dict[str, Any] = {}
        if self.project:
            ctx["project"] = self.project
        if self.topic:
            ctx["topic"] = self.topic
        target = self._current_target()
        if target:
            ctx["target"] = target
        characters = self._characters()
        if characters:
            ctx["characters"] = characters
        skills = self.slot_value("skills")
        if skills:
            ctx["skills"] = [s for s in skills.split(",") if s]
        facts = [r.text for r in self.memory.records
                 if r.kind == "fact" and r.current]
        if facts:
            ctx["facts"] = facts
        decisions = {r.slot: (r.value or r.text) for r in self.decided
                     if r.slot}
        if decisions:
            # A plain mapping, so any caller that only wants "what was settled"
            # does not have to walk the memory.
            ctx["decisions"] = decisions
        return ctx

    def _current_target(self) -> str:
        """The *role* "it" most likely refers to: the newest role decision's noun.

        The noun, not the value.  "The villain is a dragon" makes the villain the
        target; a later "make it a robot" revises the villain's species.  Using
        the value instead made the target "dragon", so the robot replaced a
        *dragon* slot and the villain kept its dragon.
        """
        for item in reversed(self.memory.records):
            if item.current and item.slot.startswith("role:"):
                return item.slot.split(":", 1)[1]
        return ""

    def _characters(self) -> List[str]:
        """The characters the conversation has established.

        The *role* ("villain"), not its current value ("dragon").  A value is an
        attribute of the character; listing it as a character would let a later
        "make it a robot" resolve "it" to the dragon.
        """
        out: List[str] = []
        for item in self.memory.records:
            if not item.current or not item.slot.startswith("role:"):
                continue
            role = item.slot.split(":", 1)[1]
            if role and role not in out:
                out.append(role)
        return out

    def brief(self, query: str = "", limit: int = 6) -> str:
        """A short, source-attributed summary for a prompt.

        Only records retrieved for ``query`` are included, so the brief stays
        about the current turn instead of restating the whole conversation.  The
        very short transcript tail is included separately by the caller.
        """
        lines: List[str] = []
        if self.topic:
            lines.append(f"topic: {self.topic}")
        if self.project:
            lines.append(f"project: {self.project}")
        lines.append(f"mode: {self.mode} ({MODE_DESCRIPTIONS.get(self.mode, '')})")
        lines.append(f"stage: {self.stage}")
        items = (self.memory.retrieve(query, limit=limit) if query
                 else [r for r in self.memory.records if r.current][-limit:])
        for item in items:
            lines.append(f"- {item.text}")
        return "\n".join(lines)

    # ---------------------------------------------------------- persistence
    def to_dict(self) -> dict:
        return {"id": self.id, "mode": self.mode, "stage": self.stage,
                "topic": self.topic, "project": self.project,
                "goal": self.goal, "next_action": self.next_action,
                "turns": list(self.turns),
                "memory": self.memory.to_dict()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ConversationState":
        state = cls(
            id=str(data.get("id") or f"conv-{uuid.uuid4().hex[:10]}"),
            mode=str(data.get("mode") or "casual"),
            stage=str(data.get("stage") or "opening"),
            topic=str(data.get("topic") or ""),
            project=str(data.get("project") or ""),
            goal=str(data.get("goal") or ""),
            next_action=str(data.get("next_action") or "reply"),
            turns=[int(t) for t in (data.get("turns") or [])],
        )
        state.memory = MemoryStore.from_dict(data.get("memory") or {})
        return state

    def reset(self) -> None:
        self.mode = "casual"
        self.stage = "opening"
        self.topic = self.project = self.goal = ""
        self.next_action = "reply"
        self.turns.clear()
        self.memory.clear()
