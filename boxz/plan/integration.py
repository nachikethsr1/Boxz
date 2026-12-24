"""How the planning engine joins the existing chat turn.

The old order was ``math -> template router -> model``.  That order is kept for
everything it was good at — a known template still builds instantly, and the
168 routing tests still describe the truth — but three things change:

1. **The planner runs before the template router when the router would only
   have guessed.**  Today "make a platformer" produces "did you mean Canvas
   particle effect, Animated CSS buttons, Click counter?".  The planner answers
   it instead, using skills.  The router is not removed: it still wins for the
   requests it handles confidently, because it is deterministic and tested.

2. **The model may propose the blueprint.**  ``ChatEngine(use_model_planner=)``
   passes a proposer that asks the weights for a blueprint and validates it.
   Off by default, because the 30M checkpoint has not been trained for this and
   a flaky planner would make every integration test depend on model weights.

3. **Refusal and clarification are first-class outcomes.**  The turn can end
   with "I cannot do that, here is what I can do" — which is a *success* of the
   honesty policy, not a failure of the engine.

:class:`PlannerAdapter` is the only object the chat layer needs.  It holds no
global state and writes only into the workspace it is given.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

from ..skills.registry import SkillRegistry
from .decision import Decision, DecisionEngine
from .orchestrator import Orchestrator, RunResult

__all__ = ["PlannerAdapter", "PlannerReply"]


@dataclass
class PlannerReply:
    """What the chat layer gets back: a message, and the evidence behind it."""

    handled: bool
    text: str
    outcome: str = ""
    decision: Optional[Decision] = None
    run: Optional[RunResult] = None

    def to_dict(self) -> dict:
        return {
            "handled": self.handled, "text": self.text,
            "outcome": self.outcome,
            "decision": self.decision.to_dict() if self.decision else None,
            "run": self.run.to_dict() if self.run else None,
        }


class PlannerAdapter:
    """Understand -> decide -> build -> verify, behind one method."""

    def __init__(self, registry: Optional[SkillRegistry] = None,
                 workspace: str | Path = "projects",
                 research: Any = None,
                 proposer: Optional[Callable[[str, str], Mapping[str, Any]]] = None,
                 use_model: bool = False,
                 orchestrator: Optional[Orchestrator] = None) -> None:
        self.registry = registry or SkillRegistry.from_directory()
        self.engine = DecisionEngine(self.registry, research=research,
                                     proposer=proposer, use_model=use_model)
        self.orchestrator = orchestrator or Orchestrator(self.registry,
                                                         workspace=workspace)
        #: The most recent successful project, so follow-ups have a target.
        self.current_project: Optional[Dict[str, Any]] = None
        # App supplies the unabridged current request; dialogue summaries can
        # otherwise drop "GTA" before a later "build it" turn.
        self._city_chat_request = ""

    # ------------------------------------------------------------------
    def available(self) -> bool:
        return len(self.registry) > 2      # a registry with only the runtime

    def handle(self, message: str, context: Optional[Mapping[str, Any]] = None
               ) -> PlannerReply:
        # A single reviewed city prototype, not a general executor for the text
        # library. Keep its unsupported requirements explicit and never fall
        # through to an unrelated game when this route cannot satisfy them.
        from . import gta_city
        city_message = self._city_chat_request if gta_city.matches(self._city_chat_request) else message
        if gta_city.matches(city_message):
            gaps = gta_city.unsupported(city_message)
            if gaps:
                return PlannerReply(handled=True, outcome="refuse", text=(
                    "The GTA-style prototype cannot build " + ", ".join(gaps) +
                    ". It supports one small city, walking, a car and a checkpoint. "
                    "Ask for that simpler prototype if you want to try it."))
            run = gta_city.build(Path(self.orchestrator.workspace))
            return PlannerReply(handled=True, text=run.message, outcome=run.stage, run=run)
        # Explicit, feature-free requests only; more ambitious grid games must
        # not be silently replaced with these small, fixed reviewed plans.
        from . import grid_games
        grid_kind = grid_games.matches(self._city_chat_request) or grid_games.matches(message)
        if grid_kind:
            run = grid_games.build(grid_kind, Path(self.orchestrator.workspace))
            return PlannerReply(handled=True, text=run.message, outcome=run.stage, run=run)
        if grid_games.is_grid_build_request(self._city_chat_request or message):
            return PlannerReply(handled=True, outcome="refuse", text=(
                "I can build a basic 2048, Sokoban, or match-3 prototype, but "
                "I cannot promise the additional requirements in that request. "
                "Ask for the basic game if you want to try it."))
        ctx = dict(context or {})
        if self.current_project is not None:
            ctx.setdefault("project", type("ProjectRef", (), self.current_project))

        decision = self.engine.decide(message, ctx)

        if decision.outcome == "answer":
            return PlannerReply(handled=False, text="", outcome="answer",
                                decision=decision)

        if decision.outcome in ("clarify", "refuse"):
            return PlannerReply(handled=True, text=decision.message,
                                outcome=decision.outcome, decision=decision)

        if decision.blueprint is None:         # pragma: no cover - defensive
            return PlannerReply(handled=False, text="", outcome="answer",
                                decision=decision)

        run = self.orchestrator.run(decision.blueprint)
        text = self._compose_text(decision, run)
        if run.ok:
            self.current_project = {
                "skills": list(run.project.order),
                "params": dict(run.project.params),
                "path": str(run.path) if run.path else None,
            }
        return PlannerReply(handled=True, text=text, outcome=run.stage,
                            decision=decision, run=run)

    # ------------------------------------------------------------------
    def _compose_text(self, decision: Decision, run: RunResult) -> str:
        bits: List[str] = []
        if decision.reason == "parameter" and decision.message:
            bits.append(decision.message[0].upper() + decision.message[1:] + ".")
        if decision.reason == "added_skills" and decision.blueprint:
            bits.append("I added " + ", ".join(
                s for s in decision.blueprint.skill_ids()
                if s not in (self.current_project or {}).get("skills", []))
                + " to your project.")
        if run.ok:
            bits.append(run.message)
        else:
            bits.append(run.message)
        for caveat in decision.caveats:
            bits.append("Note: " + caveat + ".")
        return " ".join(bits)
