"""The reasoning layer's join to the planner it must not replace.

The deterministic planner works and is the baseline.  This module therefore
*observes* it: it runs the unchanged ``DecisionEngine``, keeps its blueprint, and
compares the plan against the task state built from the same request.  It never
mutates the blueprint.  Where the two disagree, the disagreement is returned as
data, with a correction the caller *may* apply.

Why a comparison rather than a rewrite
--------------------------------------
The obvious design -- let the new layer fix the plan -- makes the planner's own
tests meaningless: they would be testing the layer.  The brief for this phase is
explicit that the new layer must not silently override the old one until
comparative evidence justifies it, so:

``ReasonedPlanner.handle``     returns ``state``, ``decision``, ``comparison``.
                               ``decision`` is byte-identical to what
                               ``DecisionEngine.decide`` produces on its own.
``PlanComparison``             what agreed, what did not, and why.
``apply_corrections``          explicit opt-in; returns a *new* skill list and
                               is never called from ``handle``.

The comparison is not cosmetic.  It finds real defects in the current planner,
and ``tests/test_reasoning_layer.py`` pins both the findings and the fact that the
baseline plan is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..nlp.schema import StructuredUnderstanding
from ..skills.registry import SkillRegistry
from .blueprint import Blueprint
from .decision import Decision, DecisionEngine
from .task_state import (
    TaskState, build_task_state, new_task_id,
)
from .understanding import Understood, understand as planner_understand

__all__ = [
    "Correction",
    "PlanComparison",
    "ReasonedTurn",
    "ReasonedPlanner",
]


# ------------------------------------------------------------------ findings
@dataclass
class Correction:
    """One concrete difference between the plan and the state, with a fix.

    ``kind`` is what makes this reviewable rather than magic:

    ``forbidden_skill``    the plan builds something the user forbade
    ``missing_skill``      the state needs a skill the plan does not name
    ``unknown_skill``      the plan names a skill not in the registry
    ``contradiction``      the request itself cannot be satisfied
    ``missing_capability`` the request needs something Boxz cannot do
    """

    kind: str
    detail: str
    skill_id: str = ""
    action: str = ""            # "drop" | "add" | "report"
    severity: str = "warning"   # "error" | "warning" | "info"

    def to_dict(self) -> dict:
        return {"kind": self.kind, "detail": self.detail,
                "skill_id": self.skill_id, "action": self.action,
                "severity": self.severity}


@dataclass
class PlanComparison:
    """What the state and the plan agree on, and what they do not."""

    #: Skills present in both.
    agreed: List[str] = field(default_factory=list)
    #: Skills the planner chose that no goal asked for.
    planner_only: List[str] = field(default_factory=list)
    #: Skills a goal asks for that the plan omits.
    state_only: List[str] = field(default_factory=list)
    corrections: List[Correction] = field(default_factory=list)

    @property
    def agrees(self) -> bool:
        return bool(self.planner_only == []) and bool(self.state_only == []) \
            and not self.corrections

    @property
    def errors(self) -> List[Correction]:
        return [c for c in self.corrections if c.severity == "error"]

    def to_dict(self) -> dict:
        return {"agreed": list(self.agreed),
                "planner_only": list(self.planner_only),
                "state_only": list(self.state_only),
                "corrections": [c.to_dict() for c in self.corrections],
                "agrees": self.agrees}

    def render(self) -> str:
        lines = []
        if self.agreed:
            lines.append("agreed: " + ", ".join(self.agreed))
        if self.planner_only:
            lines.append("planner only: " + ", ".join(self.planner_only))
        if self.state_only:
            lines.append("state only: " + ", ".join(self.state_only))
        for c in self.corrections:
            lines.append(f"[{c.severity}] {c.kind}: {c.detail}")
        if not lines:
            lines.append("the plan and the state agree")
        return "\n".join(lines)


@dataclass
class ReasonedTurn:
    """One turn, with the plan *and* the reasoning that judged it."""

    state: TaskState
    decision: Decision
    comparison: PlanComparison
    #: The unchanged planner's reading, kept for inspection.
    planner_reading: Understood

    @property
    def blueprint(self) -> Optional[Blueprint]:
        return self.decision.blueprint

    def to_dict(self) -> dict:
        return {"state": self.state.to_dict(),
                "decision": self.decision.to_dict(),
                "comparison": self.comparison.to_dict()}

    def render(self) -> str:
        return "\n\n".join([self.state.render(), "---",
                            "planner says: " + self.decision.outcome,
                            self.comparison.render()])


# ------------------------------------------------------------------- layer
class ReasonedPlanner:
    """Deterministic planner, unchanged, plus a task state and a comparison."""

    def __init__(self, registry: Optional[SkillRegistry] = None,
                 engine: Optional[DecisionEngine] = None,
                 language: Any = None) -> None:
        self.registry = registry or SkillRegistry.from_directory()
        self.engine = engine or DecisionEngine(self.registry)
        if language is None:
            from ..nlp.engine import LanguageUnderstandingEngine
            language = LanguageUnderstandingEngine(registry=self.registry)
        self.language = language

    # ------------------------------------------------------------------
    def analyse(self, message: str,
                context: Optional[Mapping[str, Any]] = None,
                project: Optional[Mapping[str, Any]] = None,
                task_id: str = "") -> Tuple[TaskState, Understood]:
        """Request -> (task state, planner reading).  No planning happens here."""
        ctx = dict(context or {})
        understanding = self.language.understand(message, context=ctx or None)
        reading = planner_understand(message, self.registry)
        state = build_task_state(
            message, understanding, self.registry, planner_reading=reading,
            project_state=dict(project or {}), task_id=task_id)
        return state, reading

    def handle(self, message: str,
               context: Optional[Mapping[str, Any]] = None,
               project: Optional[Mapping[str, Any]] = None) -> ReasonedTurn:
        """Run both paths and compare them.  The decision is not modified."""
        state, reading = self.analyse(message, context=context, project=project)
        decision = self.engine.decide(message, dict(context or {}))
        comparison = self.compare(state, decision)
        return ReasonedTurn(state=state, decision=decision,
                            comparison=comparison, planner_reading=reading)

    # ------------------------------------------------------------------
    def compare(self, state: TaskState, decision: Decision) -> PlanComparison:
        """Judge a plan against the state.

        Every finding is derived from the state, never from the request text, so
        this function cannot disagree with the state it is handed.
        """
        planned = list(decision.blueprint.skill_ids()) if decision.blueprint else []
        wanted = [s for s in state.skills() if s in self.registry]
        comparison = PlanComparison(
            agreed=[s for s in planned if s in wanted],
            planner_only=[s for s in planned if s not in wanted],
            state_only=[s for s in wanted if s not in planned],
        )

        # (a) a forbidden thing that was built anyway.  This is the finding that
        # matters most: it is the difference between a plan that is wrong and a
        # plan that is the opposite of what was asked for.
        forbidden = [r for r in state.requirements if r.polarity == "forbidden"]
        for requirement in forbidden:
            for skill_id in [s for s in requirement.skill_id.split(",") if s]:
                if skill_id in planned:
                    comparison.corrections.append(Correction(
                        kind="forbidden_skill", skill_id=skill_id,
                        action="drop", severity="error",
                        detail=(f"the plan builds {skill_id} but "
                                f"{state.original_request!r} forbids "
                                f"{requirement.concept}")))

        # (b) a skill the plan names that the registry does not have.  The
        # blueprint's own validator catches this, but a comparison that trusted
        # it would say "no findings" for a plan that cannot be composed.
        for skill_id in planned:
            if skill_id not in self.registry:
                comparison.corrections.append(Correction(
                    kind="unknown_skill", skill_id=skill_id, action="report",
                    severity="error",
                    detail=f"the plan names {skill_id!r}, which is not in the "
                           f"registry"))

        # (c) a capability the request needs that nothing provides.  Reported,
        # never substituted -- the whole honesty policy is this line.
        reported: set = set()
        for unknown in state.unknowns:
            if unknown.kind == "missing_capability" and unknown.concept not in reported:
                reported.add(unknown.concept)
                comparison.corrections.append(Correction(
                    kind="missing_capability", action="report",
                    severity="warning", detail=unknown.text,
                    skill_id=unknown.concept))

        # (d) the request contradicts itself.
        for constraint in state.constraints:
            if constraint.status == "unsatisfiable":
                comparison.corrections.append(Correction(
                    kind="contradiction", action="report", severity="error",
                    detail=f"{constraint.text}: {constraint.detail}"))

        # (e) a skill a *supported* goal needs that the plan omits.  Only for
        # goals the user asked for: an implied goal the planner skipped is a
        # design difference, not a defect.
        explicit_skills: List[str] = []
        for goal in state.goals:
            if goal.explicit and goal.supported:
                explicit_skills.extend(goal.skill_ids)
        for skill_id in explicit_skills:
            if skill_id in self.registry and skill_id not in planned:
                comparison.corrections.append(Correction(
                    kind="missing_skill", skill_id=skill_id, action="add",
                    severity="warning",
                    detail=f"a goal states {skill_id} is needed, but the plan "
                           f"does not include it"))
        return comparison

    # ------------------------------------------------------------------
    def apply_corrections(self, state: TaskState, skills: Sequence[str],
                          corrections: Sequence[Correction]
                          ) -> List[str]:
        """Return a corrected skill list.  Explicit opt-in; never automatic.

        Only two actions are mechanical enough to be safe: dropping a skill the
        user forbade, and adding a skill a stated goal needs.  ``report`` actions
        change nothing -- a missing capability cannot be corrected by editing a
        list, and pretending otherwise is the failure this project keeps
        guarding against.
        """
        out = list(skills)
        for correction in corrections:
            if correction.action == "drop" and correction.skill_id in out:
                out.remove(correction.skill_id)
            elif (correction.action == "add" and correction.skill_id
                  and correction.skill_id in self.registry
                  and correction.skill_id not in out):
                out.append(correction.skill_id)
        return out

    # ------------------------------------------------------------------
    def describe(self, message: str) -> str:
        """A one-call explanation of a request, for a CLI or a test failure."""
        state, _ = self.analyse(message)
        return state.render()
