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


def test_new_edition_pins_fail_closed():
    registries = {name: TextRegistry.load([brick_breaker.LIBRARIES_DIR / name]) for name in brick_breaker.NEW_REVIEWED}
    code = brick_breaker.reviewed_new_code(registries)
    assert 'function createPauseController' in code
    skill = registries['Game Architecture Skill Library.txt'].skills['create_pause_toggle']
    registries['Game Architecture Skill Library.txt'].skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        brick_breaker.reviewed_new_code(registries)


def test_new_edition_coverage_is_source_qualified():
    from boxz.skills.coverage import report
    coverage = report()
    assert coverage['new_edition_total'] == 100
    assert len(coverage['new_edition_connected']) == 100
    assert len(coverage['new_edition_not_connected']) == 0
    assert not coverage['new_edition_issues']
    assert 'Game Architecture Skill Library.txt::create_pause_toggle' in coverage['new_edition_connected']


def test_bad_new_pin_disables_entire_plan_and_coverage(monkeypatch):
    from boxz.skills.coverage import report
    def broken():
        raise ValueError('new edition changed; review required')
    monkeypatch.setattr(brick_breaker, 'reviewed_new_code', broken)
    coverage = report()
    assert 'brick_breaker' in coverage['unavailable_plans']
    assert all('brick_breaker' not in routes for routes in coverage['new_edition_connected'].values())
    assert all('brick_breaker' not in routes for routes in coverage['connected'].values())


def test_button_style_is_pinned_and_embedded(tmp_path):
    registry = TextRegistry.load([brick_breaker.LIBRARIES_DIR / 'CSS Animations and Mobile UI Skill Library.txt'])
    skill = registry.skills['css_button_press_feedback']
    assert skill.fields['IMPLEMENTATION'] == brick_breaker.reviewed_new_style(registry)
    result = brick_breaker.build(tmp_path)
    assert result.ok
    assert skill.fields['IMPLEMENTATION'] in (result.path / 'style.css').read_text()
    assert 'class="game-btn"' in (result.path / 'index.html').read_text()
    registry.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        brick_breaker.reviewed_new_style(registry)


def test_bad_button_style_pin_disables_brick_plan(monkeypatch):
    from boxz.skills.coverage import report
    def broken(*args):
        raise ValueError('style changed; review required')
    monkeypatch.setattr(brick_breaker, 'reviewed_new_style', broken)
    coverage = report()
    assert 'brick_breaker' in coverage['unavailable_plans']
    assert all('brick_breaker' not in routes for routes in coverage['new_edition_connected'].values())
