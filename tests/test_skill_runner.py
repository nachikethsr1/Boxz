from dataclasses import replace
from pathlib import Path

import pytest

from boxz.app.server import inline_project, is_coding_request
from boxz.plan import skill_runner
from boxz.plan.integration import PlannerAdapter
from boxz.skills.coverage import report
from boxz.skills.text_registry import LIBRARIES_DIR, TextRegistry


def test_route_is_specific_and_uses_format_gate(tmp_path):
    assert is_coding_request('Build an endless runner')
    assert skill_runner.matches('Build an endless runner!')
    assert not skill_runner.matches('Build an endless runner with multiplayer')
    planner = PlannerAdapter(workspace=tmp_path)
    refused = planner.handle('Build an endless runner with multiplayer')
    assert refused.handled and refused.outcome == 'refuse' and refused.run is None
    result = planner.handle('Build an endless runner')
    assert result.handled and result.run.ok
    files = {name: (result.run.path/name).read_bytes() for name in ('index.html', 'style.css', 'game.js')}
    single = inline_project(files)
    assert b'<style>' in single and b'function createGameLoop' in single


def test_new_pin_fails_closed_and_not_counted(monkeypatch):
    filename = 'Game Loops and Rendering Skill Library.txt'
    registries = {name: TextRegistry.load([LIBRARIES_DIR / name]) for name in skill_runner.NEW_REVIEWED}
    registry = registries[filename]
    skill = registry.skills['create_fixed_timestep']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        skill_runner.reviewed_code(registries=registries)
    def broken(*args, **kwargs):
        raise ValueError('changed; review required')
    monkeypatch.setattr(skill_runner, 'reviewed_code', broken)
    coverage = report()
    assert 'endless_runner' in coverage['unavailable_plans']
    assert all('endless_runner' not in routes for routes in coverage['new_edition_connected'].values())


def test_css_pin_rejects_changed_source():
    registry = TextRegistry.load([LIBRARIES_DIR / 'CSS Animations and Mobile UI Skill Library.txt'])
    skill = registry.skills['css_keyframe_pop_in']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        skill_runner.reviewed_style_code(registry)


def test_runner_audio_source_pin_fails_closed():
    registries = {name: TextRegistry.load([LIBRARIES_DIR / name]) for name in skill_runner.NEW_REVIEWED}
    registry = registries['Game Feel and Polish Skill Library.txt']
    skill = registry.skills['play_sfx_tone']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        skill_runner.reviewed_code(registries=registries)


def test_fullscreen_style_pin_fails_closed():
    registry = TextRegistry.load([LIBRARIES_DIR / 'CSS Animations and Mobile UI Skill Library.txt'])
    skill = registry.skills['css_mobile_fullscreen_lock']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        skill_runner.reviewed_style_code(registry)


def test_runner_haptic_source_pin_fails_closed():
    registries = {name: TextRegistry.load([LIBRARIES_DIR / name]) for name in skill_runner.NEW_REVIEWED}
    registry = registries['Mobile Controls and Touch Skill Library.txt']
    skill = registry.skills['trigger_haptic_tap']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        skill_runner.reviewed_code(registries=registries)


def test_weighted_picker_source_pin_fails_closed():
    registry = TextRegistry.load()
    skill = registry.skills['create_weighted_picker']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        skill_runner.reviewed_code(registry)
