from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import pytest
from boxz.plan import brick_breaker
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_routing_and_explicit_refusal(tmp_path):
    assert brick_breaker.matches('Build a simple brick-breaker game!')
    assert brick_breaker.matches('make a breakout game')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a breakout game with multiplayer')
    assert reply.handled and reply.outcome=='refuse' and reply.run is None


def test_pinned_skills_fail_closed():
    reg=TextRegistry.load();order,code=brick_breaker.reviewed_code(reg)
    for sid in order: assert reg.get_skill(sid).fields['IMPLEMENTATION'] in code
    skill=reg.skills['raycast_aabb']
    reg.skills[skill.id]=replace(skill,fields={**skill.fields,'IMPLEMENTATION':'changed'})
    with pytest.raises(ValueError,match='review required'):brick_breaker.reviewed_code(reg)


def test_generated_game_in_node_stub(tmp_path):
    if not shutil.which('node'):pytest.skip('node required')
    reply=PlannerAdapter(workspace=tmp_path).handle('build a brick breaker game')
    assert reply.handled and reply.run and reply.run.ok
    script=Path(__file__).parent/'browser'/'brick_breaker_node.cjs'
    result=subprocess.run(['node',str(script),str(reply.run.path/'game.js')],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stdout+result.stderr
