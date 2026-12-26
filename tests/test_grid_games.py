from dataclasses import replace
from pathlib import Path
import shutil
import subprocess

import pytest
from boxz.plan.grid_games import PLANS, build, matches, reviewed_code
from boxz.plan.integration import PlannerAdapter
from boxz.skills.text_registry import TextRegistry


def test_exact_routes_and_unsupported_detail():
    assert matches('Build a simple 2048 game!') == '2048'
    assert matches('Build a simple minesweeper game!') == 'minesweeper'
    assert matches('Make a Sokoban puzzle build it') == 'sokoban'
    for message in ('What is 2048?', 'make a 2048 game with multiplayer',
                    'make a 3D sokoban game', 'create a racing game'):
        assert matches(message) is None


@pytest.mark.parametrize('kind', PLANS)
def test_reviewed_grid_skills_are_pinned(kind):
    reg = TextRegistry.load()
    order, code = reviewed_code(kind, reg)
    assert order == list(PLANS[kind])
    for skill_id in order:
        assert reg.get_skill(skill_id).fields['IMPLEMENTATION'] in code
    original = reg.skills[order[0]]
    reg.skills[order[0]] = replace(original, fields={**original.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        reviewed_code(kind, reg)


@pytest.mark.parametrize('kind', PLANS)
def test_planner_builds_playable_grid_game_in_node_stub(tmp_path, kind):
    if not shutil.which('node'):
        pytest.skip('node required')
    reply = PlannerAdapter(workspace=tmp_path).handle(f'build a {kind} game')
    assert reply.handled and reply.run and reply.run.ok
    assert reply.run.project.order == list(PLANS[kind])
    script = Path(__file__).parent / 'browser' / 'grid_games_node.cjs'
    check = subprocess.run(['node', str(script), str(reply.run.path / 'game.js'), kind],
                           capture_output=True, text=True, timeout=15)
    assert check.returncode == 0, check.stdout + check.stderr


def test_build_fails_closed_if_unrecognized(tmp_path):
    result = build('not-a-game', tmp_path)
    assert not result.ok and 'Unknown grid game' in result.message


def test_detailed_grid_request_is_not_silently_replaced(tmp_path):
    reply = PlannerAdapter(workspace=tmp_path).handle('Build a 2048 game with multiplayer')
    assert reply.handled and reply.outcome == 'refuse' and reply.run is None


def test_coverage_reports_connected_routes_and_fail_closed():
    from boxz.skills.coverage import report
    registry = TextRegistry.load()
    coverage = report(registry)
    assert (coverage['new_total'], coverage['connected_count'], coverage['not_connected_count']) == (219, 219, 0)
    assert coverage['connected']['create_command_history'] == ['grid_match3', 'grid_2048', 'grid_minesweeper']
    assert coverage['connected']['create_arch_command_history'] == ['grid_sokoban']
    assert 'find_match3_runs' in coverage['connected']
    skill = registry.skills['find_match3_runs']
    registry.skills['find_match3_runs'] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    changed = report(registry)
    assert 'grid_match3' in changed['unavailable_plans']
    assert 'find_match3_runs' in changed['not_connected']
    assert 'create_command_history' in changed['connected']  # other plans still work


def test_swipe_source_is_pinned_and_all_grid_plans_fail_closed(monkeypatch):
    from boxz.plan import grid_games
    from boxz.skills.coverage import report
    reg = TextRegistry.load([grid_games.LIBRARIES_DIR / 'Mobile Controls and Touch Skill Library.txt'])
    skill = reg.skills['create_swipe_detector']
    reg.skills[skill.id] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(ValueError, match='review required'):
        grid_games.reviewed_new_code('2048', {'Mobile Controls and Touch Skill Library.txt':reg})
    def broken(kind):
        raise ValueError('swipe changed; review required')
    monkeypatch.setattr(grid_games, 'reviewed_new_code', broken)
    coverage = report()
    assert all(f'grid_{kind}' in coverage['unavailable_plans'] for kind in PLANS)
    assert 'Mobile Controls and Touch Skill Library.txt::create_swipe_detector' not in coverage['new_edition_connected']
