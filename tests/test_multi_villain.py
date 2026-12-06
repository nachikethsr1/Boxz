"""Multiple villains, each with its own identity and its own decisions.

Patch 1 could design one antagonist.  A second one did not error -- it
*silently replaced* the first, because every villain decision was stored under
one shared slot (``role:villain``) and "a decision replaces the previous
decision" is the right rule for one slot and the wrong rule for two characters.

These tests are written against the behaviour, not the generated source: the
claims that matter (two villains exist, each keeps its own ability, changing one
leaves the other alone) are checked by running the composed project in the
headless harness and asking the runtime what is in the scene.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.chat.conversation_engine import ConversationEngine
from boxz.chat.conversation import Villain
from boxz.chat.identity import identity_for, parse_slot, make_slot
from boxz.plan.integration import PlannerAdapter
from boxz.skills.composer import Composer
from boxz.skills.registry import SkillRegistry


@pytest.fixture(scope="module")
def registry():
    return SkillRegistry.from_directory("data/skills")


@pytest.fixture()
def planner(registry, tmp_path):
    return PlannerAdapter(registry=registry, workspace=str(tmp_path))


# ------------------------------------------------------------------ helpers
def _cast(engine):
    return [(v.identity, v.kind, v.ability) for v in engine.state.villains]


def _built(planner) -> dict:
    root = Path(planner.orchestrator.workspace)
    projects = [p for p in root.iterdir() if (p / "boxz.json").is_file()]
    assert projects, f"no project written under {root}"
    return json.loads((projects[0] / "boxz.json").read_text())


def _probe(planner, assertions) -> dict:
    """Run assertions against the composed project in the node/jsdom harness."""
    from boxz.skills.verify import PRELUDE, ProjectVerifier

    manifest = _built(planner)
    project = Composer(planner.registry).compose(
        [(s, (manifest.get("params") or {}).get(s, {}))
         for s in manifest["skills"]])
    verifier = ProjectVerifier(planner.registry)
    if not verifier.harness_available():
        pytest.skip("node/jsdom harness not installed")

    import subprocess
    html = project.html().replace(
        '<link rel="stylesheet" href="style.css">',
        f"<style>\n{project.css()}\n</style>").replace(
        '<script src="game.js"></script>',
        f"<script>\n{project.javascript()}\n</script>")
    payload = {"html": html, "script": PRELUDE,
               "assertions": [{"key": k, "expr": e, "tier": "headless"}
                              for k, e in assertions]}
    proc = subprocess.run(["node", "probe.mjs"],
                          input=json.dumps(payload).encode(),
                          cwd=str(verifier.probe_dir),
                          capture_output=True, timeout=120)
    out = json.loads(proc.stdout.decode())
    if out.get("_harness_error"):
        pytest.skip(out["_harness_error"])
    return {k: v["status"] for k, v in (out.get("results") or {}).items()}


TWO_VILLAINS = [
    {"identity": "villain_robot", "kind": "robot", "ability": "laser"},
    {"identity": "villain_dragon", "kind": "dragon", "ability": "fire_breath",
     "final_boss": True},
]


# ------------------------------------------------------- identity primitives
def test_slot_grammar_is_lossless_and_backward_compatible():
    for slot in ("role:villain", "role:villain:robot", "role:villain:robot.ability",
                 "setting:sky", "role:villain:robot_2.health"):
        assert parse_slot(slot).slot() == slot, slot
    # The Patch 1 slot keeps its exact meaning.
    ref = parse_slot("role:villain")
    assert (ref.namespace, ref.role, ref.identity, ref.prop) == ("role", "villain", "", "")
    assert make_slot("villain", namespace="role") == "role:villain"


def test_identity_is_stable_and_does_not_collide():
    assert identity_for("robot") == "villain_robot"
    assert identity_for("robot", ["villain_robot"]) == "villain_robot_2"
    assert identity_for("robot", ["villain_robot", "villain_robot_2"]) == "villain_robot_3"
    assert identity_for("dragon") == "villain_dragon"


def test_identity_is_separate_from_kind():
    """Changing the kind must not change the identity."""
    engine = ConversationEngine()
    engine.handle("Make an adventure game.")
    engine.handle("Add a dragon villain.")
    identity = engine.state.villains[0].identity
    engine.handle("Make the dragon a ghost.")
    villain = engine.state.villains[0]
    assert villain.kind == "ghost"
    assert villain.identity == identity, "the identity changed with the kind"


# ------------------------------------------------ 1/2/3: two villains coexist
def test_two_villains_coexist_with_distinct_identities(planner):
    """1 & 2. Two villains can coexist, and they are different villains."""
    reply = planner.handle(
        "build it", {"confirmed_requirements": ["an adventure game"],
                     "villains": TWO_VILLAINS})
    assert reply.outcome == "verified", reply.text

    page = _probe(planner, [
        ("two", "BOXZ.withRole('villain').length === 2"),
        ("distinct", "BOXZ.withRole('villain').map(function(v){return v.identity})"
                     ".join(',') === 'villain_robot,villain_dragon'"),
        ("kinds", "var v=BOXZ.withRole('villain');"
                  "(v[0].kind==='robot' && v[1].kind==='dragon')"),
    ])
    assert page["two"] == "pass", "the second villain must not replace the first"
    assert page["distinct"] == "pass"
    assert page["kinds"] == "pass"


def test_abilities_stay_independent(planner):
    """3. Each villain keeps its own ability through the whole handoff."""
    planner.handle("build it", {"confirmed_requirements": ["an adventure game"],
                                "villains": TWO_VILLAINS})
    page = _probe(planner, [
        ("abilities", "var v=BOXZ.withRole('villain');"
                      "(v[0].ability==='laser' && v[1].ability==='fire_breath')"),
        ("both_fire", "BOXZ.step(150);BOXZ.withRole('villain')"
                      ".every(function(v){return v.shotsFired>0})"),
        ("shots_carry_owner", "BOXZ.all().filter(function(o){"
                              "return o.role==='villain_shot'})"
                              ".every(function(s){return !!s.owner})"),
    ])
    assert page["abilities"] == "pass", "the two abilities were merged or swapped"
    assert page["both_fire"] == "pass", "one villain stood in for the other"
    assert page["shots_carry_owner"] == "pass"


def test_health_values_stay_independent(planner):
    """4. Damage to one villain does not touch the other's health."""
    cast = [{"identity": "villain_robot", "kind": "robot", "ability": "laser",
             "health": 5},
            {"identity": "villain_dragon", "kind": "dragon",
             "ability": "fire_breath", "health": 2}]
    planner.handle("build it", {"confirmed_requirements": ["an adventure game"],
                                "villains": cast})
    page = _probe(planner, [
        ("separate_health", "var v=BOXZ.withRole('villain');"
                            "(v[0].health===5 && v[1].health===2)"),
        ("damage_is_local",
         "var v=BOXZ.withRole('villain');var p=BOXZ.get('player');"
         "var h1=v[1].health;for(var i=0;i<2;i+=1){v[0].vulnerable=true;"
         "p.x=v[0].x;p.y=v[0].y;BOXZ.step(2);}"
         "(v[0].health<v[0].maxHealth && v[1].health===h1)"),
    ])
    assert page["separate_health"] == "pass"
    assert page["damage_is_local"] == "pass", \
        "hurting one villain changed the other's health"


def test_final_boss_belongs_to_one_villain(planner):
    planner.handle("build it", {"confirmed_requirements": ["an adventure game"],
                                "villains": TWO_VILLAINS})
    page = _probe(planner, [
        ("only_dragon", "var v=BOXZ.withRole('villain');"
                        "(!v[0].finalBoss && v[1].finalBoss===true)"),
    ])
    assert page["only_dragon"] == "pass"


# ------------------------------------------- 5/6/7: revisions preserve the rest
def test_changing_one_villain_does_not_alter_the_other():
    """5. A revision is scoped to the villain it names."""
    engine = ConversationEngine()
    for turn in ("Make an adventure game.", "Add a robot villain.",
                 "Add a dragon villain.", "Give the robot a laser.",
                 "Give the dragon fire breath."):
        engine.handle(turn)
    before_dragon = engine.state.villain("villain_dragon").ability
    engine.handle("Give the robot a shield instead of a laser.")
    assert engine.state.villain("villain_robot").ability == "shield"
    assert engine.state.villain("villain_dragon").ability == before_dragon, \
        "editing the robot changed the dragon"


def test_removing_one_villain_leaves_the_other(planner):
    """6. Removal is scoped, and the removed villain leaves the artifact."""
    engine = ConversationEngine()
    for turn in ("Make an adventure game.", "Add a robot villain.",
                 "Add a dragon villain.", "Remove the robot."):
        engine.handle(turn)
    assert [v.identity for v in engine.state.villains] == ["villain_dragon"]

    # And a build of that state contains only the survivor.
    reply = planner.handle(
        "build it", {"confirmed_requirements": engine._confirmed_requirements(),
                     "villains": [v.to_dict() for v in engine.state.villains]})
    assert reply.outcome == "verified", reply.text
    page = _probe(planner, [
        ("one", "BOXZ.withRole('villain').length === 1"),
        ("survivor", "BOXZ.withRole('villain')[0].kind === 'dragon'"),
    ])
    assert page["one"] == "pass", "the removed villain is still in the game"
    assert page["survivor"] == "pass"


def test_adding_a_second_villain_does_not_duplicate_the_first():
    """7. "Add another dragon" produces a second dragon, not a copy of the first."""
    engine = ConversationEngine()
    for turn in ("Make an adventure game.", "Add a dragon villain.",
                 "Add another dragon."):
        engine.handle(turn)
    identities = [v.identity for v in engine.state.villains]
    assert len(identities) == 2, "the second dragon replaced the first"
    assert len(set(identities)) == 2, f"identities collided: {identities}"
    assert identities == ["villain_dragon", "villain_dragon_2"]


def test_repeated_revisions_do_not_accumulate_entities(planner):
    engine = ConversationEngine()
    for turn in ("Make an adventure game.", "Add a robot villain.",
                 "Add a dragon villain.", "Make the dragon a ghost.",
                 "Make the ghost a slime.", "Give the robot 5 health.",
                 "Give the robot 2 health."):
        engine.handle(turn)
    assert len(engine.state.villains) == 2, "revisions created extra villains"
    # The final ability/health is the last one stated, not a pile of them.
    assert engine.state.villain("villain_robot").health == 2

    reply = planner.handle(
        "build it", {"confirmed_requirements": engine._confirmed_requirements(),
                     "villains": [v.to_dict() for v in engine.state.villains]})
    assert reply.outcome == "verified", reply.text
    page = _probe(planner, [("exactly_two",
                             "BOXZ.withRole('villain').length === 2")])
    assert page["exactly_two"] == "pass", \
        "repeated revisions left duplicate villains in the artifact"


# ------------------------------------------------- 8: ambiguous references
def test_an_ambiguous_reference_asks_and_changes_nothing():
    """8. "Make it stronger" with two villains must not pick one."""
    engine = ConversationEngine()
    for turn in ("Make an adventure game.", "Add a robot villain.",
                 "Add a dragon villain."):
        engine.handle(turn)
    before = _cast(engine)
    turn = engine.handle("Make it stronger.")
    assert turn.action == "ask", f"an ambiguous reference was guessed: {turn.text}"
    assert "which villain" in turn.text.lower()
    assert _cast(engine) == before, "an ambiguous reference modified something"


def test_a_pronoun_resolves_once_a_villain_has_been_discussed():
    """The complement: after naming one, "it" is not ambiguous any more."""
    engine = ConversationEngine()
    for turn in ("Make an adventure game.", "Add a robot villain.",
                 "Add a dragon villain.", "Give the robot a laser."):
        engine.handle(turn)
    turn = engine.handle("Make it stronger.")
    assert turn.action != "ask", turn.text
    robot = engine.state.villain("villain_robot")
    assert robot.health > 0, "the pronoun did not resolve to the robot"


# --------------------------------------------- 9/10: compatibility and leakage
def test_a_single_villain_conversation_still_works(planner):
    """9. Every Patch 1 conversation must keep working, unchanged."""
    engine = ConversationEngine(planner=planner)
    for turn in ("Brooo yoooooo", "I want to make a game.",
                 "An adventure game with quests, enemies and a story.",
                 "The villain should be a dragon.",
                 "Actually, make it a robot instead."):
        engine.handle(turn)
    assert engine.state.slot_value("role:villain") == "robot"
    assert engine.state.villains == [], \
        "single-villain phrasing must not start a cast"
    assert "villain is robot" in engine._confirmed_requirements()


def test_a_single_villain_builds_exactly_one(planner):
    reply = planner.handle(
        "build it", {"confirmed_requirements": ["an adventure game",
                                                "villain is robot"]})
    assert reply.outcome == "verified", reply.text
    page = _probe(planner, [
        ("one", "BOXZ.withRole('villain').length === 1"),
        ("robot", "BOXZ.withRole('villain')[0].kind === 'robot'"),
    ])
    assert page["one"] == "pass"
    assert page["robot"] == "pass"


def test_a_requirement_does_not_follow_to_an_unrelated_project():
    """10. The cast of one project is not the cast of the next."""
    engine = ConversationEngine()
    engine.handle("I want to make an adventure game.")
    engine.handle("Add a robot villain.")
    engine.handle("Add a dragon villain.")
    assert len(engine.state.villains) == 2

    engine.handle("Actually, let's make a platformer with jumping instead.")
    # The villains are still remembered, but they are not this project's cast.
    requirements = engine._confirmed_requirements()
    assert not any("villain" in r for r in requirements), \
        f"the adventure's villains leaked into the platformer: {requirements}"


def test_the_planner_refuses_a_cast_it_cannot_build(planner):
    """A cast naming a capability gap is reported, never silently dropped."""
    reply = planner.handle(
        "build it", {"confirmed_requirements": ["an adventure game"],
                     "villains": TWO_VILLAINS,
                     "negated_requirements": []})
    assert reply.handled
    # Two villains is buildable; adding a 3d requirement to the same turn is not.
    reply = planner.handle(
        "build it", {"confirmed_requirements": ["an adventure game",
                                                "the game should be 3d"],
                     "villains": TWO_VILLAINS})
    assert reply.outcome == "refuse", reply.text
    assert "3d" in reply.text.lower()


# ------------------------------------------------------- the brief's script
def test_the_specified_conversation_produces_two_independent_villains(planner):
    """The exact conversation from the patch brief, end to end."""
    engine = ConversationEngine(planner=planner)
    for turn in ("Make an adventure game.",
                 "Add a robot villain.",
                 "Add a dragon villain.",
                 "Give the robot a laser.",
                 "Give the dragon fire breath.",
                 "Make the dragon the final boss."):
        engine.handle(turn)

    robot = engine.state.villain("villain_robot")
    dragon = engine.state.villain("villain_dragon")
    assert robot is not None and dragon is not None
    assert robot.ability == "laser"
    assert dragon.ability == "fire_breath"
    assert dragon.final_boss and not robot.final_boss

    turn = engine.handle("Let's build it.")
    assert turn.action == "build", turn.text

    page = _probe(planner, [
        ("two", "BOXZ.withRole('villain').length === 2"),
        ("robot_laser", "BOXZ.withRole('villain').filter(function(v){"
                        "return v.kind==='robot'})[0].ability === 'laser'"),
        ("dragon_fire", "BOXZ.withRole('villain').filter(function(v){"
                        "return v.kind==='dragon'})[0].ability === 'fire_breath'"),
        ("dragon_boss", "BOXZ.withRole('villain').filter(function(v){"
                        "return v.kind==='dragon'})[0].finalBoss === true"),
        ("robot_not_boss", "BOXZ.withRole('villain').filter(function(v){"
                           "return v.kind==='robot'})[0].finalBoss !== true"),
    ])
    for key, status in page.items():
        assert status == "pass", f"{key} failed: the two villains were conflated"
