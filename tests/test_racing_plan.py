from dataclasses import replace
from pathlib import Path
import shutil
import subprocess

import pytest
from boxz.plan import racing
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_explicit_route_and_refusal(tmp_path):
    assert racing.matches('Build a basic top-down racing game!')
    assert not racing.matches('build a racing game with multiplayer')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a racing game with multiplayer')
    assert reply.handled and reply.outcome == 'refuse' and reply.run is None


def test_pinned_code_fails_closed():
    registry=TextRegistry.load();order,code=racing.reviewed_code(registry)
    for sid in order: assert registry.get_skill(sid).fields['IMPLEMENTATION'] in code
    skill=registry.skills['apply_drift_physics']
    registry.skills[skill.id]=replace(skill,fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError,match='review required'): racing.reviewed_code(registry)


def test_racing_through_planner_in_node_stub(tmp_path):
    if not shutil.which('node'): pytest.skip('node required')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a racing game')
    assert reply.handled and reply.run and reply.run.ok
    script=Path(__file__).parent/'browser'/'racing_node.cjs'
    result=subprocess.run(['node',str(script),str(reply.run.path/'game.js')],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stdout+result.stderr


def test_performance_source_pin_fails_closed(monkeypatch):
    from boxz.skills.coverage import report
    reg = TextRegistry.load([racing.LIBRARIES_DIR / 'Performance Optimization Skill Library.txt'])
    skill = reg.skills['create_static_cache']
    reg.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        racing.reviewed_new_code(reg)
    def broken(*args):
        raise ValueError('performance skill changed; review required')
    monkeypatch.setattr(racing, 'reviewed_new_code', broken)
    coverage = report()
    assert 'racing' in coverage['unavailable_plans']
    assert all('racing' not in routes for routes in coverage['new_edition_connected'].values())


def test_racing_physics_source_pin_fails_closed():
    registries = {name: TextRegistry.load([racing.LIBRARIES_DIR / name]) for name in racing.NEW_REVIEWED}
    registry = registries['2D Physics and Collision Skill Library.txt']
    skill = registry.skills['apply_friction_stop']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        racing.reviewed_new_code(registries=registries)


@pytest.mark.parametrize('skill_id', ['setup_hidpi_canvas', 'bind_canvas_resize', 'load_image_asset'])
def test_canvas_source_pin_fails_closed(skill_id):
    registries = {name: TextRegistry.load([racing.LIBRARIES_DIR / name]) for name in racing.NEW_REVIEWED}
    registry = registries['HTML and Canvas 2D Skill Library.txt']
    skill = registry.skills[skill_id]
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        racing.reviewed_new_code(registries=registries)
