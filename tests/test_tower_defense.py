from dataclasses import replace
from pathlib import Path
import shutil
import subprocess

import pytest
from boxz.plan import tower_defense
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_routing_is_explicit_and_features_not_silently_dropped(tmp_path):
    assert tower_defense.matches('Build a simple tower defense game!')
    assert tower_defense.matches('make a tower-defence game build it')
    assert not tower_defense.matches('build tower defense with multiplayer')
    reply = PlannerAdapter(workspace=tmp_path).handle('Build a tower defense game with multiplayer')
    assert reply.handled and reply.outcome == 'refuse' and reply.run is None


def test_pinned_code_and_dependency_changes_fail_closed():
    registry = TextRegistry.load()
    order, code = tower_defense.reviewed_code(registry)
    assert order == list(tower_defense.REVIEWED)
    for sid in order:
        assert registry.get_skill(sid).fields['IMPLEMENTATION'] in code
    skill = registry.skills['follow_lane_waypoints']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError, match='review required'):
        tower_defense.reviewed_code(registry)


def test_tower_defense_through_planner_in_node_stub(tmp_path):
    if not shutil.which('node'):
        pytest.skip('node required')
    reply = PlannerAdapter(workspace=tmp_path).handle('build a tower defense game')
    assert reply.handled and reply.run and reply.run.ok
    assert reply.run.project.order == list(tower_defense.REVIEWED)
    script = Path(__file__).parent / 'browser' / 'tower_defense_node.cjs'
    result = subprocess.run(['node', str(script), str(reply.run.path / 'game.js')],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
