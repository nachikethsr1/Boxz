from dataclasses import replace
from pathlib import Path
import shutil
import subprocess

import pytest
from boxz.plan import dungeon
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_explicit_route_and_refusal(tmp_path):
    assert dungeon.matches('Build a simple procedural dungeon game!')
    assert not dungeon.matches('build a dungeon game with multiplayer')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a dungeon game with multiplayer')
    assert reply.handled and reply.outcome == 'refuse' and reply.run is None


def test_pinned_code_fails_closed():
    registry=TextRegistry.load();order,code=dungeon.reviewed_code(registry)
    for sid in order: assert registry.get_skill(sid).fields['IMPLEMENTATION'] in code
    skill=registry.skills['bfs_shortest_grid_path']
    registry.skills[skill.id]=replace(skill,fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError,match='review required'): dungeon.reviewed_code(registry)


def test_dungeon_through_planner_in_node_stub(tmp_path):
    if not shutil.which('node'): pytest.skip('node required')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a procedural dungeon game')
    assert reply.handled and reply.run and reply.run.ok
    script=Path(__file__).parent/'browser'/'dungeon_node.cjs'
    result=subprocess.run(['node',str(script),str(reply.run.path/'game.js')],capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stdout+result.stderr


def test_new_guard_ai_pins_fail_closed(monkeypatch):
    from boxz.skills.coverage import report
    reg = TextRegistry.load([dungeon.LIBRARIES_DIR / 'AI and Game Logic Skill Library.txt'])
    skill = reg.skills['create_grid_neighbors']
    reg.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        dungeon.reviewed_new_code(reg)
    def broken(*args):
        raise ValueError('new guard code changed; review required')
    monkeypatch.setattr(dungeon, 'reviewed_new_code', broken)
    coverage = report()
    assert 'dungeon' in coverage['unavailable_plans']
    assert all('dungeon' not in routes for routes in coverage['new_edition_connected'].values())


def test_minimap_renderer_pin_fails_closed():
    registries = {name: TextRegistry.load([dungeon.LIBRARIES_DIR / name]) for name in dungeon.NEW_REVIEWED}
    registry = registries['Game Loops and Rendering Skill Library.txt']
    skill = registry.skills['draw_tilemap_culled']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        dungeon.reviewed_new_code(registries=registries)


def test_dpad_source_pin_fails_closed():
    registries = {name: TextRegistry.load([dungeon.LIBRARIES_DIR / name]) for name in dungeon.NEW_REVIEWED}
    registry = registries['Mobile Controls and Touch Skill Library.txt']
    skill = registry.skills['create_dpad_controls']
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        dungeon.reviewed_new_code(registries=registries)
