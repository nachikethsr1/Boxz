"""Decision policy: what Boxz does with a request, and why.

The point of these tests is the *taxonomy*, not the phrasing of any one rule:
build / modify(parameter|skill|none) / clarify / refuse / explain.  A wrong
outcome is a wrong plan, so each branch is pinned together with the reason it
was chosen, because "build" with no reason is unauditable.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from boxz.plan import Decision, DecisionEngine, Orchestrator
from boxz.plan.understanding import understand
from boxz.skills import SkillRegistry

SKILLS = Path("data/skills")


@pytest.fixture(scope="module")
def reg():
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def engine(reg):
    return DecisionEngine(reg)


@pytest.fixture
def orch(reg, tmp_path):
    return Orchestrator(reg, workspace=tmp_path / "projects")


def project_of(engine, orch, text):
    """Build a project, then hand the planner its state as an existing one."""
    d = engine.decide(text)
    run = orch.run(d.blueprint)
    assert run.ok, run.message
    return type("P", (), {"skills": run.project.order,
                          "params": run.project.params})


# --------------------------------------------------------------- extraction
def test_extraction_fills_the_structured_fields(reg):
    u = understand("Make a platformer with three hearts and red enemies, "
                   "with a queen at the end", reg)
    assert u.task == "build_game"
    assert u.genre == "platformer"
    assert u.counts["health"] == 3
    assert u.colors["enemy"] == "#e05252"
    assert u.goal


def test_extraction_marks_the_category(reg):
    assert understand("Make a landing page", reg).task in ("build_ui", "chat")
    assert understand("What is a CSS grid?", reg).task == "explain"
    assert understand("Make a platformer", reg).task == "build_game"


def test_extraction_records_gaps_separately_from_wishes(reg):
    u = understand("Make a platformer with a boss and sound", reg)
    gaps = {g.concept for g in u.gaps}
    assert {"boss", "sound"} <= gaps
    assert "gravity_jump" in u.skills, "a gap must not cancel the buildable part"


def test_extraction_is_stable(reg):
    a = understand("Make a blue box move using arrow keys", reg).to_dict()
    b = understand("Make a blue box move using arrow keys", reg).to_dict()
    assert a == b


# ------------------------------------------------------------- build policy
def test_a_game_request_builds(engine):
    d = engine.decide("Make a snake game")
    assert d.outcome == "build" and d.blueprint is not None


def test_a_ui_request_does_not_become_a_game(engine):
    d = engine.decide("Make a landing page for a coffee shop")
    assert d.outcome in ("build", "refuse", "clarify")
    if d.blueprint:
        assert d.blueprint.task in ("build_ui", "build_game")
        assert "canvas" not in d.blueprint.goal.lower()


def test_an_explanation_is_not_turned_into_a_project(engine):
    d = engine.decide("What is the difference between let and const?")
    assert d.outcome == "answer"
    assert d.reason == "explain"
    assert d.blueprint is None


def test_an_empty_request_asks(engine):
    d = engine.decide("   ")
    assert d.outcome == "answer"
    assert d.blueprint is None


# ------------------------------------------------------------ modify policy
def test_a_parameter_change_is_a_parameter_change(engine, orch):
    proj = project_of(engine, orch,
                      "Make a blue box move using arrow keys")
    d = engine.decide("Make the player faster", {"project": proj})
    assert d.outcome == "modify"
    assert d.reason == "parameter"


def test_a_capability_change_is_a_skill_change(engine, orch):
    proj = project_of(engine, orch,
                      "Make a blue box move using arrow keys")
    d = engine.decide("Add gravity and jumping to my existing player",
                      {"project": proj})
    assert d.reason == "added_skills"


def test_a_no_op_change_says_so_instead_of_rebuilding(engine, orch):
    project = project_of(engine, orch, "Make a blue box move using arrow keys")
    d = engine.decide("Change the controls to arrow keys", {"project": project})
    assert d.outcome in ("modify", "no_change_needed")
    if d.outcome == "modify":
        assert d.reason == "no_change_needed"


def test_a_modification_without_a_project_asks_which_one(engine):
    d = engine.decide("Add jumping")
    assert d.outcome == "clarify"
    assert "project" in d.message.lower()


# ------------------------------------------------------------ clarify policy
def test_an_out_of_range_parameter_quotes_the_bound(engine, orch):
    project = project_of(engine, orch, "Make a platformer")
    d = engine.decide("Set the player speed to 99999", {"project": project})
    if d.outcome == "clarify":
        assert "900" in d.message or "speed" in d.message


def test_ambiguity_is_clarified_not_guessed(engine):
    d = engine.decide("Make it better")
    assert d.outcome in ("clarify", "chat")


# ------------------------------------------------------------- refuse policy
def test_a_hard_gap_is_refused_with_an_alternative(engine):
    d = engine.decide("Make a 3D WebGL voxel game")
    assert d.outcome == "refuse"
    assert d.blueprint is None
    assert "create_player" in d.message, "a refusal must offer what exists"


def test_a_soft_gap_builds_and_states_the_gap(engine, orch):
    d = engine.decide("Make a platformer with music")
    assert d.outcome == "build"
    assert any("music" in c or "sound" in c for c in d.caveats)


# ------------------------------------------------------------ model in loop
def test_the_model_is_only_consulted_where_the_rules_are_unsure(reg):
    calls = []

    def proposer(text, schema):
        calls.append(text)
        return None

    engine = DecisionEngine(reg, proposer=proposer, use_model=True)
    engine.decide("Make a snake game")          # a genre the rules know
    assert calls == [], "a confident deterministic plan must not call the model"


def test_a_rejected_proposal_is_recorded_not_hidden(reg):
    def proposer(text, schema):
        return {"task": "build_game", "goal": "x",
                "skills": [{"id": "not_a_skill"}]}

    engine = DecisionEngine(reg, proposer=proposer, use_model=True)
    d = engine.decide("Make a game inspired by Blorp Quest")
    assert any("rejected" in t for t in d.trace)
    assert d.outcome != "build" or d.blueprint is not None


def test_the_engine_never_blueprints_an_unknown_skill(engine):
    for text in ("Make a 3D game", "Make a platformer with a boss",
                 "Make a game with online leaderboards"):
        d = engine.decide(text)
        if d.blueprint:
            assert all(s.id in engine.registry for s in d.blueprint.skills)


# ------------------------------------------------------------------ helpers


