from dataclasses import replace
from pathlib import Path
import shutil
import subprocess

import pytest
from boxz.plan.gta_city import build, matches, reviewed_code, unsupported
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_city_route_and_unsupported_requirements():
    assert matches('Build a GTA-style game')
    assert matches('Create a 2D city game with a car to drive')
    assert not matches('Build a platformer game')
    assert 'police' in unsupported('GTA with police')
    assert 'shooting and weapons' in unsupported('GTA with shooting')


def test_unmodified_reviewed_skills_and_dependency_order():
    registry = TextRegistry.load()
    order, code = reviewed_code(registry)
    assert order.index('create_city_tile') < order.index('generate_city_grid')
    assert order.index('calculate_distance') < order.index('enter_nearby_vehicle')
    for skill_id in order:
        skill = registry.get_skill(skill_id)
        source = skill.fields.get('IMPLEMENTATION') or skill.fields.get('CODE')
        assert '// Original text skill: ' + skill_id + '\n' + source in code


def test_changed_skill_fails_closed():
    registry = TextRegistry.load()
    original = registry.skills['create_city_tile']
    registry.skills['create_city_tile'] = replace(original, fields={**original.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='changed; review'):
        reviewed_code(registry)


def test_full_prototype_in_node_stub(tmp_path):
    if not shutil.which('node'):
        pytest.skip('node is required')
    result = build(tmp_path)
    assert result.ok, result.message
    assert result.stage == 'assembled'
    assert 'not behaviour-tested' in result.message
    script = Path(__file__).parent / 'browser' / 'gta_city_node.cjs'
    check = subprocess.run(['node', str(script), str(result.path / 'game.js')],
                           capture_output=True, text=True, timeout=15)
    assert check.returncode == 0, check.stdout + check.stderr


def test_planner_city_route_and_refusal(tmp_path):
    planner = PlannerAdapter(workspace=tmp_path)
    reply = planner.handle('Build a small GTA-style city game')
    assert reply.handled and reply.run and reply.run.ok
    assert 'gta_text_skills_adapter' in reply.run.trace
    assert 'create_vehicle_entity' in reply.run.project.order
    refusal = planner.handle('Build GTA with shooting and police')
    assert refusal.outcome == 'refuse'
    assert refusal.run is None
    assert 'police' in refusal.text and 'shooting' in refusal.text


def test_newly_connected_input_and_collision_are_pinned():
    registry = TextRegistry.load()
    order, _ = reviewed_code(registry)
    assert {'create_input_mapper', 'aabb_overlap', 'vec2_normalize'} <= set(order)
    original = registry.skills['aabb_overlap']
    registry.skills['aabb_overlap'] = replace(original, fields={**original.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='changed; review'):
        reviewed_code(registry)
