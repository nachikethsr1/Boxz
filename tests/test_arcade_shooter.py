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
