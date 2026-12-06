"""The composer: slots, ordering, conflicts, and the one-loop guarantee."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from boxz.skills import Composer, ComposeError, SkillRegistry

SKILLS = Path("data/skills")


@pytest.fixture(scope="module")
def reg():
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def composer(reg):
    return Composer(reg)


def _orders(js: str) -> dict:
    """Every B.system(id, order, ...) registration, as ints."""
    return {m.group(1): int(m.group(2))
            for m in re.finditer(r'B\.system\("([a-z_]+)", (\d+)', js)}


def test_composes_a_minimal_project(composer):
    p = composer.compose([("create_player", {}), ("keyboard_controls", {}),
                          ("simple_movement", {})])
    assert set(p.files) == {"game.js", "style.css", "index.html"}
    assert "BOXZ" in p.javascript()
    assert "<canvas" in p.html()


def test_runtime_is_injected_exactly_once(composer):
    p = composer.compose([("create_player", {}), ("simple_movement", {})])
    assert p.javascript().count("Boxz project runtime") == 1


def test_only_one_animation_loop_can_exist(composer):
    """The promise of the runtime architecture, asserted directly."""
    p = composer.compose([("create_player", {}), ("simple_movement", {}),
                          ("enemy_patrol", {}), ("ui_overlay", {}),
                          ("hud_score", {}), ("animation", {}),
                          ("background_design", {})])
    js = p.javascript()
    # Every mention must live inside the runtime block: the feature check, the
    # two scheduling calls, and no skill is allowed one of its own.
    for skill_source in js.split("/* --- skill: ")[1:]:
        name = skill_source.split(" ")[0]
        if name in ("_runtime", "boot"):
            continue
        assert "requestAnimationFrame" not in skill_source, (
            f"{name} started its own animation loop")


def test_unknown_skill_is_refused_by_name(composer):
    with pytest.raises(ComposeError) as exc:
        composer.compose([("make_a_mario", {})])
    assert "unknown skill" in str(exc.value)


def test_unmet_requirement_is_refused(composer):
    """gravity_jump needs system:movement; without it the plan cannot run."""
    with pytest.raises(ComposeError) as exc:
        composer.compose([("create_player", {}), ("gravity_jump", {})])
    assert "requires" in str(exc.value)


def test_exclusive_slot_collision_is_refused(composer):
    """Two skills may not both own one exclusive slot.

    keyboard_controls and touch_controls used to collide here, which is how the
    slot design was found to be wrong: they are complements (the pad writes the
    input map, the direction skill reads it), not rivals.  The two themes are
    genuine rivals for style:theme.
    """
    with pytest.raises(ComposeError) as exc:
        composer.compose([("ui_overlay", {}), ("style_candy", {}),
                          ("style_dark_arcade", {})])
    msg = str(exc.value)
    assert "exclusive" in msg or "incompatible" in msg


def test_two_themes_cannot_both_own_the_style(composer):
    with pytest.raises(ComposeError) as exc:
        composer.compose([("create_player", {}), ("ui_overlay", {}),
                          ("style_dark_arcade", {}), ("style_candy", {})])
    assert "style:theme" in str(exc.value)


def test_duplicate_selection_is_refused(composer):
    with pytest.raises(ComposeError) as exc:
        composer.compose([("create_player", {}), ("create_player", {})])
    assert "twice" in str(exc.value)


def test_parameter_validation_happens_before_rendering(composer):
    with pytest.raises(ComposeError) as exc:
        composer.compose([("create_player", {"color": "blue"})])
    assert "colour" in str(exc.value) or "color" in str(exc.value)


def test_order_follows_phase_not_plan_order(composer):
    """A backdrop must paint before entities however the planner listed them."""
    p = composer.compose([
        ("create_player", {}),
        ("ui_overlay", {}),
        ("background_design", {}),
        ("sprite_render", {}),
        ("simple_movement", {}),
    ])
    orders = _orders(p.javascript())
    assert orders["background_design"] < orders["sprite_render"]
    assert orders["simple_movement"] > 0


def test_runtime_order_is_monotone(composer):
    """Two skills must never swap at runtime because of registration order."""
    p = composer.compose([("create_player", {}), ("simple_movement", {}),
                          ("keyboard_controls", {}), ("ui_overlay", {}),
                          ("hud_score", {})])
    orders = _orders(p.javascript())
    in_file = [m.group(1) for m in re.finditer(r'B\.system\("([a-z_]+)"',
                                               p.javascript())]
    assert [orders[n] for n in in_file] == sorted(orders[n] for n in in_file)


def test_motion_runs_before_collision_resolution(composer):
    p = composer.compose([
        ("create_player", {}), ("simple_movement", {}),
        ("keyboard_controls", {}), ("gravity_jump", {}),
        ("platform_collide", {}),
    ])
    orders = _orders(p.javascript())
    # gravity_jump feeds simple_movement, which feeds platform_collide
    assert orders["gravity_jump"] < orders["simple_movement"]
    assert orders["simple_movement"] < orders["platform_collide"]

    css_pos = p.javascript().index("BOXZ.configure")
    for skill in ("gravity_jump", "simple_movement", "platform_collide"):
        assert css_pos < p.javascript().index(f'B.system("{skill}"')


def test_configuration_runs_before_skills(composer):
    """A skill that reads BOXZ.params at load time must see the real width."""
    p = composer.compose([("create_player", {}), ("simple_movement", {}),
                          ("gravity_jump", {}), ("platform_collide", {})],
                         project_params={"width": 800, "height": 400})
    js = p.javascript()
    assert js.index("BOXZ.configure") < js.index("skill: _runtime")
    assert "width: 800" in js


def test_unreplaced_placeholder_never_ships(composer):
    p = composer.compose([("create_player", {}), ("simple_movement", {})])
    assert not re.search(r"__[a-z][a-z0-9_]*__", p.javascript())


def test_string_params_are_quoted_exactly_once(composer):
    p = composer.compose([("create_player", {"color": "#ff0000"})])
    assert '"#ff0000"' in p.javascript()
    assert '""' not in p.javascript()


def test_output_is_deterministic(composer):
    sel = [("create_player", {}), ("simple_movement", {}),
           ("enemy_patrol", {"count": 2})]
    a = composer.compose(sel).javascript()
    b = composer.compose(sel).javascript()
    assert a == b


def test_project_reports_its_own_skills_and_params(composer):
    p = composer.compose([("create_player", {"color": "#00ff00"})])
    art = p.to_artifacts()
    assert art["entry"] == "index.html"
    assert "create_player" in art["skills"]
    assert art["params"]["create_player"]["color"] == "#00ff00"
