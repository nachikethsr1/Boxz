"""The reasoning layer's compatibility contract with the deterministic planner.

The brief for this phase says the new layer must not replace the planner, must
not silently override it, and must only earn the right to advise it through
comparative evidence.  These tests are that evidence, stated as assertions:

* the planner's own output is unchanged (parity);
* every finding the layer reports is reproducible from the state alone;
* no correction is ever applied automatically;
* the layer declines to claim research, execution or repair ability.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from boxz.nlp.engine import LanguageUnderstandingEngine
from boxz.plan.blueprint import validate_semantic
from boxz.plan.decision import DecisionEngine
from boxz.plan.reasoning import ReasonedPlanner
from boxz.plan.task_state import TaskState
from boxz.skills.registry import SkillRegistry

SKILLS = Path("data/skills")

CASES = [
    "make a platformer",
    "make a platformer with 3 enemies and no coins",
    "a snake game with wrap around edges",
    "make a shooter with health",
    "make a game with a boss",
    "make a multiplayer game",
    "make a candy platformer",
    "explain how gravity works",
    "make the player faster",
]


@pytest.fixture(scope="module")
def registry() -> SkillRegistry:
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def layer(registry: SkillRegistry) -> ReasonedPlanner:
    return ReasonedPlanner(
        registry=registry, engine=DecisionEngine(registry),
        language=LanguageUnderstandingEngine(registry=registry))


# ------------------------------------------------------------------- parity
@pytest.mark.parametrize("text", CASES)
def test_the_planner_output_is_identical_with_and_without_the_layer(text, layer,
                                                                    registry):
    plain = DecisionEngine(registry).decide(text)
    reasoned = layer.handle(text).decision
    assert reasoned.outcome == plain.outcome
    assert reasoned.reason == plain.reason
    assert (reasoned.blueprint.to_dict() if reasoned.blueprint else None) == \
        (plain.blueprint.to_dict() if plain.blueprint else None)
    # The judgement is extra; it did not change the decision.
    assert isinstance(reasoned, type(plain))


@pytest.mark.parametrize("text", CASES)
def test_observing_a_plan_never_mutates_it(text, layer):
    turn = layer.handle(text)
    before = turn.blueprint.to_dict() if turn.blueprint else None
    # Applying corrections produces a new list; the blueprint is untouched.
    if turn.blueprint:
        layer.apply_corrections(turn.state, turn.blueprint.skill_ids(),
                                 turn.comparison.corrections)
    after = turn.blueprint.to_dict() if turn.blueprint else None
    assert after == before


def test_a_plan_the_planner_emits_still_validates(layer, registry):
    """The layer must not break the planner's own contract."""
    for text in ("make a platformer", "a snake game", "make a shooter"):
        decision = layer.handle(text).decision
        if decision.blueprint is not None:
            validate_semantic(decision.blueprint, registry)


# --------------------------------------------------------------- findings
def test_a_forbidden_skill_foreseen_by_the_state_is_named(layer):
    turn = layer.handle("make a platformer with 3 enemies and no coins")
    forbidden = [c for c in turn.comparison.corrections
                 if c.kind == "forbidden_skill"]
    assert forbidden, turn.comparison.render()
    assert forbidden[0].skill_id == "collectible"
    assert forbidden[0].severity == "error"


def test_a_supported_request_produces_no_errors(layer):
    turn = layer.handle("make a platformer with 3 enemies")
    assert not [c for c in turn.comparison.corrections
                if c.severity == "error"], turn.comparison.render()
    assert turn.state.status == "ready"


def test_a_missing_capability_is_a_warning_not_an_invention(layer, registry):
    turn = layer.handle("make a multiplayer game")
    missing = [c for c in turn.comparison.corrections
               if c.kind == "missing_capability"]
    assert missing
    assert turn.decision.outcome == "refuse"          # the planner agrees
    if turn.blueprint is not None:
        for skill_id in turn.blueprint.skill_ids():
            assert skill_id in registry


def test_the_comparison_is_derived_only_from_state_and_plan(layer):
    """Re-running the comparison by hand gives the same answer."""
    turn = layer.handle("make a platformer with 3 enemies and no coins")
    again = layer.compare(turn.state, turn.decision)
    assert again.to_dict() == turn.comparison.to_dict()


# --------------------------------------------------------------- honesty
def test_the_layer_claims_no_research_execution_or_repair(layer):
    """Nothing in the layer's *own* surface promises those stages.

    The nested planner payload legitimately carries ``needs_research: false``;
    that is the planner's own field and it says the opposite of a claim.  What
    is checked here is that the layer adds no capability of its own: its public
    names, its module exports and its turn payload mention none of the stages
    this phase does not implement.
    """
    import boxz.plan.reasoning as module

    public = [n for n in dir(module.ReasonedPlanner) if not n.startswith("_")]
    for claim in ("research", "execute", "run", "repair", "verify", "diagnose"):
        assert not any(claim in name.lower() for name in public), (
            f"ReasonedPlanner exposes {claim!r}-sounding API {public}; this "
            f"phase implements none of those stages")
        assert not any(claim in n.lower() for n in module.__all__), module.__all__

    turn = layer.handle("make a platformer")
    assert set(turn.to_dict()) == {"state", "decision", "comparison"}
    # The turn offers no method that executes anything.
    assert not any(hasattr(turn, n) for n in ("run", "execute", "verify"))


def test_an_explain_request_gets_no_project_requirements(layer):
    turn = layer.handle("explain how gravity works")
    assert turn.state.task_kind == "explain"
    assert [r for r in turn.state.requirements] == []
    assert turn.state.completion_criteria == [
        "an answer to: explain how gravity works"]


# --------------------------------------------------------------- serialisation
def test_the_whole_turn_is_serialisable(layer):
    import json
    turn = layer.handle("make a platformer with 3 enemies and no coins")
    payload = json.loads(json.dumps(turn.to_dict()))
    restored = TaskState.from_dict(payload["state"])
    assert restored.graph.order == turn.state.graph.order
    assert payload["comparison"]["agrees"] == turn.comparison.agrees


# ------------------------------------------------------------------- cli
def test_the_documented_cli_command_runs(capsys):
    """A documented command that does not run is a doc bug; this pins it."""
    from boxz.plan.reasoning_cli import main
    assert main(["make", "a", "platformer", "with", "no", "coins"]) == 0
    out = capsys.readouterr().out
    assert "dependencies:" in out
    assert "planner says:" in out
    assert "forbids: no collectibles" in out
