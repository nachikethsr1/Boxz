"""The orchestrator: a plan is not a project until it runs and is checked.

These tests are about the *guarantees*, not the pipeline's shape: model output
is never trusted, errors are caught and recorded rather than swallowed, a
repair is kept only when it strictly helps, and nothing is called success
without an acceptance test behind it.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from boxz.plan import Blueprint, DecisionEngine, Orchestrator, SkillChoice
from boxz.plan.blueprint import BlueprintError, parse_blueprint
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


def bp(*skills, task="build_game", goal="x"):
    return Blueprint(task=task, goal=goal,
                     skills=[SkillChoice(id=s) if isinstance(s, str)
                             else SkillChoice(id=s[0], params=s[1])
                             for s in skills])


# --------------------------------------------------------------- validation
def test_an_invalid_plan_never_reaches_the_filesystem(orch, tmp_path):
    run = orch.run(bp("create_player", "gravity_jump"))   # no ui, no controls
    assert run.stage == "validate"
    assert run.ok is False
    assert not list((tmp_path / "projects").glob("*")) if \
        (tmp_path / "projects").exists() else True


def test_validation_names_the_unmet_requirement(orch):
    run = orch.run(bp("create_player", "platform_collide"))
    assert "requires" in run.message or "unmet" in run.message.lower()


# ------------------------------------------------------------------ running
def test_a_good_plan_produces_a_project_and_a_test_report(orch):
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "simple_movement", "hud_score"))
    assert run.ok, run.message
    assert run.stage in ("verified", "repaired")
    assert run.verify is not None
    assert run.verify.passed > 0


def test_the_project_is_persisted_outside_the_plan(orch, tmp_path):
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "simple_movement", "hud_score"))
    root = Path(run.path)
    assert root.parent == Path(orch.workspace)
    for name in ("game.js", "index.html", "style.css", "boxz.json"):
        assert (root / name).exists(), name


def test_execution_records_every_stage(orch):
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "simple_movement", "hud_score"))
    joined = " ".join(run.trace)
    for stage in ("validate", "compose", "verify"):
        assert stage in joined, run.trace


def test_a_broken_skill_is_caught_not_shipped(orch, tmp_path, monkeypatch):
    """Break the landing clamp; the run must fail and name the assertion."""
    real = reg_source = None
    from boxz.skills import Skill
    original = Skill.source

    def sabotaged(self, *a, **kw):
        files = original(self, *a, **kw)
        if self.id == "simple_movement":
            files = [(p, l, b.replace("o.y += o.vy * dt;", ""))
                     for p, l, b in files]
        return files

    monkeypatch.setattr(Skill, "source", sabotaged)
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "gravity_jump", "simple_movement", "platform_collide",
                      "hud_score"))
    assert run.ok is False
    assert run.verify is not None, run.message
    failed = {a.assertion_id for a in run.verify.failures()}
    assert failed, "the sabotage must be visible as a failed assertion"
    assert any("land" in f or "fall" in f or "ground" in f for f in failed)


# ---------------------------------------------------------------- repairing
def test_a_repairable_failure_is_repaired_and_recorded(orch, monkeypatch):
    from boxz.skills import Skill
    original = Skill.source

    calls = {"n": 0}

    def flaky(self, *a, **kw):
        files = original(self, *a, **kw)
        if self.id == "keyboard_controls":
            calls["n"] += 1
            if calls["n"] == 1:          # broken once, then correct
                files = [(p, l, b.replace("var SPEED = __speed__;",
                                          "var SPEED = 0;"))
                         for p, l, b in files]
        return files

    monkeypatch.setattr(Skill, "source", flaky)
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "simple_movement", "hud_score"))
    assert run.repairs, "a repair should have been attempted"
    for record in run.repairs:
        assert record.attempt >= 1
        assert record.reason or record.broke is not None


def test_repairs_are_bounded(orch):
    assert orch.max_repairs >= 1
    assert orch.max_repairs <= 5, "an unbounded repair loop is a hang"


def test_a_hopeless_plan_stops_instead_of_looping(orch, monkeypatch):
    from boxz.skills import Skill
    original = Skill.source

    def always_broken(self, *a, **kw):
        files = original(self, *a, **kw)
        if self.id == "create_player":
            files = [(p, l, b.replace("B.add(", "B.addBroken(", 1))
                     for p, l, b in files]
        return files

    monkeypatch.setattr(Skill, "source", always_broken)
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "simple_movement", "hud_score"))
    assert run.ok is False
    assert len(run.repairs) <= orch.max_repairs


# --------------------------------------------------------- model in the loop
def test_a_hostile_blueprint_from_a_model_is_rejected(reg):
    """Everything a model emits passes through the same validator."""
    for bad in (
        {"task": "build_game", "goal": "x", "skills": [{"id": "rm_rf"}]},
        {"task": "build_game", "goal": "x", "skills": [{"id": "create_player",
                                                        "params": {"x": 1}}]},
        {"task": "hack", "goal": "x", "skills": []},
        {"goal": "x"},
        "not even a dict",
    ):
        with pytest.raises(Exception):
            parse_blueprint(bad, reg)


def test_the_result_is_structured_for_a_caller(orch):
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "simple_movement", "hud_score"))
    d = run.to_dict()
    for key in ("stage", "ok", "message", "trace", "verify", "repairs"):
        assert key in d
    assert d["verify"]["passed"] >= 1
    assert isinstance(d["ok"], bool)


def test_no_claim_of_success_without_tests(orch):
    run = orch.run(bp("ui_overlay", "create_player", "keyboard_controls",
                      "simple_movement", "hud_score"))
    if run.ok:
        assert run.verify is not None
        assert run.verify.failed == 0
        assert "passed" in run.message.lower(), run.message
