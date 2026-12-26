import subprocess

from boxz.chat.conversation_engine import ConversationEngine
from boxz.plan.contract_review import inspect_contracts, parse_contract_command
from boxz.plan.integration import PlannerAdapter
from boxz.skills.registry import SkillRegistry


def registry():
    return SkillRegistry.from_directory()


def test_valid_manifest_composition_is_only_a_static_check(monkeypatch):
    # A static check must never run Node or any other subprocess.
    def forbidden(*args, **kwargs):
        raise AssertionError('subprocess execution is forbidden in contract review')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    result = inspect_contracts(registry(), ['create_player', 'keyboard_controls', 'simple_movement'])
    assert result['status'] == 'static_check_passed'
    assert result['execution'] == 'not_run'
    assert not result['game_requirements_verified']
    assert result['provided_slots']['object:player'] == ['create_player']
    assert result['provided_slots']['system:controls'] == ['keyboard_controls']
    assert not result['missing_slots']
    assert 'browser' in result['warning']


def test_missing_slot_and_registered_provider_are_reported_without_auto_selection():
    result = inspect_contracts(registry(), ['enemy_patrol'])
    assert result['status'] == 'invalid'
    assert result['selected'] == ['enemy_patrol']
    missing = next(m for m in result['missing_slots'] if m['slot'] == 'system:movement')
    assert missing['registered_providers'] == ['simple_movement']
    assert result['execution'] == 'not_run'


def test_conflicts_unknowns_and_duplicate_choices_are_not_silently_fixed():
    conflict = inspect_contracts(registry(), ['ui_overlay', 'style_candy', 'style_dark_arcade'])
    assert conflict['status'] == 'invalid'
    assert any('exclusive' in x or 'incompatible' in x for x in conflict['errors'])
    assert inspect_contracts(registry(), ['create_player', 'create_player'])['status'] == 'invalid'
    assert inspect_contracts(registry(), ['invented_skill'])['status'] == 'invalid'
    assert inspect_contracts(registry(), ['_runtime'])['status'] == 'invalid'
    assert inspect_contracts(registry(), ['create_player;rm'])['status'] == 'invalid'


def test_contract_command_is_explicit_and_narrow():
    assert parse_contract_command('check skill contracts create_player, keyboard_controls') == ['create_player', 'keyboard_controls']
    assert parse_contract_command('Check contracts for enemy_patrol?') == ['enemy_patrol']
    assert parse_contract_command('check contracts') == []
    assert parse_contract_command('build a game with keyboard controls') is None


def test_conversation_contract_check_preserves_unverified_design_and_never_builds(tmp_path):
    engine = ConversationEngine(planner=PlannerAdapter(workspace=tmp_path))
    engine.handle('A game where a chef cooks meals for customers.')
    count = len(engine.state.design.notes)
    turn = engine.handle('check skill contracts create_player keyboard_controls simple_movement')
    assert turn.contract_report['status'] == 'static_check_passed'
    assert turn.to_dict()['contract_report']['execution'] == 'not_run'
    assert len(engine.state.design.notes) == count
    assert turn.action != 'build' and not list(tmp_path.iterdir())
    reply = engine.handle('build it')
    assert reply.reply.outcome == 'unsupported' and reply.reply.run is None
    assert reply.game_specification['ready_to_build'] is False


def test_dependency_suggestion_never_chooses_ambiguous_or_absent_provider():
    from boxz.plan.contract_review import suggest_dependencies
    from boxz.skills.schema import Skill
    custom = SkillRegistry([
        Skill('_runtime', 'Runtime', 'core', provides=['runtime:loop']),
        Skill('customer', 'Customer', 'rules', requires=['state:needed', 'state:missing'], provides=['state:done']),
        Skill('first', 'First', 'core', provides=['state:needed']),
        Skill('second', 'Second', 'core', provides=['state:needed']),
    ])
    result = suggest_dependencies(custom, ['customer'])
    assert result['suggested'] == []
    missing = {item['slot']: item['registered_providers'] for item in result['unresolved']}
    assert missing['state:needed'] == ['first', 'second']
    assert missing['state:missing'] == []


def test_unique_provider_is_only_a_suggestion():
    result = inspect_contracts(registry(), ['enemy_patrol'])
    assert result['dependency_suggestions']['suggested'] == [
        {'id': 'simple_movement', 'provides': 'system:movement', 'needed_by': 'enemy_patrol'}]
    assert result['status'] == 'invalid'
    assert result['selected'] == ['enemy_patrol']
    assert result['execution'] == 'not_run'


def test_manifest_scope_does_not_invent_text_skill_contract():
    result = inspect_contracts(registry(), ['spawn_spread_bullets'])
    assert result['status'] == 'invalid'
    assert any('Unknown manifest' in error for error in result['errors'])
