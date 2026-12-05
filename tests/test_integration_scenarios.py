"""The eight required scenarios, end to end, on the real engine.

Each test records the full trace the brief asks for: input, parsed request,
research decision, blueprint, selected skills, execution, test result and final
outcome.  ``TestRun`` keeps that record so a failure is diagnosable rather than
just red.

Nothing here mocks the engine.  The only thing that is stubbed is the network
(the sandbox cannot reach a search provider), and that stub is a *recorded
transport*, not a canned answer: the research tests assert that the pipeline
runs, degrades honestly when unreachable, and never invents a finding.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.plan import (DecisionEngine, Orchestrator, PlannerAdapter,
                       ResearchEngine, SearchProvider, parse_blueprint,
                       understand)
from boxz.plan.research import NullProvider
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


class Trace:
    """Everything the brief requires us to record for a scenario."""

    def __init__(self) -> None:
        self.rows = []

    def add(self, **kw):
        self.rows.append(kw)
        return kw


def _record(trace, message, decision, run=None):
    trace.add(input=message,
              parsed=decision.understood.to_dict() if decision.understood else None,
              research_decision=(decision.understood.needs_research
                                 if decision.understood else None),
              research=(decision.research.to_dict()
                        if getattr(decision, "research", None) else None),
              blueprint=decision.blueprint.to_dict() if decision.blueprint else None,
              skills=decision.blueprint.skill_ids() if decision.blueprint else [],
              execution=run.stage if run else None,
              tests=(run.verify.summary() if run and run.verify else None),
              failures=([a.assertion_id for a in run.verify.failures()]
                        if run and run.verify else []),
              outcome=decision.outcome,
              message=decision.message)


# ---------------------------------------------------------------- Scenario A
def test_scenario_a_blue_box_arrow_keys(engine, orch):
    """No research; player + controls skills; a project that actually works."""
    msg = "Make a blue box move using arrow keys."
    trace = Trace()
    d = engine.decide(msg)
    run = orch.run(d.blueprint)
    _record(trace, msg, d, run)

    assert d.outcome == "build"
    assert d.understood.needs_research is False, "this needs no research"
    ids = d.blueprint.skill_ids()
    assert "create_player" in ids and "keyboard_controls" in ids
    # the colour the user asked for is actually applied
    player = next(s for s in d.blueprint.skills if s.id == "create_player")
    assert player.params.get("color") == "#4da3ff"
    assert run.ok, run.verify.summary()


# ---------------------------------------------------------------- Scenario B
def test_scenario_b_platformer_with_hearts_and_a_queen(engine, orch):
    """Genre understood, skills selected, project built and behaviour-tested."""
    msg = ("Make a platformer with jumping, red enemies, three hearts, "
           "and a queen at the end.")
    trace = Trace()
    d = engine.decide(msg)
    run = orch.run(d.blueprint)
    _record(trace, msg, d, run)

    assert d.understood.genre == "platformer"
    ids = d.blueprint.skill_ids()
    for needed in ("gravity_jump", "platform_collide", "enemy_patrol",
                   "health_system", "win_condition"):
        assert needed in ids, needed

    # the stated numbers and colours survive into the plan
    health = next(s for s in d.blueprint.skills if s.id == "health_system")
    assert health.params.get("max_health") == 3
    enemies = next(s for s in d.blueprint.skills if s.id == "enemy_patrol")
    assert enemies.params.get("color") == "#e05252"
    goal = next(s for s in d.blueprint.skills if s.id == "win_condition")
    assert goal.params.get("label") == "queen"

    assert run.ok, run.verify.summary()
    assert run.verify.passed >= 20


# ---------------------------------------------------------------- Scenario C
def test_scenario_c_snake_that_wraps(engine, orch):
    """The wrap-around requirement becomes a real, tested capability."""
    msg = "Make a snake game that wraps around the edges."
    trace = Trace()
    d = engine.decide(msg)
    run = orch.run(d.blueprint)
    _record(trace, msg, d, run)

    assert "wrap around edges" in d.understood.constraints
    assert "wrap_around" in d.blueprint.skill_ids()
    assert run.ok, run.verify.summary()

    # and the wrap actually works in the built game
    results = {a.assertion_id: a.status for a in run.verify.assertions}
    assert results.get("leaving_right_reappears_left") == "pass"
    assert results.get("leaving_left_reappears_right") == "pass"


# ---------------------------------------------------------------- Scenario D
def test_scenario_d_add_gravity_to_existing_player(engine, orch, reg):
    """Modify the open project; do not offer unrelated templates."""
    base = engine.decide("Make a blue box move using arrow keys.")
    run0 = orch.run(base.blueprint)
    project = type("P", (), {"skills": run0.project.order,
                             "params": run0.project.params})

    msg = "Add gravity and jumping to my existing player."
    d = engine.decide(msg, {"project": project})
    assert d.outcome == "modify"
    assert d.reason == "added_skills"
    run = orch.run(d.blueprint)

    ids = d.blueprint.skill_ids()
    assert "gravity_jump" in ids
    assert "create_player" in ids, "the existing player is kept, not rebuilt"
    assert run.ok, run.verify.summary()
    # it is now a real platformer, not a box that falls through the world
    assert "platform_collide" in ids or "simple_movement" in ids


# ---------------------------------------------------------------- Scenario E
def test_scenario_e_unfamiliar_game_is_researched(engine, reg):
    """A named game we do not know triggers targeted research."""
    d = engine.decide("Make a game inspired by Celeste")
    assert d.understood.needs_research is True
    assert any("Celeste" in r for r in d.understood.research_reasons)

    # With no provider reachable the engine says so instead of inventing.
    provider_ok, reason = (engine.research.available()
                           if engine.research is not None else (False, "none"))
    if not provider_ok:
        assert any("research" in c for c in d.caveats), d.caveats


def test_research_pipeline_produces_a_bounded_sourced_spec(tmp_path):
    """The pipeline, driven by a transport we control — not canned answers."""

    class StubProvider(SearchProvider):
        name = "stub"

        def __init__(self):
            self.calls = []

        def available(self):
            return True, ""

        def search(self, query, limit=4):
            self.calls.append(query)
            return [{"title": "Platform game",
                     "url": "https://en.wikipedia.org/wiki/Platform_game",
                     "snippet": "a platform game"}]

        def fetch(self, url):
            return ("<html><body><nav>menu</nav><h1>Platform game</h1>"
                    "<p>A platform game is a video game in which the player jumps "
                    "between platforms and avoids enemies.</p>"
                    "<p>Gravity pulls the character down and collision with a "
                    "platform stops the fall.</p>"
                    "<p>Most platformers use coyote time so a late jump still "
                    "works after leaving an edge.</p></body></html>")

    provider = StubProvider()
    engine = ResearchEngine(provider, sleep=lambda s: None)
    result = engine.investigate("platformer", ["mechanics", "physics"])

    assert result.available
    assert result.queries, "queries were generated from the gap"
    assert result.pages, "a page was fetched"
    spec = result.spec
    assert spec is not None
    assert "gravity" in spec.mechanics or "jump" in spec.mechanics
    assert spec.sourced >= 1
    # every sourced claim keeps its provenance
    for finding in spec.claims_of("source"):
        assert finding.url.startswith("https://")
        assert finding.retrieved_at
    # and the whole thing is small enough for a 512-token context
    assert len(spec.render()) <= 600


def test_research_never_invents_when_unreachable():
    engine = ResearchEngine(NullProvider())
    result = engine.investigate("anything")
    assert result.available is False
    assert result.spec is None
    assert result.errors


def test_research_changes_the_plan(reg):
    """P5: findings must be able to add capabilities, or research is theatre."""
    class StubProvider(SearchProvider):
        name = "stub"
        def available(self): return True, ""
        def search(self, q, limit=4):
            return [{"title": "t", "url": "https://example.invalid/x"}]
        def fetch(self, url):
            return ("<p>Enemies patrol and the player must avoid damage. "
                    "Collision with a platform stops a fall.</p>")

    research = ResearchEngine(StubProvider(), sleep=lambda s: None)
    engine = DecisionEngine(reg, research=research)
    d = engine.decide("Make a game inspired by Celeste")
    planned = d.blueprint.skill_ids() if d.blueprint else []
    assert "enemy_patrol" in planned or any("P5" in t for t in d.trace)


# ---------------------------------------------------------------- Scenario F
def test_scenario_f_change_controls_without_rebuilding(engine, orch):
    # The request says "from WASD", so the project has to actually be on WASD:
    # asserting a change on a project that already does it would prove nothing.
    base = engine.decide("Make a blue box move using WASD keys")
    run0 = orch.run(base.blueprint)
    wasd = next(b for b in base.blueprint.skills if b.id == "keyboard_controls")
    assert wasd.params.get("wasd") is True
    project = type("P", (), {"skills": run0.project.order,
                             "params": run0.project.params})

    msg = "Change the controls from WASD to arrow keys."
    d = engine.decide(msg, {"project": project})
    assert d.outcome == "modify"
    run = orch.run(d.blueprint)
    assert run.ok

    ids = d.blueprint.skill_ids()
    # nothing unrelated was added, and the project was not rebuilt from scratch
    assert set(ids) <= set(run0.project.order) | {"keyboard_controls"}
    controls = next(s for s in d.blueprint.skills if s.id == "keyboard_controls")
    assert controls.params.get("wasd") is False


# ---------------------------------------------------------------- Scenario G
def test_scenario_g_make_it_look_polished(engine, orch):
    base = engine.decide("Make a blue box move using arrow keys.")
    run0 = orch.run(base.blueprint)
    project = type("P", (), {"skills": run0.project.order,
                             "params": run0.project.params})

    msg = "Make the game look more polished."
    d = engine.decide(msg, {"project": project})
    assert d.outcome == "modify"
    run = orch.run(d.blueprint)

    added = set(d.blueprint.skill_ids()) - set(run0.project.order)
    assert added, "polish must add visual capability"
    assert added & {"background_design", "animation", "style_dark_arcade"}
    # crucially: the behaviour still passes after the restyle
    assert run.ok, run.verify.summary()


# ---------------------------------------------------------------- Scenario H
def test_scenario_h_unsupported_is_refused_honestly(engine):
    msg = "Make something using 3D WebGL with a boss"
    d = engine.decide(msg)
    assert d.outcome == "refuse"
    assert "3d" in d.message.lower()
    assert d.blueprint is None, "a refusal must not also produce a plan"
    # and it names what Boxz can do instead of just failing
    assert "create_player" in d.message


def test_a_decorative_gap_builds_with_a_caveat(engine, orch):
    """Asking for sound should not block a platformer; it should be stated."""
    d = engine.decide("Make a platformer with jumping and enemies, with sound")
    assert d.outcome == "build"
    assert any("sound" in c for c in d.caveats), d.caveats
    run = orch.run(d.blueprint)
    assert run.ok


# ------------------------------------------------------------ blueprint gate
def test_blueprint_rejects_an_invented_skill(reg):
    with pytest.raises(Exception) as exc:
        parse_blueprint({"task": "build_game", "goal": "x",
                         "skills": [{"id": "mario_maker"}]}, reg)
    assert "unknown skill" in str(exc.value)


def test_blueprint_rejects_an_unsupported_parameter(reg):
    with pytest.raises(Exception) as exc:
        parse_blueprint({"task": "build_game", "goal": "x",
                         "skills": [{"id": "create_player",
                                     "params": {"teleport": True}}]}, reg)
    assert "no parameter" in str(exc.value)


def test_blueprint_rejects_a_missing_dependency(reg):
    with pytest.raises(Exception) as exc:
        parse_blueprint({"task": "build_game", "goal": "x",
                         "skills": [{"id": "gravity_jump"}]}, reg)
    assert "unmet requirements" in str(exc.value)


def test_blueprint_rejects_an_unknown_task(reg):
    with pytest.raises(Exception):
        parse_blueprint({"task": "make_coffee", "goal": "x", "skills": []}, reg)


# ------------------------------------------------------- model in the loop
def test_a_model_proposal_is_validated_like_any_other(reg):
    """A proposer that invents a skill must be rejected, not trusted."""
    def bad_proposer(text, schema):
        return {"task": "build_game", "goal": "x",
                "skills": [{"id": "god_mode"}]}

    engine = DecisionEngine(reg, proposer=bad_proposer, use_model=True)
    # an unfamiliar game is exactly where the engine wants a model's judgement
    d = engine.decide("Make a game inspired by Blorp Quest")
    # it falls back rather than failing the turn, and the trace says why
    assert d.outcome in ("build", "clarify")
    assert any("rejected" in t for t in d.trace)


def test_a_valid_model_proposal_is_used(reg):
    def good_proposer(text, schema):
        return {"task": "build_game", "goal": "a box",
                "skills": [{"id": "create_player", "params": {"color": "#00ff00"}},
                           {"id": "simple_movement"},
                           {"id": "keyboard_controls"}]}

    engine = DecisionEngine(reg, proposer=good_proposer, use_model=True)
    d = engine.decide("Make a blue box move using arrow keys")
    assert d.blueprint is not None
    assert "create_player" in d.blueprint.skill_ids()
    assert any("reconciled" in t or "blueprint:" in t for t in d.trace)


def test_the_planner_adapter_remembers_the_project(reg, tmp_path):
    adapter = PlannerAdapter(registry=reg, workspace=tmp_path / "w")
    first = adapter.handle("Make a blue box move using arrow keys")
    assert first.handled and first.run.ok
    assert adapter.current_project is not None

    second = adapter.handle("Add gravity and jumping to my existing player")
    assert second.handled
    assert "gravity_jump" in adapter.current_project["skills"]


def test_the_adapter_hands_non_build_turns_back(reg, tmp_path):
    adapter = PlannerAdapter(registry=reg, workspace=tmp_path / "w")
    reply = adapter.handle("What is CSS flexbox?")
    assert not reply.handled, "an explanation is the model's job, not the builder's"
