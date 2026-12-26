from dataclasses import replace
from pathlib import Path
import shutil
import subprocess

import pytest
from boxz.plan import arcade_shooter
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_explicit_route_and_refusal(tmp_path):
    assert arcade_shooter.matches('Build a basic arcade shooter game!')
    assert arcade_shooter.matches('make an arena shooter')
    reply = PlannerAdapter(workspace=tmp_path).handle('build an arena shooter with multiplayer')
    assert reply.handled and reply.outcome == 'refuse' and reply.run is None


def test_pinned_code_fails_closed():
    registry = TextRegistry.load()
    order, code = arcade_shooter.reviewed_code(registry)
    for sid in order:
        assert registry.get_skill(sid).fields['IMPLEMENTATION'] in code
    skill = registry.skills['spawn_radial_burst']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_code(registry)


def test_planner_shooter_game_in_node_stub(tmp_path):
    if not shutil.which('node'):
        pytest.skip('node required')
    reply = PlannerAdapter(workspace=tmp_path).handle('build a basic arena shooter game')
    assert reply.handled and reply.run and reply.run.ok
    script = Path(__file__).parent / 'browser' / 'arcade_shooter_node.cjs'
    result = subprocess.run(['node', str(script), str(reply.run.path / 'game.js')],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr


def test_joystick_source_pin_fails_closed(monkeypatch):
    from boxz.skills.coverage import report
    registries = {name: TextRegistry.load([arcade_shooter.LIBRARIES_DIR / name]) for name in arcade_shooter.NEW_REVIEWED}
    registry = registries['Mobile Controls and Touch Skill Library.txt']
    skill = registry.skills['create_virtual_joystick']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_new_code(registries)
    def broken(*args):
        raise ValueError('joystick changed; review required')
    monkeypatch.setattr(arcade_shooter, 'reviewed_new_code', broken)
    coverage = report()
    assert 'arcade_shooter' in coverage['unavailable_plans']
    assert all('arcade_shooter' not in routes for routes in coverage['new_edition_connected'].values())


def test_compaction_pin_fails_closed():
    registries = {name: TextRegistry.load([arcade_shooter.LIBRARIES_DIR / name]) for name in arcade_shooter.NEW_REVIEWED}
    reg = registries['Performance Optimization Skill Library.txt']
    skill = reg.skills['compact_dead_items']
    reg.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_new_code(registries)


def test_shooter_physics_pin_fails_closed():
    registries = {name: TextRegistry.load([arcade_shooter.LIBRARIES_DIR / name]) for name in arcade_shooter.NEW_REVIEWED}
    registry = registries['2D Physics and Collision Skill Library.txt']
    skill = registry.skills['substep_movement']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_new_code(registries)


def test_shooter_style_pin_fails_closed(monkeypatch):
    from boxz.skills.coverage import report
    filename = 'CSS Animations and Mobile UI Skill Library.txt'
    registry = TextRegistry.load([arcade_shooter.LIBRARIES_DIR / filename])
    skill = registry.skills['css_progress_bar_smooth']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_new_style(registry)
    def broken(*args):
        raise ValueError('style changed; review required')
    monkeypatch.setattr(arcade_shooter, 'reviewed_new_style', broken)
    coverage = report()
    assert 'arcade_shooter' in coverage['unavailable_plans']
    assert all('arcade_shooter' not in routes for routes in coverage['new_edition_connected'].values())


def test_shooter_diagnostics_pin_fails_closed():
    registry = TextRegistry.load()
    skill = registry.skills['create_fps_monitor']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_code(registry)


def test_target_registry_pin_fails_closed():
    registry = TextRegistry.load()
    skill = registry.skills['create_object_id_map']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_code(registry)


def test_kit_registry_pin_fails_closed():
    registry = TextRegistry.load()
    skill = registry.skills['create_ecs_registry']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_code(registry)


def test_encounter_director_pin_fails_closed():
    registry = TextRegistry.load()
    skill = registry.skills['create_encounter_director']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_code(registry)


@pytest.mark.parametrize('skill_id', ['draw_ui_button', 'hit_test_button_rect', 'load_image_async', 'run_test_suite'])
def test_canvas_pause_controls_are_source_pinned(skill_id):
    registry = TextRegistry.load()
    skill = registry.skills[skill_id]
    registry.skills[skill_id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        arcade_shooter.reviewed_code(registry)
