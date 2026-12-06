"""The task state: what the request *is*, before anyone decides how to do it.

Why this exists
---------------
The planner answers "which skills shall I compose?".  That is a decision, and by
the time it has been made the reasons are gone.  Nothing in this repository
could answer the questions that come *before* a plan and *after* a failure:

    what is the goal, and what are its parts?
    which of those parts must happen before which?
    what did the user forbid, and does the plan I am about to build honour it?
    what does this request need that Boxz cannot do?

`Blueprint` cannot answer them: it is a list of skills, and a skill list is not
a problem decomposition.  `Understood` (``plan/understanding.py``) cannot
either: it is a reading of the *words*, and it deliberately says nothing about
ordering.  This module adds the missing layer and nothing else.

What it is not
--------------
* Not a planner.  It picks no skills and emits no blueprint.  The deterministic
  planner is unchanged and remains the baseline (see ``tests/test_task_state.py``
  which asserts the old path still produces the same plans).
* Not a language engine.  Every fact here is read from a
  :class:`~boxz.nlp.schema.StructuredUnderstanding` or a
  :class:`~boxz.plan.understanding.Understood`; nothing re-parses the sentence.
* Not a capability claim.  A goal is ``supported`` only when a real skill in the
  real registry realises it, and ``unsupported`` otherwise.  There is no
  fallback that pretends.

The three structures
--------------------
``TaskState``      the container: original request + LUE meaning + goals +
                   entities + requirements + constraints + unknowns + status.
``Goal``           one thing that must become true, with a stable id.
``Subgoal``        a capability-level step, tied to real skill ids.

Dependencies are computed from the skills' own declared metadata
(``requires``/``provides`` slots), never from a hardcoded table, so adding a
skill to ``data/skills/`` changes the decomposition automatically.  The one
piece of hand-written data (``CONSTRAINT_CONFLICTS`` and ``UNMODELLED``) is
about *concepts the registry does not model at all* -- there is no skill whose
metadata could say "lava needs no skill", so it has to be said somewhere, and it
is said once, here, in the open.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ..skills.registry import SkillRegistry
from ..skills.schema import SkillError

__all__ = [
    "TASK_STATE_VERSION",
    "SkillRealisation",
    "Subgoal",
    "Goal",
    "EntityRef",
    "Requirement",
    "Constraint",
    "Unknown",
    "DependencyGraph",
    "TaskState",
    "CapabilityReport",
    "build_task_state",
    "decompose",
    "new_task_id",
    "CONSTRAINT_CONFLICTS",
    "UNMODELLED",
]

#: Bumped when the serialised shape changes in a way a consumer would notice.
TASK_STATE_VERSION = "1.0"

#: Goals that have to be true before a project can be built at all.  These are
#: the *aims*, not the capabilities -- "the game exists" is a goal, and
#: ``create_player``/``ui_overlay`` are two of the capabilities that realise it.
GOAL_PROJECT = "goal-project"

#: The order in which goal kinds are emitted.  It is also the *only* source of
#: goal ordering that is not derived from the skill graph: "understand it" must
#: precede "build it", and no skill metadata could say so.  Anything finer comes
#: from ``after``/``requires`` on the real skills.
KIND_ORDER = {
    "understand": 0,
    "establish": 10,
    "present": 20,
    "behave": 30,
}

#: Words the language engine emits that name a thing Boxz has **no skill** for
#: at all.  The registry cannot state this: absence is exactly what a registry
#: of existing skills cannot describe, and every one of these appeared in a real
#: held-out request during the LUE audit.  Keeping the table here (rather than
#: scattering "if lava" checks through the planner) means it is one list to read
#: and one list to correct.
UNMODELLED: Dict[str, str] = {
    "lava": "hazard",
    "spike": "hazard",
    "spikes": "hazard",
    "fire": "hazard",
    "ice": "terrain",
    "sand": "terrain",
    "water": "terrain",
    "bird": "actor",
    "flappy": "actor",
    "clone": "concept",
    "strong": "qualifier",
    "tower": "actor",
    "turrets": "actor",
    "turret": "actor",
    "defence": "concept",
    "defense": "concept",
    "tower defence": "concept",
    "quiz": "mode",
    "rhythm": "mode",
    "boss": "actor",
    "dragon": "actor",
    "ghost": "actor",
    "pet": "actor",
    "pets": "actor",
    "farm": "mode",
    "cooking": "mode",
    "fishing": "mode",
    "puzzle": "mode",
}

#: Pairs of requirements that cannot both be true.  (left, right, why).  This is
#: a *constraint* table, not a reasoning table: each row is a claim about the
#: world that no skill manifest could contain, because a manifest describes one
#: capability and this is a relation between two.
CONSTRAINT_CONFLICTS: Tuple[Tuple[str, str, str], ...] = (
    ("enemies", "enemies", "the same thing is both required and forbidden"),
    ("collectibles", "collectibles", "the same thing is both required and forbidden"),
    ("health", "health", "the same thing is both required and forbidden"),
    ("jump", "jump", "the same thing is both required and forbidden"),
    ("platforms", "platforms", "the same thing is both required and forbidden"),
    ("controls", "controls", "the same thing is both required and forbidden"),
    ("win", "win", "the same thing is both required and forbidden"),
    ("score", "score", "the same thing is both required and forbidden"),
    ("dark_arcade", "candy", "two palettes were named and each excludes the other"),
)

#: A user-stated style name -> the skill that ships that palette.
STYLE_SKILL = {
    "dark_arcade": "style_dark_arcade",
    "candy": "style_candy",
}

#: Concept name (as either the LUE or the planner spells it) -> the skill that
#: realises it.  Used only to give a goal a name and a skill; the *dependency*
#: edges still come from the skills' own metadata.
CONCEPT_SKILL: Dict[str, Tuple[str, ...]] = {
    "player": ("create_player",),
    "characters": ("create_player", "enemy_patrol"),
    "movement": ("simple_movement",),
    "platforms": ("platform_collide",),
    "jump": ("gravity_jump",),
    "gravity": ("gravity_jump",),
    "enemies": ("enemy_patrol",),
    # The only skill that implements damage is health_system, which requires a
    # player and an enemy and provides system:damage.  Combat is realised as
    # contact damage and nothing more; the goal says so rather than implying a
    # fighting system exists.
    "fighting": ("health_system",),
    "health": ("health_system",),
    "collectibles": ("collectible",),
    "goal": ("win_condition",),
    "score": ("hud_score",),
    "hud": ("hud_score", "ui_overlay"),
    "controls": ("keyboard_controls",),
    "touch": ("touch_controls",),
    "style": ("style_dark_arcade",),
    "background": ("background_design",),
    "animation": ("animation",),
    "platformer": ("gravity_jump", "platform_collide"),
    "snake": ("simple_movement",),
    "shooter": ("enemy_patrol",),
    "runner": ("simple_movement",),
    "wrap": ("wrap_around",),
}

#: Concepts the language engine can emit that **no skill realises at all**, with
#: the reason.  Distinct from ``UNMODELLED``: that table is about words inside an
#: entity, this one is about a whole capability the request asks for.  A goal
#: built from one of these is emitted with a missing subgoal so the graph shows
#: exactly what cannot be done, rather than the request quietly succeeding as an
#: empty shell.
UNSUPPORTED_CONCEPTS: Dict[str, str] = {
    "quiz": "no skill presents questions, checks answers or keeps score per "
            "answer",
    "rhythm": "no skill schedules to a beat and Boxz has no audio",
    "shop": "no skill models currency, prices or purchases",
    "puzzle": "no skill models grid rules, matching or a move budget",
    "boss": "no skill models a multi-stage enemy with its own pattern",
}

#: Reading order for the *narrative* part of a decomposition.  Only used to keep
#: output stable across runs; it is not a dependency claim.
_CONCEPT_ORDER = list(CONCEPT_SKILL)

_SLOT_PART_RE = re.compile(r"[:_\-]+")


# --------------------------------------------------------------------- helpers
def new_task_id(prefix: str = "task") -> str:
    """A stable-looking id that is unique per task.

    Derived from ``uuid4`` rather than ``id()`` or a counter so that a numeric
    suffix conveys *no* information a consumer might mistakenly re-use: goal ids
    ``g01``/``g02`` already carry meaning (order), the task id does not.
    """
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _normalise(items: Iterable[Any]) -> List[str]:
    out: List[str] = []
    for item in items or ():
        text = item if isinstance(item, str) else str(item)
        text = text.strip().lower().replace("-", "_").replace(" ", "_")
        if text and text not in out:
            out.append(text)
    return out


def _slots_of(registry: SkillRegistry, skill_id: str) -> Tuple[List[str], List[str]]:
    """``(requires, provides)`` for a skill, or ``([], [])`` if it is absent.

    Absent skills are not an exception here: reporting "no such skill" is this
    module's job, and raising would hide it behind a traceback.
    """
    if skill_id not in registry:
        return [], []
    skill = registry.get(skill_id)
    return list(skill.requires), list(skill.provides)


def _after_of(registry: SkillRegistry, skill_id: str) -> List[str]:
    if skill_id not in registry:
        return []
    return list(registry.get(skill_id).after)


def _runtime_slots(registry: SkillRegistry) -> Set[str]:
    """Slots the composer injects, so a plan may rely on them for free."""
    out: Set[str] = {"runtime:loop", "system:input", "system:scene"}
    if "_runtime" in registry:
        out.update(registry.get("_runtime").provides)
    return out


# --------------------------------------------------------------- realisations
@dataclass
class SkillRealisation:
    """Which real skill (if any) realises a goal, and why not when none does."""

    skill_id: str = ""
    #: ``supported``  a skill in the registry realises this
    #: ``missing``    nothing in the registry does -- reported, never faked
    status: str = "supported"
    reason: str = ""

    def to_dict(self) -> dict:
        return {"skill_id": self.skill_id, "status": self.status,
                "reason": self.reason}


@dataclass
class Subgoal:
    """One capability-level step of a goal."""

    id: str
    parent_id: str
    description: str
    skill_id: str = ""
    #: Slots this step needs that must be provided by a *different* step.
    requires: List[str] = field(default_factory=list)
    provides: List[str] = field(default_factory=list)
    #: Ids of goals that must reach ``done`` before this one may start.
    depends_on: List[str] = field(default_factory=list)
    status: str = "pending"
    #: ``registry`` when the skill exists, ``missing`` when it does not.
    realisation: str = "registry"
    reason: str = ""

    @property
    def supported(self) -> bool:
        return self.realisation == "registry"

    def to_dict(self) -> dict:
        return {
            "id": self.id, "parent_id": self.parent_id,
            "description": self.description, "skill_id": self.skill_id,
            "requires": list(self.requires), "provides": list(self.provides),
            "depends_on": list(self.depends_on), "status": self.status,
            "realisation": self.realisation, "reason": self.reason,
            "supported": self.supported,
        }


@dataclass
class Goal:
    """A thing that must become true, at capability granularity."""

    id: str
    description: str
    kind: str = "behave"          # understand | establish | present | behave
    #: The concepts (language-layer vocabulary) this goal realises.
    concepts: List[str] = field(default_factory=list)
    subgoals: List[Subgoal] = field(default_factory=list)
    depends_on: List[str] = field(default_factory=list)
    #: ``done`` | ``pending`` | ``blocked`` | ``unsupported``
    status: str = "pending"
    #: True when the whole goal came from the user's own words rather than from
    #: a genre implication.  Kept because a plan that drops an explicit goal is
    #: a worse failure than one that drops an implied goal.
    explicit: bool = False
    blocked_by: List[str] = field(default_factory=list)

    @property
    def skill_ids(self) -> List[str]:
        return [s.skill_id for s in self.subgoals if s.skill_id]

    @property
    def supported(self) -> bool:
        """True when every capability this goal needs exists.

        A goal with no subgoals (an answer, or a question to the user) is not a
        capability claim, so it is not "unsupported" -- it is simply not
        buildable, which is what ``kind == "understand"`` means.
        """
        if not self.subgoals:
            return self.kind == "understand"
        return all(s.supported for s in self.subgoals)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "description": self.description, "kind": self.kind,
            "concepts": list(self.concepts), "explicit": self.explicit,
            "depends_on": list(self.depends_on), "status": self.status,
            "blocked_by": list(self.blocked_by),
            "skill_ids": self.skill_ids,
            "supported": self.supported,
            "subgoals": [s.to_dict() for s in self.subgoals],
        }


@dataclass
class EntityRef:
    """One thing the user talked about, with a stable id and roles.

    Two entities of the same type must not collapse: "the player and the enemy
    both red" is two references and one colour.  The id is derived from the name
    and a disambiguating index, so ``enemy`` and ``enemy_2`` stay distinct
    through serialisation.
    """

    id: str
    name: str
    type: str = "thing"
    surface: str = ""
    mentions: int = 1
    from_context: bool = False
    attributes: Dict[str, Any] = field(default_factory=dict)
    #: Goal ids this entity participates in.
    roles: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "type": self.type,
                "surface": self.surface, "mentions": self.mentions,
                "from_context": self.from_context,
                "attributes": dict(self.attributes),
                "roles": list(self.roles)}


@dataclass
class Requirement:
    """Something the delivered project must be true of."""

    id: str
    text: str
    source: str = "lue"           # lue | planner | user_count | negation
    concept: str = ""
    skill_id: str = ""
    #: ``required`` | ``forbidden``
    polarity: str = "required"
    satisfied_by: List[str] = field(default_factory=list)
    #: Set when the requirement has no skill behind it.
    unsupported: bool = False
    #: True when the user stated it (a count, a negation) rather than the genre
    #: table implying it.  A negation beats an implied concept; it does not beat
    #: an explicit one, and that difference is the difference between "no coins"
    #: (fine) and "3 coins and no coins" (contradictory).
    explicit: bool = False
    note: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "source": self.source,
                "concept": self.concept, "skill_id": self.skill_id,
                "polarity": self.polarity,
                "satisfied_by": list(self.satisfied_by),
                "unsupported": self.unsupported,
                "explicit": self.explicit, "note": self.note}


@dataclass
class Constraint:
    """A limitation on *how* the thing may be built, or a conflict between two."""

    id: str
    text: str
    kind: str = "user"            # user | language | conflict | capability
    #: ``open`` | ``violated`` | ``unsatisfiable``
    status: str = "open"
    detail: str = ""
    related: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "kind": self.kind,
                "status": self.status, "detail": self.detail,
                "related": list(self.related)}


@dataclass
class Unknown:
    """Something the state does not know, split by whether it can be resolved."""

    id: str
    text: str
    #: ``missing_capability``  Boxz has no skill: reported, never invented
    #: ``missing_dependency``  a real skill needs a slot nothing in the plan gives
    #: ``needs_clarification`` the *user* must answer
    #: ``assumption``         filled in, and the fill-in is stated
    kind: str = "missing_capability"
    concept: str = ""
    resolvable: bool = False
    detail: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "kind": self.kind,
                "concept": self.concept, "resolvable": self.resolvable,
                "detail": self.detail}


# ----------------------------------------------------------- dependency graph
@dataclass
class DependencyGraph:
    """A DAG over goals, with the four ways one can be invalid recorded.

    Every invalid condition is *represented*, not raised: the point of a
    reasoning layer is that it can say "these two goals deadlock" instead of
    crashing, and a caller needs the whole picture rather than the first error.
    """

    nodes: List[str] = field(default_factory=list)
    #: ``node -> [nodes that must come first]``
    edges: Dict[str, List[str]] = field(default_factory=dict)
    #: A valid total order, or ``[]`` when no order exists.
    order: List[str] = field(default_factory=list)
    cycles: List[List[str]] = field(default_factory=list)
    #: Nodes whose dependencies reach a node that cannot be completable.
    uncompletable: List[str] = field(default_factory=list)
    #: ``"a -> b"`` edges pointing at a node that is not in the graph.
    dangling: List[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.cycles and not self.dangling and bool(self.order)

    def to_dict(self) -> dict:
        return {"nodes": list(self.nodes), "edges": {k: list(v) for k, v
                                                     in self.edges.items()},
                "order": list(self.order), "cycles": [list(c) for c in self.cycles],
                "uncompletable": list(self.uncompletable),
                "dangling": list(self.dangling), "valid": self.valid}

    #: A small text rendering, for the human reading a failed run.  ASCII
    #: because this ends up in terminals and logs, and box-drawing characters
    #: have broken a log pipeline in this repository before.
    def render(self) -> str:
        lines = ["dependencies:"]
        if not self.edges or not any(self.edges.values()):
            lines.append("  (no inter-goal dependencies)")
        for node in self.nodes:
            deps = self.edges.get(node) or []
            if deps:
                lines.append(f"  {node} <- {', '.join(deps)}")
        if self.order:
            lines.append("order: " + " -> ".join(self.order))
        else:
            lines.append("order: none (no valid ordering exists)")
        for cycle in self.cycles:
            lines.append("cycle: " + " -> ".join(cycle + [cycle[0]]))
        for edge in self.dangling:
            lines.append(f"missing dependency: {edge}")
        for node in self.uncompletable:
            lines.append(f"uncompletable: {node}")
        return "\n".join(lines)


@dataclass
class CapabilityReport:
    """The honest answer to "can Boxz build this?"."""

    supported: List[str] = field(default_factory=list)
    unsupported: List[str] = field(default_factory=list)
    #: One line per unsupported goal, phrased as the user would need to read it.
    explanations: List[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.unsupported

    def to_dict(self) -> dict:
        return {"supported": list(self.supported),
                "unsupported": list(self.unsupported),
                "explanations": list(self.explanations),
                "complete": self.complete}


# ------------------------------------------------------------------ task state
@dataclass
class TaskState:
    """Everything known about one request, serialisable and round-trippable.

    The two fields that must never be reconstructed are
    ``original_request`` and ``lue``: the first is what the user typed, the
    second is the language engine's meaning.  Both are stored *as given*, and
    ``from_dict`` restores them through their own schemas rather than through
    this one, so a change to the task state cannot quietly rewrite the meaning.
    """

    task_id: str = ""
    version: str = TASK_STATE_VERSION
    original_request: str = ""
    #: ``StructuredUnderstanding.to_dict()``, verbatim.
    lue: Dict[str, Any] = field(default_factory=dict)
    #: ``Understood.to_dict()``, verbatim -- the planner's own reading, kept
    #: beside the LUE's so a disagreement between them is visible rather than
    #: resolved by whichever ran last.
    planner_reading: Dict[str, Any] = field(default_factory=dict)

    task_kind: str = "chat"
    goal: str = ""
    goals: List[Goal] = field(default_factory=list)
    entities: List[EntityRef] = field(default_factory=list)
    requirements: List[Requirement] = field(default_factory=list)
    constraints: List[Constraint] = field(default_factory=list)
    unknowns: List[Unknown] = field(default_factory=list)

    graph: DependencyGraph = field(default_factory=DependencyGraph)
    capabilities: CapabilityReport = field(default_factory=CapabilityReport)

    #: Which project this refers to, when the request is a modification.
    project_state: Dict[str, Any] = field(default_factory=dict)
    #: What must be true for the task to count as done.
    completion_criteria: List[str] = field(default_factory=list)

    #: ``ready``   every goal is supported and nothing the request named is
    #:             missing
    #: ``partial`` the plan is buildable, but part of what the request named has
    #:             no capability behind it ("a boss", "lava").  Buildable and
    #:             incomplete are different answers and must not share a word.
    #: ``blocked`` the request contradicts itself, or its goals deadlock
    #: ``unsupported`` nothing the user asked for can be built
    #: ``needs_clarification`` the user has to answer something first
    status: str = "ready"
    trace: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    # ---------------------------------------------------------------- access
    def goal_by_id(self, goal_id: str) -> Optional[Goal]:
        return next((g for g in self.goals if g.id == goal_id), None)

    def entity_by_id(self, entity_id: str) -> Optional[EntityRef]:
        return next((e for e in self.entities if e.id == entity_id), None)

    def concept_goal(self, concept: str) -> Optional[Goal]:
        for g in self.goals:
            if concept in g.concepts:
                return g
        return None

    def skills(self) -> List[str]:
        """Every skill any supported goal names, in first-mention order."""
        out: List[str] = []
        for goal in self.goals:
            if not goal.supported:
                continue
            for sid in goal.skill_ids:
                if sid not in out:
                    out.append(sid)
        return out

    def forbidden(self) -> List[str]:
        return [r.concept or r.text for r in self.requirements
                if r.polarity == "forbidden"]

    @property
    def ok(self) -> bool:
        """Buildable.  ``partial`` is buildable -- it is just not complete."""
        return self.status in ("ready", "partial")

    # ---------------------------------------------------------- serialisation
    def to_dict(self, include_lue_trace: bool = True) -> dict:
        lue = dict(self.lue)
        if not include_lue_trace and "trace" in lue:
            lue = {k: v for k, v in lue.items() if k != "trace"}
        return {
            "version": self.version,
            "task_id": self.task_id,
            "original_request": self.original_request,
            "lue": lue,
            "planner_reading": dict(self.planner_reading),
            "task_kind": self.task_kind,
            "goal": self.goal,
            "goals": [g.to_dict() for g in self.goals],
            "entities": [e.to_dict() for e in self.entities],
            "requirements": [r.to_dict() for r in self.requirements],
            "constraints": [c.to_dict() for c in self.constraints],
            "unknowns": [u.to_dict() for u in self.unknowns],
            "graph": self.graph.to_dict(),
            "capabilities": self.capabilities.to_dict(),
            "project_state": dict(self.project_state),
            "completion_criteria": list(self.completion_criteria),
            "status": self.status,
            "trace": list(self.trace),
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TaskState":
        """Rebuild a state from :meth:`to_dict`.

        Deliberately tolerant of a *newer* payload (unknown keys are ignored) and
        strict about a *different* version: a field that changed meaning between
        versions would otherwise be read as if it had not.
        """
        version = str(data.get("version", ""))
        if version and version != TASK_STATE_VERSION:
            raise ValueError(
                f"task state version {version!r} cannot be read by "
                f"{TASK_STATE_VERSION!r}")

        def _build(factory, items):
            out = []
            for item in items or ():
                kwargs = {k: v for k, v in item.items()
                          if k in factory.__dataclass_fields__}
                out.append(factory(**kwargs))
            return out

        state = cls(
            task_id=data.get("task_id", ""),
            version=version or TASK_STATE_VERSION,
            original_request=data.get("original_request", ""),
            lue=dict(data.get("lue") or {}),
            planner_reading=dict(data.get("planner_reading") or {}),
            task_kind=data.get("task_kind", "chat"),
            goal=data.get("goal", ""),
            goals=_build(Goal, data.get("goals")),
            entities=_build(EntityRef, data.get("entities")),
            requirements=_build(Requirement, data.get("requirements")),
            constraints=_build(Constraint, data.get("constraints")),
            unknowns=_build(Unknown, data.get("unknowns")),
            project_state=dict(data.get("project_state") or {}),
            completion_criteria=list(data.get("completion_criteria") or []),
            status=data.get("status", "ready"),
            trace=list(data.get("trace") or []),
            warnings=list(data.get("warnings") or []),
        )
        # Subgoals live inside goals; rebuilding them is a second pass because
        # dataclass nesting cannot be done by the generic helper above.
        for goal, raw in zip(state.goals, data.get("goals") or []):
            goal.subgoals = _build(Subgoal, raw.get("subgoals"))
        graph = data.get("graph") or {}
        state.graph = DependencyGraph(
            nodes=list(graph.get("nodes") or []),
            edges={k: list(v) for k, v in (graph.get("edges") or {}).items()},
            order=list(graph.get("order") or []),
            cycles=[list(c) for c in graph.get("cycles") or []],
            uncompletable=list(graph.get("uncompletable") or []),
            dangling=list(graph.get("dangling") or []))
        caps = data.get("capabilities") or {}
        state.capabilities = CapabilityReport(
            supported=list(caps.get("supported") or []),
            unsupported=list(caps.get("unsupported") or []),
            explanations=list(caps.get("explanations") or []))
        return state

    # ------------------------------------------------------------- rendering
    def render(self, max_goals: int = 20) -> str:
        """A compact tree for a terminal, a log line, or a human reviewer."""
        lines = [f"task {self.task_id}  status={self.status}  kind={self.task_kind}"]
        lines.append(f"request: {self.original_request}")
        if self.goal:
            lines.append(f"goal: {self.goal}")
        if self.entities:
            seen: Dict[str, int] = {}
            labels = []
            for e in self.entities:
                seen[e.name] = seen.get(e.name, 0) + 1
                suffix = f"#{seen[e.name]}" if len(self.entities) > 1 else ""
                labels.append(f"{e.name}{suffix}({e.type})")
            lines.append("entities: " + ", ".join(labels))
        for goal in self.goals[:max_goals]:
            mark = "ok" if goal.supported else "MISSING"
            lines.append(f"  [{mark}] {goal.id} {goal.description}"
                         + (f"  ({', '.join(goal.skill_ids)})"
                            if goal.skill_ids else ""))
            for sub in goal.subgoals:
                if not sub.supported:
                    lines.append(f"      - {sub.description}: MISSING "
                                 f"({sub.reason})")
        if len(self.goals) > max_goals:
            lines.append(f"  ... {len(self.goals) - max_goals} more goals")
        lines.append(self.graph.render())
        if self.requirements:
            req = [r.text for r in self.requirements if r.polarity == "required"]
            for_ = [r.text for r in self.requirements if r.polarity == "forbidden"]
            if req:
                lines.append("requires: " + "; ".join(req))
            if for_:
                lines.append("forbids: " + "; ".join(for_))
        broken = [c for c in self.constraints if c.status != "open"]
        for c in broken:
            lines.append(f"constraint {c.status}: {c.text} ({c.detail})")
        for u in self.unknowns:
            lines.append(f"unknown [{u.kind}]: {u.text}")
        if self.completion_criteria:
            lines.append("done when: " + "; ".join(self.completion_criteria))
        return "\n".join(lines)


# ------------------------------------------------------------------- analysis
def _goal_kind(skill_id: str, registry: SkillRegistry) -> str:
    """Which phase of the build a skill belongs to, from its declared category.

    Falls back to slot kinds when a skill has no category, so a new skill does
    not have to have one to be classified.
    """
    if skill_id in registry:
        category = registry.get(skill_id).category
        if category in ("entities", "motion", "physics"):
            return "establish"
        if category in ("visual", "ui"):
            return "present"
        if category in ("input", "rules"):
            return "behave"
        _, provides = _slots_of(registry, skill_id)
        if any(s.startswith(("object:", "system:movement", "system:physics"))
               for s in provides):
            return "establish"
        if any(s.startswith(("ui:", "style:")) for s in provides):
            return "present"
    return "behave"


def _skill_for_concept(concept: str, registry: SkillRegistry) -> List[str]:
    """Skills that realise a concept, filtered to ones that actually exist."""
    candidates = CONCEPT_SKILL.get(concept, ())
    return [s for s in candidates if s in registry]


def _decompose_slot_graph(skills: Sequence[str],
                          registry: SkillRegistry) -> Dict[str, List[str]]:
    """Ordering edges among *skills*, from slot provision and ``after``.

    Two distinct relations are used and they are not the same question:

    ``after``      an explicit ordering claim by the skill author
    ``provides``   existence: if B requires a slot and A provides it, then A's
                   step must precede B's -- not because of draw order but
                   because B cannot be *established* before the thing it needs
                   is there

    Conflating them is the mistake ``composer._order`` documents at length; kept
    separate here for the same reason.
    """
    present = set(skills)
    edges: Dict[str, Set[str]] = {s: set() for s in skills}
    providers: Dict[str, List[str]] = {}
    for sid in skills:
        for slot in _slots_of(registry, sid)[1]:
            providers.setdefault(slot, []).append(sid)

    for sid in skills:
        for dep in _after_of(registry, sid):
            if dep in present and dep != sid:
                edges[sid].add(dep)
        for slot in _slots_of(registry, sid)[0]:
            for owner in providers.get(slot, ()):
                if owner != sid:
                    edges[sid].add(owner)
    return {k: sorted(v) for k, v in edges.items()}


def _topological(nodes: Sequence[str],
                 edges: Mapping[str, Sequence[str]],
                 tie_break: Optional[Mapping[str, int]] = None
                 ) -> Tuple[List[str], List[List[str]]]:
    """Kahn's algorithm, returning ``(order, cycles)``.

    ``order`` is ``[]`` when any cycle exists -- a *partial* order silently
    omits the nodes it could not place, and a caller that then executes the
    remainder has executed an unsafe plan.
    """
    indeg = {n: 0 for n in nodes}
    for node in nodes:
        for dep in edges.get(node, ()):
            if dep in indeg:
                indeg[node] += 1
    ready = [n for n in nodes if indeg[n] == 0]
    order: List[str] = []
    while ready:
        if tie_break:
            ready.sort(key=lambda n: (tie_break.get(n, 0), n))
        else:
            ready.sort()
        node = ready.pop(0)
        order.append(node)
        for other in nodes:
            if node in edges.get(other, ()):
                indeg[other] -= 1
                if indeg[other] == 0 and other not in order and other not in ready:
                    ready.append(other)
    if len(order) != len(nodes):
        placed = set(order)
        remaining = [n for n in nodes if n not in placed]
        # Every remaining node is on or behind a cycle.  Report the *actual*
        # cycle members by walking the remaining subgraph, so the message names
        # the two skills that deadlock rather than every node downstream.
        cycles = _find_cycles(remaining, edges)
        return [], cycles
    return order, []


def _find_cycles(nodes: Sequence[str],
                 edges: Mapping[str, Sequence[str]]) -> List[List[str]]:
    """Strongly-connected components of size > 1, via Tarjan."""
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    on_stack: Set[str] = set()
    stack: List[str] = []
    out: List[List[str]] = []
    counter = [0]

    def strongconnect(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in edges.get(v, ()):
            if w not in index:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp: List[str] = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(sorted(comp))

    for node in nodes:
        if node not in index:
            strongconnect(node)
    return out


def _detect_conflicts(required: Sequence[str], forbidden: Sequence[str],
                      styles: Sequence[str]) -> List[Constraint]:
    """Requirements that cannot all be true at once."""
    out: List[Constraint] = []
    req = set(required)
    forb = set(forbidden)
    for a, b, why in CONSTRAINT_CONFLICTS:
        if a == b:
            if a in req and a in forb:
                out.append(Constraint(
                    id="", text=f"{a} is required and forbidden", kind="conflict",
                    status="unsatisfiable",
                    detail=f"the request asks for {a} and also forbids it",
                    related=[a]))
        elif a in req and b in req:
            out.append(Constraint(
                id="", text=f"{a} and {b} cannot both be chosen",
                kind="conflict", status="unsatisfiable", detail=why,
                related=[a, b]))
    if len(set(styles)) > 1:
        out.append(Constraint(
            id="", text="two visual styles were named", kind="conflict",
            status="unsatisfiable",
            detail="each palette owns the same exclusive slot, so only one can "
                   "be built",
            related=sorted(set(styles))))
    return out


def _unmodelled_entities(names: Sequence[str],
                         entity_names: Set[str]) -> List[Tuple[str, str]]:
    """Entities the registry has no capability for, paired with their role."""
    out: List[Tuple[str, str]] = []
    for name in names:
        low = name.lower()
        if low in entity_names:
            continue                     # a real modelled entity
        role = UNMODELLED.get(low)
        if role:
            out.append((low, role))
    return out


#: Words that are ordinary English *and* appear in UNMODELLED.  They name a
#: quantity or a qualifier, not a missing capability, so reporting them would be
#: noise of exactly the kind the LUE audit spent a phase removing.
_UNMODELLED_STOPWORDS = frozenset({"strong", "clone", "defence", "defense"})

#: Phrases whose meaning is already covered by their parts, so reporting the
#: phrase as well says the same thing twice.
_PHRASE_REDUNDANT = frozenset({"tower defence"})


def _named_unmodelled(request: str, known: Set[str],
                      concepts: Set[str]) -> List[str]:
    """Words in the request that name something no skill models.

    The language engine drops a word it cannot place -- "dodges **lava**"
    arrives as an entity list of one.  Those words are the ones a user most
    needs to hear about, because the build will silently omit them.  This reads
    the *original* text (never a paraphrase) and matches the module's own
    table, so there is one list of unmodelled things in the whole codebase.
    """
    low = (request or "").lower()
    found: List[str] = []
    # Multi-word entries first: "tower defence" is one missing capability, not
    # two, and reporting both the phrase and its words says the same thing three
    # times.
    for phrase in sorted(UNMODELLED, key=len, reverse=True):
        if " " in phrase and phrase in low:
            if phrase not in found and phrase not in _PHRASE_REDUNDANT:
                found.append(phrase)
            for part in phrase.split():
                low = re.sub(rf"\b{re.escape(part)}\b", " ", low)
    for word in re.findall(r"[a-z]+", low):
        if word in _UNMODELLED_STOPWORDS:
            continue
        if word in UNMODELLED and word not in known and word not in concepts \
                and word not in found:
            found.append(word)
    return found


def _attribute_roles(goal: Goal, entities: Sequence[EntityRef]) -> None:
    """Attach entity ids to a goal when the entity type matches a concept."""
    for entity in entities:
        if entity.type in goal.concepts or entity.name in goal.concepts:
            if goal.id not in entity.roles:
                entity.roles.append(goal.id)


# ------------------------------------------------------- the state builder
def build_task_state(original_request: str,
                     understanding: Any,
                     registry: Optional[SkillRegistry] = None,
                     planner_reading: Any = None,
                     project_state: Optional[Mapping[str, Any]] = None,
                     task_id: str = "") -> TaskState:
    """Turn a request and its LUE meaning into a :class:`TaskState`.

    ``understanding`` is a
    :class:`~boxz.nlp.schema.StructuredUnderstanding`; its ``to_dict()`` is
    stored verbatim, which is what "preserve the meaning exactly" means in
    practice -- not a re-derivation that could drift.

    ``planner_reading`` is optional and, when given, is the
    :class:`~boxz.plan.understanding.Understood` the deterministic planner would
    have used.  Keeping both is deliberate: a disagreement between the language
    engine and the planner's concept table is a *finding*, and resolving it here
    would hide it.
    """
    registry = registry or SkillRegistry.from_directory()
    state = TaskState(task_id=task_id or new_task_id(),
                      original_request=original_request,
                      project_state=dict(project_state or {}))

    # ---- 1. the meaning, verbatim -------------------------------------
    if understanding is None:
        raise ValueError("build_task_state needs an understanding; "
                         "there is no state without a meaning")
    if hasattr(understanding, "to_dict"):
        state.lue = understanding.to_dict()
    else:
        state.lue = dict(understanding)
    if state.lue.get("raw_input") and state.lue["raw_input"] != original_request:
        # Never silently trust the caller: if the two disagree, the user's
        # words win and the discrepancy is recorded.
        state.warnings.append(
            "the understanding's raw_input differs from the original request; "
            "the original request is kept")
    if hasattr(planner_reading, "to_dict"):
        state.planner_reading = planner_reading.to_dict()
    elif planner_reading is not None:
        state.planner_reading = dict(planner_reading)

    lue = state.lue
    state.task_kind = lue.get("task") or "chat"
    state.goal = lue.get("corrected_text") or lue.get("normalized_text") \
        or original_request
    state.trace.append(f"task kind={state.task_kind} from the language engine")

    # ---- 2. entities, with stable distinct ids ------------------------
    used: Dict[str, int] = {}
    for raw in lue.get("entities") or ():
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "entity"
        used[key] = used.get(key, 0) + 1
        entity_id = f"e-{key}" if used[key] == 1 else f"e-{key}-{used[key]}"
        state.entities.append(EntityRef(
            id=entity_id, name=name, type=str(raw.get("type") or "thing"),
            surface=str(raw.get("surface") or name),
            mentions=int(raw.get("mentions") or 1),
            from_context=bool(raw.get("from_context")),
            attributes=dict(raw.get("attributes") or {})))

    # ---- 3. the goal, decomposed against real capabilities ------------
    state.goals = decompose(lue, state.planner_reading, registry)
    _number_goals(state.goals)

    # ---- 3b. two entities of one type, which the LUE leaves as one --------
    # ``Entity.mentions`` says how many times a name appeared, so "two robots"
    # arrives as one entity with mentions >= 1.  A single reference cannot hold
    # two colours or two positions, and this layer must not silently assume
    # there is only one of something the user counted.  The LUE is not edited --
    # the ambiguity is recorded so a consumer sees it.
    # Counts are read from both readings: the LUE's table and the planner's are
    # the same function today, but a state that trusted only one would silently
    # lose a count if they ever diverge.
    counts = dict(lue.get("counts") or {})
    for key, value in (state.planner_reading.get("counts") or {}).items():
        counts.setdefault(str(key), value)
    if counts:
        for entity in list(state.entities):
            base = entity.name.lower().rstrip("s") or entity.name.lower()
            for concept, count in counts.items():
                key = str(concept).lower().rstrip("s")
                # "hert" is not "heart": a prefix match is enough to decide that
                # the count is about this entity, and a prefix is the only
                # relation that survives pluralising ("enemies" -> "enemie").
                if not base.startswith(key[:4]) or count < 2:
                    continue
                for n in range(2, count + 1):
                    state.entities.append(EntityRef(
                        id=f"{entity.id}-{n}", name=entity.name,
                        type=entity.type, surface=entity.surface,
                        mentions=1, from_context=entity.from_context,
                        attributes=dict(entity.attributes)))
                state.trace.append(
                    f"split counted entity {entity.name!r} into {count}")
                state.warnings.append(
                    f"the reading reports one {entity.name!r} for a count of "
                    f"{count}; {count} distinct entities are recorded here so "
                    f"they can be distinguished")
                break

    # ---- 4. requirements: LUE's reading + the planner's concepts ------
    prov = _requirements_from_lue(lue, registry, lue.get("counts") or {})
    prov.extend(_requirements_from_planner(state.planner_reading, registry))
    state.requirements = _merge_requirements(prov)
    for goal in state.goals:
        _attribute_roles(goal, state.entities)

    # ---- 5. constraints, including the ones that cannot all hold -----
    state.constraints = _constraints_from_lue(lue)
    required = [r.concept for r in state.requirements
                if r.polarity == "required" and r.concept]
    forbidden = [r.concept for r in state.requirements
                 if r.polarity == "forbidden" and r.concept]
    # A negation against a requirement the *genre table* implied is not a
    # contradiction -- "no coins" forbids the coins the genre would have added,
    # which is the whole point of saying it.  It is only contradictory when the
    # user also asked for the thing explicitly.
    explicit_req = {r.concept for r in state.requirements
                    if r.polarity == "required" and r.concept and r.explicit}
    required = [c for c in required if c in explicit_req or c not in forbidden]
    styles = [str((state.planner_reading.get("preferences") or {}).get("style") or "")]
    styles = [s for s in styles if s]
    for conflict in _detect_conflicts(required, forbidden, styles):
        conflict.id = f"c{len(state.constraints) + 1:02d}"
        state.constraints.append(conflict)
        state.warnings.append(conflict.text)
    for i, constraint in enumerate(state.constraints):
        if not constraint.id:
            constraint.id = f"c{i + 1:02d}"

    # ---- 6. unknowns: capabilities, dependencies, questions -----------
    state.unknowns = _unknowns(state, registry)

    # ---- 7. dependencies and a valid order ---------------------------
    state.graph = _build_graph(state, registry)

    # ---- 8. capability report and status ----------------------------
    state.capabilities = _capability_report(state, registry)
    state.completion_criteria = _completion_criteria(state, registry)
    state.status = _status(state)
    if state.status == "unsupported" and _no_stated_goal_is_buildable(state):
        state.warnings.append(
            "none of the capabilities this request names exist, so the only "
            "buildable part is the project shell")

    state.trace.append(f"{len(state.goals)} goals, "
                       f"{len(state.requirements)} requirements, "
                       f"{len(state.unknowns)} unknowns")
    if state.graph.cycles:
        state.trace.append("dependency cycles: " + str(state.graph.cycles))
    return state


def _number_goals(goals: List[Goal]) -> None:
    for i, goal in enumerate(goals):
        goal.id = f"g{i + 1:02d}"
        for j, sub in enumerate(goal.subgoals):
            sub.id = f"{goal.id}.s{j + 1}"
            sub.parent_id = goal.id


def _requirements_from_lue(lue: Mapping[str, Any],
                           registry: SkillRegistry,
                           counts: Optional[Mapping[str, int]] = None
                           ) -> List[Requirement]:
    out: List[Requirement] = []
    # An "explain" request implies vocabulary, not project requirements: asking
    # for a jump skill to exist in a project that will never be built is noise
    # dressed as rigour.
    if str(lue.get("task") or "chat") in ("explain", "chat", "math"):
        return out
    negated = {str(x).lower() for x in lue.get("negated_requirements") or ()}
    for concept in lue.get("implied_skills") or ():
        # ``implied_skills`` is a bag of the words that appeared, so a negated
        # concept is *in* it ("make a platformer with no enemies" implies
        # enemies).  Turning that into a requirement would ask for the thing the
        # user just forbade.
        if str(concept).lower() in negated:
            continue
        skills = _skill_for_concept(concept, registry)
        for skill in (skills or [""]):
            out.append(Requirement(
                id="", text=f"{concept} must exist in the project",
                source="lue", concept=concept, skill_id=skill,
                polarity="required", unsupported=not skills,
                # A concept the user counted ("3 coins") is explicitly asked
                # for; one that merely appears is implied by the genre table.
                explicit=bool(counts and str(concept) in counts)))
    for concept in lue.get("negated_requirements") or ():
        skills = _skill_for_concept(concept, registry)
        out.append(Requirement(
            id="", text=f"no {concept}", source="negation", concept=concept,
            # A negation names a *concept*, not a skill.  Recording the skills it
            # forbids is what lets a later stage check "did I build one anyway?"
            skill_id=",".join(skills), polarity="forbidden",
            explicit=True))
    for concept, count in (lue.get("counts") or {}).items():
        out.append(Requirement(
            id="", text=f"exactly {count} {concept}", source="user_count",
            concept=concept, skill_id=",".join(_skill_for_concept(concept,
                                                                  registry)),
            polarity="required", explicit=True,
            note="a count is a requirement, not a preference"))
    return out


def _requirements_from_planner(reading: Mapping[str, Any],
                               registry: SkillRegistry) -> List[Requirement]:
    """Only the planner facts the LUE does not carry.

    Deliberately narrow: duplicating ``Understood.concepts`` here would produce
    two requirements for one thing and make a reconciliation error look like a
    disagreement.
    """
    out: List[Requirement] = []
    for constraint in reading.get("constraints") or ():
        out.append(Requirement(id="", text=str(constraint), source="planner",
                               polarity="required",
                               note="stated as a constraint by the planner"))
    for concept in reading.get("unknown_entities") or ():
        role = UNMODELLED.get(str(concept).lower())
        out.append(Requirement(
            id="", text=f"a {concept}", source="planner", concept=str(concept),
            polarity="required", unsupported=True,
            note=f"no skill models a {role or 'thing'} like this"))
    return out


def _merge_requirements(items: Sequence[Requirement]) -> List[Requirement]:
    """One requirement per (text, polarity); later duplicates are dropped.

    Two requirements with the same text but opposite polarity are *kept*, since
    that is precisely the contradiction the caller must see.
    """
    out: List[Requirement] = []
    seen: Set[Tuple[str, str]] = set()
    for item in items:
        key = (item.text.lower(), item.polarity)
        if key in seen:
            continue
        seen.add(key)
        item.id = f"r{len(out) + 1:02d}"
        out.append(item)
    return out


def _constraints_from_lue(lue: Mapping[str, Any]) -> List[Constraint]:
    out: List[Constraint] = []
    for text in lue.get("assumptions") or ():
        out.append(Constraint(id="", text=str(text), kind="language",
                              status="open",
                              detail="assumed by the language engine"))
    for text in lue.get("warnings") or ():
        out.append(Constraint(id="", text=str(text), kind="capability",
                              status="open", detail="reported by the engine"))
    return out


def _unknowns(state: TaskState, registry: SkillRegistry) -> List[Unknown]:
    out: List[Unknown] = []

    # (a) capability gaps the language engine found.  The engine reports these
    # two ways -- as a structured gap in ``Understood`` and as a warning on the
    # ``StructuredUnderstanding`` -- and reading only one of them lost every
    # "no skill for multiplayer yet" the LUE discovered.
    for gap in state.lue.get("gaps") or ():
        concept = str(gap.get("concept") or "")
        out.append(Unknown(
            id="", text=f"no skill provides {concept}",
            kind="missing_capability", concept=concept, resolvable=False,
            detail=str(gap.get("phrase") or "")))
    for warning in state.lue.get("warnings") or ():
        m = re.match(r"no skill for ([a-z0-9_]+) yet", str(warning))
        if m:
            out.append(Unknown(
                id="", text=f"no skill provides {m.group(1)}",
                kind="missing_capability", concept=m.group(1),
                resolvable=False, detail=str(warning)))

    # (a2) a concept the request asks for that has no skill behind it at all.
    # ``decompose`` records these as a goal with a missing subgoal; reading them
    # back from the goals (rather than from a second table) keeps one source of
    # truth for "what is not possible".
    for goal in state.goals:
        for sub in goal.subgoals:
            if sub.realisation != "missing":
                continue
            concept = goal.concepts[0] if goal.concepts else sub.skill_id
            out.append(Unknown(
                id="", text=f"no skill provides {concept}",
                kind="missing_capability", concept=str(concept),
                resolvable=False, detail=sub.reason))

    # (b2) a skill that exists but needs a slot nothing in the plan provides.
    for goal_id, skill_id, slot in _slot_gaps(state.goals, registry):
        providers = registry.providers_of(slot)
        out.append(Unknown(
            id="", text=f"{skill_id} needs {slot}, which nothing in this plan "
                        f"provides",
            kind="missing_dependency", concept=slot,
            # Resolvable means "a real skill provides it", so the fix is a
            # planning decision.  Unresolvable means the capability is absent.
            resolvable=bool(providers),
            detail=(f"the plan must also include one of {', '.join(providers)}"
                    if providers else
                    f"no skill in the registry provides {slot}")))
        if providers:
            state.warnings.append(
                f"the plan must add one of {', '.join(providers)} to satisfy "
                f"{skill_id}'s requirement {slot}")

    # (b3) a word in the request that names something no skill models.  Kept
    # separate from (b): (b) reads the reading, this reads the request, and the
    # whole reason (b) misses "lava" is that the reading dropped it.
    known = {e.name.lower() for e in state.entities}
    concepts = {c for g in state.goals for c in g.concepts}
    for word in _named_unmodelled(state.original_request, known, concepts):
        role = UNMODELLED.get(word, "thing")
        article = "an" if role[:1] in "aeiou" else "a"
        out.append(Unknown(
            id="", text=f"the request names {article} {role} Boxz has no skill "
                        f"for: {word}",
            kind="missing_capability", concept=word, resolvable=False,
            detail="the build will omit it, and the response must say so"))

    # (c) a clarification the user must answer
    clarification = state.lue.get("clarification") or {}
    if clarification.get("question"):
        out.append(Unknown(
            id="", text=str(clarification["question"]),
            kind="needs_clarification",
            concept=str(clarification.get("ambiguity_type") or ""),
            resolvable=True, detail="the answer resolves this"))
    for ambiguity in state.lue.get("ambiguities") or ():
        if ambiguity.get("severity") == "blocking":
            out.append(Unknown(
                id="", text=str(ambiguity.get("reason") or ambiguity.get("type")),
                kind="needs_clarification",
                concept=str(ambiguity.get("type") or ""), resolvable=True))

    # (d) assumptions: not unknown any more, but stated so the fill-in is visible
    for item in state.lue.get("assumptions") or ():
        out.append(Unknown(id="", text=str(item), kind="assumption",
                           resolvable=True,
                           detail="filled in, not asked about"))

    # (e) deduplicate on (text, kind), then number
    seen: Set[Tuple[str, str]] = set()
    kept: List[Unknown] = []
    for item in out:
        key = (item.text.lower(), item.kind)
        if key in seen:
            continue
        seen.add(key)
        item.id = f"u{len(kept) + 1:02d}"
        kept.append(item)
    return kept


def _slot_gaps(goals: Sequence[Goal],
               registry: SkillRegistry) -> List[Tuple[str, str, str]]:
    """``(goal_id, skill_id, slot)`` for every requirement nothing can provide.

    A skill can exist in the registry and still be unusable in this plan: it
    requires a slot that neither it nor any other selected skill nor the runtime
    provides.  The blueprint validator catches this at plan time, but a task
    state that only knew about *absent skills* would call such a request
    buildable, which is exactly the kind of quiet lie this phase forbids.
    """
    provided = _runtime_slots(registry)
    for goal in goals:
        for sub in goal.subgoals:
            if sub.skill_id:
                provided.update(sub.provides)
    gaps: List[Tuple[str, str, str]] = []
    for goal in goals:
        for sub in goal.subgoals:
            if not sub.skill_id or sub.skill_id not in registry:
                continue
            for slot in sub.requires:
                if slot not in provided:
                    gaps.append((goal.id, sub.skill_id, slot))
    return gaps


def _fatal_slot_gaps(goals: Sequence[Goal], registry: SkillRegistry
                     ) -> List[Tuple[str, str, str]]:
    """Slot gaps that *cannot* be closed: nothing in the registry provides them.

    A gap something in the registry can provide is a planning decision, not a
    missing capability.  "dodge lava and grab gems" needs a player before a
    collectible can exist, and ``create_player`` exists -- calling that
    "unsupported" would be wrong in the direction of refusing work Boxz can do.
    """
    return [(gid, skill, slot) for gid, skill, slot in _slot_gaps(goals, registry)
            if not registry.providers_of(slot)]


def _build_graph(state: TaskState, registry: SkillRegistry) -> DependencyGraph:
    """Order goals, then check the four ways an order can fail to exist."""
    skills: List[str] = []
    for goal in state.goals:
        for sid in goal.skill_ids:
            if sid not in skills:
                skills.append(sid)

    skill_edges = _decompose_slot_graph(skills, registry)
    skill_order, cycles = _topological(skills, skill_edges)

    graph = DependencyGraph(nodes=[g.id for g in state.goals])
    skill_to_goal: Dict[str, str] = {}
    for goal in state.goals:
        for sid in goal.skill_ids:
            skill_to_goal.setdefault(sid, goal.id)

    # Inter-goal edges: a skill dependency inside a goal is a self-edge and is
    # ignored; one across goals becomes a real ordering constraint.
    for sid, deps in skill_edges.items():
        goal_id = skill_to_goal.get(sid)
        if goal_id is None:
            continue
        for dep in deps:
            dep_goal = skill_to_goal.get(dep)
            if dep_goal is None or dep_goal == goal_id:
                continue
            graph.edges.setdefault(goal_id, [])
            if dep_goal not in graph.edges[goal_id]:
                graph.edges[goal_id].append(dep_goal)

    # Every goal id must appear in ``edges`` so a consumer iterating it sees the
    # whole node set, not only the ones with dependencies.
    for goal in state.goals:
        graph.edges.setdefault(goal.id, [])
        graph.edges[goal.id].sort()

    # Ordering tie-break: goal kind, then id.  This is the one place the
    # narrative order (understand -> establish -> present -> behave) survives.
    kinds = {g.id: KIND_ORDER.get(g.kind, 99) for g in state.goals}
    order, goal_cycles = _topological(graph.nodes, graph.edges, tie_break=kinds)
    graph.order = order
    graph.cycles = goal_cycles
    for cyc in cycles:
        mapped = sorted({skill_to_goal.get(s, "") for s in cyc} - {""})
        if len(mapped) > 1 and mapped not in graph.cycles:
            graph.cycles.append(mapped)

    # Dangling: an edge naming a goal that is not in the graph.
    for node, deps in graph.edges.items():
        for dep in deps:
            if dep not in graph.nodes:
                graph.dangling.append(f"{node} -> {dep}")

    # Uncompletable: a goal that cannot finish because it needs a skill that
    # does not exist, or depends (transitively) on one.  Reported for the goal
    # itself and everything downstream of it.
    # A goal is completable when its skills exist *and* every slot they need is
    # provided by something in the plan or injected by the runtime.
    gap_goals = {gid for gid, _skill, _slot
                 in _fatal_slot_gaps(state.goals, registry)}
    missing_goals = {g.id for g in state.goals
                     if not g.supported or g.id in gap_goals}
    downstream: Set[str] = set()
    changed = True
    while changed:
        changed = False
        for node, deps in graph.edges.items():
            if node in downstream:
                continue
            if any(d in missing_goals or d in downstream for d in deps):
                downstream.add(node)
                changed = True
    graph.uncompletable = sorted(missing_goals | downstream)

    # Status on each goal, so a caller does not have to re-derive it.
    for goal in state.goals:
        blocking = [d for d in goal.depends_on or graph.edges.get(goal.id, [])
                    if d in graph.uncompletable]
        goal.blocked_by = blocking
        if not goal.supported:
            goal.status = "unsupported"
        elif blocking:
            goal.status = "blocked"
        else:
            goal.status = "pending"
    return graph


def _capability_report(state: TaskState,
                       registry: Optional[SkillRegistry] = None
                       ) -> CapabilityReport:
    """Which goals Boxz can actually complete, and why not when it cannot.

    Two ways to be unsupported, and both count: a goal whose skill does not
    exist at all, and a goal whose skill exists but cannot be composed because a
    slot nothing provides is missing.  Reporting only the first made "needs a
    physics system" look buildable because a skill named physics exists.
    """
    report = CapabilityReport()
    gap_goals: Dict[str, List[str]] = {}
    if registry is not None:
        for goal_id, skill_id, slot in _fatal_slot_gaps(state.goals, registry):
            gap_goals.setdefault(goal_id, []).append(f"{skill_id} needs {slot}")
    for goal in state.goals:
        if goal.supported and goal.id not in gap_goals:
            report.supported.append(goal.id)
        else:
            report.unsupported.append(goal.id)
            for sub in goal.subgoals:
                if not sub.supported:
                    report.explanations.append(
                        f"{sub.description}: {sub.reason}")
            for line in gap_goals.get(goal.id, ()):
                report.explanations.append(f"{line}, which nothing provides")
    for unknown in state.unknowns:
        if unknown.kind == "missing_capability":
            line = unknown.text
            if line not in report.explanations:
                report.explanations.append(line)
    return report


def _completion_criteria(state: TaskState, registry: SkillRegistry) -> List[str]:
    """What must be true for the task to be done -- in *checkable* terms.

    Each line points at something the existing verifier or orchestrator can
    actually observe (an assertion tier, a skill in the composed order, a
    requirement's slot).  A criterion nobody can test is not a criterion.
    """
    criteria: List[str] = []
    if state.task_kind in ("explain", "chat", "math"):
        return [f"an answer to: {state.original_request}"]
    if state.task_kind == "modify_project":
        criteria.append("the existing project still composes and verifies")

    for req in state.requirements:
        if req.polarity == "forbidden":
            criteria.append(f"the built project contains no {req.concept}")
        elif req.unsupported:
            criteria.append(f"NOT MET YET: {req.text} (no skill)")
    if any(r.polarity == "forbidden" for r in state.requirements):
        criteria.append("every forbidden capability is absent from the "
                        "composed skill order")

    for goal in state.goals:
        for sub in goal.subgoals:
            if not sub.supported:
                continue
            if sub.skill_id in registry:
                assertions = registry.get(sub.skill_id).assertions
                tiers = sorted({a.tier for a in assertions})
                criteria.append(
                    f"{sub.skill_id} is in the composed project and its "
                    f"{len(assertions)} assertion(s) pass"
                    + (f" (tiers: {', '.join(tiers)})" if tiers else ""))
    # Deduplicate while keeping order.
    seen: Set[str] = set()
    out: List[str] = []
    for line in criteria:
        if line not in seen:
            seen.add(line)
            out.append(line)
    return out


def _no_stated_goal_is_buildable(state: TaskState) -> bool:
    """True when every goal the *user* stated is unsupported.

    Only a goal with no subgoals (an answer, a question) is exempt, and only
    when it is not a build.  A build request for something with no skill at all
    must not come back ``ready``: the only supported goals would be the shell,
    and shipping a HUD and calling it a tower defence game is the exact failure
    this layer exists to prevent.
    """
    if state.task_kind not in ("build_game", "build_ui", "modify_project"):
        return False
    stated = [g for g in state.goals if g.explicit and g.subgoals]
    return bool(stated) and not any(g.supported for g in stated)


def _status(state: TaskState) -> str:
    if any(c.status == "unsatisfiable" for c in state.constraints):
        return "blocked"
    if state.lue.get("status") == "clarify" or any(
            u.kind == "needs_clarification" for u in state.unknowns):
        return "needs_clarification"
    if state.graph.cycles or state.graph.dangling:
        return "blocked"
    if _no_stated_goal_is_buildable(state):
        return "unsupported"
    if state.capabilities.unsupported:
        return "unsupported"
    if any(u.kind == "missing_capability" for u in state.unknowns):
        return "partial"
    return "ready"


# ------------------------------------------------------------- decomposition
def decompose(lue: Mapping[str, Any],
              planner_reading: Optional[Mapping[str, Any]] = None,
              registry: Optional[SkillRegistry] = None) -> List[Goal]:
    """Split a meaning into goals a real capability can realise.

    The sequence is fixed and comes from the *shape of the problem*, not from an
    example:

    1. ``understand``   the request must be unambiguous enough to act on
    2. ``establish``    the actors, movement and physics the request names
    3. ``present``      what the player sees: HUD, canvas, theme
    4. ``behave``       rules, input and win conditions

    Nothing here is specific to a platformer.  A snake game, a shooter, a UI demo
    and an explain request all pass through the same four steps, and the skills
    each step names are read from the registry, so adding a skill changes the
    decomposition without this file changing.

    A skill is *claimed* by at most one goal, because two goals that both claim
    ``gravity_jump`` would compose it once and one of them would be a lie.  The
    remaining skills of a concept that has already been claimed are recorded as
    already-satisfied subgoals rather than silently dropped.
    """
    registry = registry or SkillRegistry.from_directory()
    reading = dict(planner_reading or {})
    goals: List[Goal] = []
    claim: Dict[str, str] = {}                 # skill id -> goal index (as str)

    def ensure(kind: str, description: str, concepts: Sequence[str],
               explicit: bool) -> Goal:
        # The id is assigned eagerly: ``claim`` stores goal ids, and an empty id
        # would make every goal look like the same owner.
        goal = Goal(id=f"pending{len(goals) + 1}", description=description,
                    kind=kind, concepts=list(concepts), explicit=explicit)
        goals.append(goal)
        return goal

    def attach(goal: Goal, skill_id: str) -> None:
        if skill_id in claim and claim[skill_id] != goal.id:
            return
        claim[skill_id] = goal.id
        requires, provides = _slots_of(registry, skill_id)
        goal.subgoals.append(Subgoal(
            id="", parent_id=goal.id, description=f"provide {skill_id}",
            skill_id=skill_id, requires=requires, provides=provides))

    def add_concept(concept: str, explicit: bool) -> None:
        if any(concept in g.concepts for g in goals):
            return                              # one goal per concept
        skills = _skill_for_concept(concept, registry)
        if not skills:
            if concept in UNSUPPORTED_CONCEPTS:
                goal = ensure("behave", f"{concept} works as the request "
                                        f"describes", [concept], explicit)
                goal.subgoals.append(Subgoal(
                    id="", parent_id=goal.id,
                    description=f"provide a {concept} capability",
                    skill_id="", realisation="missing",
                    reason=UNSUPPORTED_CONCEPTS[concept]))
            return                              # otherwise reported as unknown
        kind = _goal_kind(skills[0], registry)
        goal = ensure(kind, f"{concept} works as the request describes",
                      [concept], explicit)
        for sid in skills:
            if sid not in claim:
                attach(goal, sid)
        # A concept whose only skills are claimed by an earlier goal is
        # *merged* into the goal that owns that skill: the capability is being
        # built, and a second goal claiming the same skill would double-count
        # it.  The concept is recorded on its owner, so ``concept_goal`` still
        # answers "which goal realises jumping?" with the goal that does.
        if not goal.subgoals:
            goals.pop()
            owner_id = next((claim[s] for s in skills if s in claim), "")
            for other in goals:
                if other.id == owner_id and concept not in other.concepts:
                    other.concepts.append(concept)

    task = str(lue.get("task") or "chat")
    genre = lue.get("genre")

    # (0) a non-build task is one goal and no skills.  Claiming a decomposition
    # for "explain gravity" would invent structure the task does not have.
    if task in ("explain", "chat", "math"):
        goal = Goal(id="", description=f"answer: {task}", kind="understand",
                    concepts=[task], explicit=True)
        goals.append(goal)
        return goals

    # (1) clarify first: nothing downstream can be trusted while the request is
    # ambiguous, and the graph will show it blocking everything.
    if str(lue.get("status") or "ready") == "clarify" or lue.get("clarification"):
        clar = lue.get("clarification") or {}
        description = "resolve the ambiguous request"
        if clar.get("question"):
            description = "resolve: " + str(clar["question"])[:80]
        goals.append(Goal(id="", description=description, kind="understand",
                          concepts=["clarification"], explicit=True))

    # (2/3/4) one goal per concept, in the phase its realising skill belongs to.
    #
    # Only concepts the user *implied* or *counted* become goals.  The planner's
    # wider genre table is still consulted, but a genre implication that the
    # user did not ask for is an assumption, not a goal -- turning every
    # platformer implication into a goal would report five "unsupported" goals
    # for a request that is perfectly buildable.
    forbidden = {str(x).lower() for x in lue.get("negated_requirements") or ()}
    explicit_concepts: List[str] = []
    for concept in lue.get("implied_skills") or ():
        name = str(concept)
        if name not in explicit_concepts and name not in forbidden:
            explicit_concepts.append(name)
    for concept in (lue.get("counts") or {}):
        name = str(concept)
        if name not in explicit_concepts and name not in forbidden:
            explicit_concepts.append(name)

    for concept in explicit_concepts:
        add_concept(concept, explicit=True)

    # The planner's own reading is used for things the LUE cannot see: a genre
    # it recognises, and constraints it extracted.  These become *implied*
    # goals, which is why they are marked as such.
    implied = [str(c) for c in reading.get("concepts") or ()
               if str(c) not in forbidden]
    for concept in implied:
        add_concept(concept, explicit=False)

    # A buildable project needs its shell whether or not the user said "HUD".
    # The LUE records this as an assumption, which is where the reader can see
    # it; it is not invented here.
    if task in ("build_game", "build_ui", "modify_project"):
        shell = [s for s in ("ui_overlay", "hud_score")
                 if s in registry and s not in claim]
        if shell:
            goal = ensure("present", "the project has its shell and HUD",
                          ["hud"], explicit=False)
            for sid in shell:
                attach(goal, sid)

    # A style is a goal only when the user named one or a theme was assumed for
    # a build; a theme nobody asked for is presented, not decomposed.
    style = (reading.get("preferences") or {}).get("style")
    style_skill = STYLE_SKILL.get(str(style)) if style else None
    if style_skill and style_skill in registry and style_skill not in claim:
        goal = ensure("present", "the project looks the way the user asked",
                      ["style"], explicit=True)
        attach(goal, style_skill)

    # Order by phase, then by first appearance.  Presentation order, not a
    # dependency claim: the graph decides execution order.
    rank = {c: i for i, c in enumerate(explicit_concepts + implied)}
    goals.sort(key=lambda g: (KIND_ORDER.get(g.kind, 99),
                              rank.get(g.concepts[0], 99) if g.concepts else 99))
    return goals
