from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import pytest
from boxz.plan import falling_blocks
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_route_and_refusal(tmp_path):
    assert falling_blocks.matches('Build a simple falling-blocks game!')
    assert falling_blocks.matches('make a Tetris game')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a tetris game with multiplayer')
    assert reply.handled and reply.outcome=='refuse' and reply.run is None


def test_pins_fail_closed():
    registry=TextRegistry.load();order,code=falling_blocks.reviewed_code(registry)
    for sid in order: assert registry.get_skill(sid).fields['IMPLEMENTATION'] in code
    skill=registry.skills['check_piece_fit']
    registry.skills[skill.id]=replace(skill,fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError,match='review required'): falling_blocks.reviewed_code(registry)


def test_falling_blocks_through_planner_in_node_stub(tmp_path):
    if not shutil.which('node'):pytest.skip('node required')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a falling blocks game')
    assert reply.handled and reply.run and reply.run.ok
    script=Path(__file__).parent/'browser'/'falling_blocks_node.cjs'
    result=subprocess.run(['node',str(script),str(reply.run.path/'game.js')],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stdout+result.stderr


@pytest.mark.parametrize('skill_id', ['clamp_max_entities', 'budget_queue_flush'])
def test_particle_cap_source_pin_fails_closed(skill_id):
    registries={name:TextRegistry.load([falling_blocks.LIBRARIES_DIR/name]) for name in falling_blocks.NEW_REVIEWED}
    registry=registries['Performance Optimization Skill Library.txt']
    skill=registry.skills[skill_id]
    registry.skills[skill.id]=replace(skill,fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError,match='review required'):
        falling_blocks.reviewed_new_code(registries=registries)


def test_gameover_modal_source_pin_fails_closed():
    registries={name:TextRegistry.load([falling_blocks.LIBRARIES_DIR/name]) for name in falling_blocks.NEW_REVIEWED}
    registry=registries['CSS Animations and Mobile UI Skill Library.txt']
    skill=registry.skills['create_modal_overlay']
    registry.skills[skill.id]=replace(skill,fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError,match='review required'):
        falling_blocks.reviewed_new_code(registries=registries)


def test_line_clear_easing_source_pin_fails_closed():
    registry=TextRegistry.load()
    skill=registry.skills['ease_in_out_cubic']
    registry.skills[skill.id]=replace(skill,fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError,match='review required'):
        falling_blocks.reviewed_code(registry)
