"""Confirmed requirements must reach the artifact, not the log.

These tests exist because the defect they guard was invisible from the
conversation layer's side: the layer stored "villain is robot", passed it in the
context, and the planner built a generic platformer.  Every assertion here
therefore inspects what was *built* -- the blueprint, the skill parameters, and
the generated ``game.js`` -- and the ones that need behaviour run the artifact in
the headless harness rather than searching it for a string.

A test that passed because the word "robot" appeared in a comment would be
worthless: the game has to contain a robot villain that does something.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.plan.integration import PlannerAdapter
from boxz.plan.requirements import parse_requirements
from boxz.skills.composer import Composer
from boxz.skills.registry import SkillRegistry

@pytest.fixture(scope="module")
def registry():
    return SkillRegistry.from_directory("data/skills")


@pytest.fixture()
def planner(registry, tmp_path):
    return PlannerAdapter(registry=registry, workspace=str(tmp_path))


def _built(planner, path: Path = None) -> dict:
    """The manifest of the project the planner just wrote."""
    root = Path(path or planner.orchestrator.workspace)
    projects = [p for p in root.iterdir() if (p / "boxz.json").is_file()]
    assert projects, f"no project was written under {root}"
    return json.loads((projects[0] / "boxz.json").read_text())


def _source(planner, path: Path = None) -> str:
    root = Path(path or planner.orchestrator.workspace)
    projects = [p for p in root.iterdir() if (p / "game.js").is_file()]
    return (projects[0] / "game.js").read_text()


def _skills(manifest: dict) -> list:
    return list(manifest.get("skills") or [])


# --------------------------------------------------------------------- A
def test_a_adventure_game_with_a_robot_villain_is_built_with_one(planner):
    """A. The whole point: the villain the user described exists in the game."""
    reply = planner.handle(
        "build it",
        {"confirmed_requirements": ["an adventure game", "villain is robot"]})
    assert reply.handled, reply.text
    assert reply.outcome == "verified", reply.text

    manifest = _built(planner)
    assert "villain" in _skills(manifest), \
        "the villain the user described reached no skill"
    assert "quest" in _skills(manifest), "an adventure game needs quests"

    params = manifest["params"]["villain"]
    assert params["kind"] == "robot", params
    assert params["ability"], "a villain with no ability is not the character asked for"
    assert "robot" in params["label"]

    # The artifact, not the manifest.  A single-villain project configures the
    # skill with scalar parameters and the skill builds one villain from them;
    # a multi-villain one passes a cast.  Both are asserted behaviourally, so
    # this test does not pin the shape of the generated literal.
    source = _source(planner)
    assert "ctx.fillRect(v.x + v.w * 0.2" in source, \
        "the robot branch of the drawing code is not in the artifact"
    page = _probe(planner, [
        ("is_robot", "BOXZ.withRole('villain')[0].kind === 'robot'"),
        ("exactly_one", "BOXZ.withRole('villain').length === 1"),
    ])
    assert page["is_robot"] == "pass"
    assert page["exactly_one"] == "pass"


def test_a_robot_villain_is_not_drawn_as_a_dragon(planner):
    """The revision must *replace* the villain, not add a second one."""
    planner.handle("build it", {"confirmed_requirements": ["villain is dragon"]})
    planner.handle("build it", {"confirmed_requirements": ["villain is robot"]})
    page = _probe(planner, [
        ("exactly_one", "BOXZ.withRole('villain').length === 1"),
        ("is_robot", "BOXZ.withRole('villain')[0].kind === 'robot'"),
        ("no_dragon", "BOXZ.withRole('villain').every(function(v){return v.kind!=='dragon'})"),
    ])
    assert page["exactly_one"] == "pass", \
        "a revision must replace the villain, not spawn a second one"
    assert page["is_robot"] == "pass"
    assert page["no_dragon"] == "pass"


# --------------------------------------------------------------------- B
def test_b_adventure_game_with_quests_has_real_quests(planner):
    """B. "Add quests" must produce objectives, not a counter that happens to move."""
    reply = planner.handle(
        "build it",
        {"confirmed_requirements": ["an adventure game with quests"]})
    assert reply.outcome == "verified", reply.text

    manifest = _built(planner)
    assert "quest" in _skills(manifest)
    assert int(manifest["params"]["quest"].get("count", 3)) >= 1

    # Behaviour: only the current quest completes, and all of them win the game.
    page = _probe(planner, [
        ("quests_exist", "BOXZ.withRole('quest').length >= 1"),
        ("out_of_order_ignored",
         "var q=BOXZ.withRole('quest');var p=BOXZ.get('player');"
         "p.x=q[q.length-1].x;p.y=q[q.length-1].y;BOXZ.step(2);"
         "(BOXZ.state.hud.questsDone===0)"),
        ("in_order_counts",
         "var q=BOXZ.withRole('quest');var p=BOXZ.get('player');"
         "p.x=q[0].x;p.y=q[0].y;BOXZ.step(2);(BOXZ.state.hud.questsDone===1)"),
    ])
    assert page["quests_exist"] == "pass"
    assert page["out_of_order_ignored"] == "pass", "quests must be ordered"
    assert page["in_order_counts"] == "pass"


# --------------------------------------------------------------------- C
def test_c_the_villain_survives_the_whole_handoff(planner):
    """C. Conversation -> context -> blueprint -> parameters -> artifact.

    This is the end-to-end path the defect lived on, driven through the real
    conversation engine rather than by handing the planner a list.
    """
    from boxz.chat.conversation_engine import ConversationEngine

    engine = ConversationEngine(planner=planner)
    for turn in ("I want to make an adventure game.",
                 "The villain should be a robot.",
                 "What should its special ability be?",
                 "Cool, let's build it."):
        engine.handle(turn)

    # 1. the conversation holds the decision
    assert engine.state.slot_value("role:villain") == "robot"
    assert "villain is robot" in engine._confirmed_requirements()

    # 2. it reached a blueprint with the kind as a parameter
    assert "villain" in _skills(_built(planner))

    # 3. and the artifact contains a robot that behaves like one
    page = _probe(planner, [
        ("is_robot", "BOXZ.withRole('villain')[0].kind === 'robot'"),
        ("ability_fires",
         "var v=BOXZ.withRole('villain')[0];var n0=v.shotsFired;"
         "BOXZ.step(120);(v.shotsFired>n0)"),
        ("can_be_destroyed",
         "var v=BOXZ.withRole('villain')[0];var p=BOXZ.get('player');"
         "var n0=v.health;for(var i=0;i<3;i+=1){v.vulnerable=true;"
         "p.x=v.x;p.y=v.y;BOXZ.step(2);}(v.alive===false||v.health<n0)"),
    ])
    for name, status in page.items():
        assert status == "pass", f"{name} failed: the villain is not really there"


# --------------------------------------------------------------------- D
def test_d_an_unsupported_requirement_is_reported_not_dropped(planner):
    """D. A confirmed requirement Boxz cannot build must stop the build."""
    reply = planner.handle(
        "build it",
        {"confirmed_requirements": ["an adventure game", "the game should be 3d"]})
    assert reply.outcome == "refuse", \
        f"a 3d requirement was built around instead of reported: {reply.text}"
    assert "3d" in reply.text.lower()
    assert "Will not" in reply.text or "will not" in reply.text, \
        "the refusal must say it is not quietly building something else"
    assert not list(Path(planner.orchestrator.workspace).glob("*/game.js")), \
        "nothing may be written when the request cannot be honoured"


def test_d_an_unsupported_requirement_is_named(planner):
    reply = planner.handle("build it",
                           {"confirmed_requirements": ["with multiplayer"]})
    assert reply.outcome == "refuse"
    assert "multiplayer" in reply.text.lower()


def test_d_no_requirement_is_silently_dropped(registry):
    """Every confirmed requirement either lands in the plan or is reported."""
    from boxz.plan.decision import DecisionEngine

    engine = DecisionEngine(registry)
    for reqs in (["villain is robot"], ["an adventure game"],
                 ["the game should be 3d"], ["with sound"]):
        d = engine.decide("build it", {"confirmed_requirements": reqs})
        if d.outcome == "build":
            realised = {c["id"] for c in d.blueprint.to_dict()["skills"]}
            parsed = parse_requirements(reqs)
            if parsed.villain:
                assert "villain" in realised, \
                    f"{reqs} built without a villain and said nothing"
        else:
            assert d.outcome == "refuse" and d.message, \
                f"{reqs} neither built nor explained: {d.outcome}"


# --------------------------------------------------------------------- E
def test_e_a_generic_game_request_still_works(planner):
    """E. Requests with no confirmed requirements are unchanged."""
    reply = planner.handle("make a platformer with jumping")
    assert reply.outcome == "verified", reply.text
    manifest = _built(planner)
    assert "gravity_jump" in _skills(manifest)
    assert "platform_collide" in _skills(manifest)
    assert "villain" not in _skills(manifest), \
        "a request that named no villain must not get one"


def test_e_an_empty_requirement_list_changes_nothing(registry):
    from boxz.plan.decision import DecisionEngine

    engine = DecisionEngine(registry)
    for text in ("make a snake game", "make a platformer with jumping",
                 "make a click counter"):
        with_none = engine.decide(text, {"confirmed_requirements": []})
        without = engine.decide(text)
        assert with_none.outcome == without.outcome
        if with_none.blueprint and without.blueprint:
            assert with_none.blueprint.skill_ids() == without.blueprint.skill_ids()


# --------------------------------------------------------------------- F
def test_f_a_requirement_does_not_follow_to_an_unrelated_project():
    """F. The robot belonged to the adventure game, not to the next one."""
    from boxz.chat.conversation_engine import ConversationEngine

    engine = ConversationEngine()
    engine.handle("I want to make an adventure game.")
    engine.handle("The villain should be a robot.")
    assert "villain is robot" in engine._confirmed_requirements()

    engine.handle("Actually, let's make a platformer with jumping instead.")
    requirements = engine._confirmed_requirements()
    assert "villain is robot" not in requirements, \
        "the villain of the adventure game leaked into the platformer"
    assert any("platformer" in r for r in requirements)
    # It is still remembered -- it just is not a requirement of this build.
    assert engine.state.slot_value("role:villain") == "robot"


def test_f_the_new_project_is_built_without_the_old_villain(registry, tmp_path):
    from boxz.chat.conversation_engine import ConversationEngine

    planner = PlannerAdapter(registry=registry, workspace=str(tmp_path))
    engine = ConversationEngine(planner=planner)
    for turn in ("I want to make an adventure game.",
                 "The villain should be a robot.",
                 "Actually, let's make a platformer with jumping instead.",
                 "Cool, let's build it."):
        engine.handle(turn)
    manifest = _built(planner)
    assert "villain" not in _skills(manifest), \
        "the platformer was built with the adventure's villain in it"
    assert "gravity_jump" in _skills(manifest)


# ------------------------------------------------------------------ helpers
def _probe(planner, assertions) -> dict:
    """Run ``assertions`` against the composed project in the headless harness.

    Composing here rather than reading the files by hand means the assertions run
    against the same source the browser would load.
    """
    from boxz.skills.verify import PRELUDE, ProjectVerifier

    manifest = _built(planner)
    composer = Composer(planner.registry)
    project = composer.compose(
        [(s, (manifest.get("params") or {}).get(s, {}))
         for s in _skills(manifest)])

    verifier = ProjectVerifier(planner.registry)
    if not verifier.harness_available():
        pytest.skip("node/jsdom harness not installed")

    import subprocess
    html = project.html()
    html = html.replace('<link rel="stylesheet" href="style.css">',
                        f"<style>\n{project.css()}\n</style>")
    html = html.replace('<script src="game.js"></script>',
                        f"<script>\n{project.javascript()}\n</script>")
    payload = {
        "html": html, "script": PRELUDE,
        "assertions": [{"key": key, "expr": expr, "tier": "headless"}
                       for key, expr in assertions],
    }
    proc = subprocess.run(["node", "probe.mjs"],
                          input=json.dumps(payload).encode(),
                          cwd=str(verifier.probe_dir),
                          capture_output=True, timeout=120)
    out = json.loads(proc.stdout.decode())
    if out.get("_harness_error"):
        pytest.skip(out["_harness_error"])
    return {k: v["status"] for k, v in (out.get("results") or {}).items()}


# --------------------------------------------------------------- behaviour
def test_an_added_part_is_acknowledged_by_name():
    """"Add quests." must not be answered with "Got it."

    The user's own example conversation contains this turn.  A reply that names
    nothing is the robotic tell: it proves the turn was read as noise rather
    than as a change to the design.
    """
    from boxz.chat.conversation_engine import ConversationEngine

    engine = ConversationEngine()
    engine.handle("I want to make an adventure game.")
    turn = engine.handle("Add quests.")
    assert turn.mode == "discuss", "adding a part is a change to the design"
    assert "quests" in turn.text.lower(), \
        f"the reply named nothing: {turn.text!r}"
    assert turn.text.strip() != "Got it."


def test_intent_to_make_a_game_is_not_a_commit():
    """"I want to make a game" opens a conversation; it does not start a build."""
    from boxz.chat.conversation_engine import ConversationEngine

    for text in ("I want to make an adventure game.",
                 "I'd like to build a platformer.",
                 "we want to make a snake game"):
        engine = ConversationEngine()
        turn = engine.handle(text)
        assert turn.mode != "build", f"{text!r} built before it was asked to"

    # A direct request is still a request.
    engine = ConversationEngine()
    assert engine.handle("make me an adventure game").mode == "build"
