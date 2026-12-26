import json
import threading

from boxz.app.server import BoxzApp
from boxz.chat.conversation import ConversationState
from boxz.chat.conversation_engine import ConversationEngine
from boxz.chat.design_notebook import DesignNotebook
from boxz.chat.engine import ChatEngine
from boxz.config import ModelConfig
from boxz.model.transformer import build_model
from boxz.plan.game_specification import make_specification, assess_skills, review_command
from boxz.plan.integration import PlannerAdapter
from boxz.skills.registry import SkillRegistry
from boxz.tokenizer.bpe import BPETokenizer


def setup_engine():
    return ConversationEngine(planner=PlannerAdapter())


def test_review_confirm_revision_and_safe_build():
    engine = setup_engine()
    initial = 'A game where a player shoots falling blocks. Each bullet does one damage.'
    engine.handle(initial)
    engine.handle('We can upgrade bullet damage, bullet speed, and reload speed.')
    premature = engine.handle('confirm game specification')
    assert 'review' in premature.text.lower()
    assert engine.state.design.confirmed_revision is None
    shown = engine.handle('show game specification')
    assert initial in shown.text
    assert shown.game_specification['revision'] == 2
    assert not shown.game_specification['interpretation_verified']
    assert not shown.game_specification['ready_to_build']
    assert len(engine.state.design.notes) == 2
    confirmed = engine.handle('confirm game specification')
    assert confirmed.game_specification['notes_confirmed']
    assert not confirmed.game_specification['ready_to_build']
    # Confirmation does not grant permission to build an unsupported design.
    blocked = engine.handle('build it')
    assert blocked.reply.outcome == 'unsupported'
    assert blocked.reply.run is None and blocked.action != 'build'
    assert blocked.game_specification['notes_confirmed']
    assert blocked.skill_assessment['complete_plan_verified'] is False
    # Revisions invalidate review and confirmation and retain earlier source.
    engine.handle('Actually, each bullet should do two damage.')
    assert engine.state.design.confirmed_revision is None
    assert engine.state.design.presented_revision is None
    assert 'review' in engine.handle('confirm game specification').text.lower()
    again = engine.handle('show game specification')
    assert 'bullet damage: 2' in again.text
    assert initial in again.text
    assert again.game_specification['current_attributes'][0]['value'] == 2
    assert again.game_specification['history'][0]['value'] == 1


def test_idea_and_negation_preserved_without_assuming_requirements():
    engine = setup_engine()
    engine.handle('A game without enemies where a chef cooks meals.')
    engine.handle('Maybe customers could fly.')
    spec = engine.handle('show game specification').game_specification
    assert 'without enemies' in spec['requirements'][0]['text']
    assert spec['requirements'][1]['status'] == 'idea'
    engine.handle('confirm game specification')
    spec = make_specification(engine.state.design.to_dict())
    assert spec['notes_confirmed']
    assert spec['requirements'][1]['status'] == 'idea'
    assert not spec['ready_to_build']


def test_relationship_suggestions_have_source_and_are_not_confirmed():
    notebook = DesignNotebook()
    notebook.record('A game where the player jumps over enemies.', 1,
                    language={'actions': [{'subject_surface': 'player',
                    'target_surface': 'enemies', 'action': 'jump',
                    'relationship': 'jump_over', 'negated': False},
                    {'subject_surface': 'wizard', 'target_surface': 'enemies',
                    'action': 'attack'}]})
    spec = make_specification(notebook.to_dict())
    rel = spec['suggested_relationships']
    assert len(rel) == 1
    assert (rel[0]['subject'], rel[0]['target'], rel[0]['status']) == ('player', 'enemies', 'unverified')
    assert rel[0]['source_text'].endswith('player jumps over enemies.')
    assert not spec['interpretation_verified']


def test_all_skill_candidates_have_real_source_and_no_false_coverage():
    notebook = DesignNotebook()
    notebook.record('A game where bullets deal damage to falling blocks.', 1)
    spec = make_specification(notebook.to_dict())
    report = assess_skills(spec, SkillRegistry.from_directory())
    assert not report['catalog_errors']
    assert report['complete_plan_verified'] is False
    entry = report['requirements'][0]
    assert entry['status'] == 'unverified'
    assert entry['candidates']
    assert all(len(candidate['matched_words']) >= 2 for candidate in entry['candidates'])
    for candidate in entry['candidates']:
        if candidate['source'] != 'manifest':
            assert candidate['line'] > 0
        if candidate['classification'] == 'fixed_plan_pin':
            assert candidate['plans']
    # An obscure request yielding no lexical hits is unknown, not "missing".
    notebook.record('Xylophone nebula vermicelli pumpernickel.', 2)
    obscure = assess_skills(make_specification(notebook.to_dict()), SkillRegistry.from_directory())['requirements'][-1]
    assert obscure['status'] == 'unverified' and not obscure['candidates']


def test_missing_catalog_is_reported_not_fabricated(tmp_path, monkeypatch):
    import boxz.plan.game_specification as module
    monkeypatch.setattr(module, 'LIBRARIES_DIR', tmp_path)
    spec = make_specification({'revision': 1, 'notes': [{'revision': 1, 'text': 'bullets deal damage'}]})
    result = assess_skills(spec, SkillRegistry([]))
    assert result['catalog_errors']
    assert not result['requirements'][0]['candidates']
    assert result['complete_plan_verified'] is False


def test_empty_notebook_and_confirmation_state_serialization():
    engine = setup_engine()
    assert 'no game-design notes' in engine.handle('check skills').text
    engine.handle('A game where a bird collects stars.')
    engine.handle('show game specification')
    engine.handle('confirm game specification')
    saved = json.loads(json.dumps(engine.state.to_dict()))
    state = ConversationState.from_dict(saved)
    assert state.design.confirmed_revision == state.design.revision
    state.reset()
    assert state.design.confirmed_revision is None


def test_command_recognition_is_narrow():
    assert review_command('Please show the game specification!') == 'show'
    assert review_command('check skills') == 'skills'
    assert review_command('confirm game specification') == 'confirm'
    assert not review_command('build a game with skills')
    assert not review_command('what skills would a dragon have?')


def test_real_app_review_and_build_after_format_choice(tmp_path, monkeypatch):
    tok = BPETokenizer().train('hello world game blocks bullet damage ' * 80, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=2, d_model=16, d_ff=32, context_length=128)
    app = BoxzApp.__new__(BoxzApp)
    app.engine = ChatEngine(build_model(cfg, seed=0), tok, use_conversation=True, max_context_tokens=96)
    assert app.engine.planner is not None
    monkeypatch.chdir(tmp_path)
    app.lock = threading.Lock()
    app.artifacts = {}
    app.pending_format = None
    app.output_format = None
    app.format_request = ''
    app.chat({'message': 'I have an idea: bullets hit falling blocks and deal damage.'})
    view = app.chat({'message': 'show game specification'})
    assert view['tools']['conversation']['game_specification']['requirements']
    check = app.chat({'message': 'check skills'})
    assert not check['tools']['conversation']['skill_assessment']['complete_plan_verified']
    app.chat({'message': 'confirm game specification'})
    gate = app.chat({'message': 'build it'})
    assert gate['finish_reason'] == 'format_choice'
    reply = app.chat({'message': 'Split files', 'file_format': 'split', 'choice_id': gate['format_choice']['id']})
    assert reply['finish_reason'] == 'conversation_unsupported'
    assert 'artifact' not in reply
    review = reply['tools']['conversation']['reply']['game_review']
    assert review['specification']['notes_confirmed']
    assert not review['skill_assessment']['complete_plan_verified']


def test_other_game_and_negated_relationship_never_become_supported():
    notebook = DesignNotebook()
    notebook.record('A game where a spaceship collects fuel. It must not hit asteroids.', 1,
                    language={'actions': [{'subject_surface': 'spaceship',
                    'target_surface': 'asteroids', 'action': 'attack',
                    'relationship': 'attack', 'negated': True}]})
    spec = make_specification(notebook.to_dict())
    assert len(spec['requirements']) == 2
    assert spec['requirements'][1]['text'] == 'It must not hit asteroids.'
    assert spec['suggested_relationships'][0]['negated']
    assert spec['suggested_relationships'][0]['status'] == 'unverified'
    assert spec['requirements'][0]['source_text'].endswith('must not hit asteroids.')
    assessment = assess_skills(spec, SkillRegistry.from_directory())
    assert all(r['status'] == 'unverified' for r in assessment['requirements'])
    assert not assessment['complete_plan_verified']


def test_failed_pin_checks_are_exposed(monkeypatch):
    from boxz.skills import coverage
    monkeypatch.setattr(coverage, 'report', lambda: {'unavailable_plans': {'shooter': 'pin mismatch'},
                                                      'new_edition_issues': [], 'connected': {},
                                                      'new_edition_connected': {}})
    spec = make_specification({'revision': 1, 'notes': [{'revision': 1, 'text': 'bullet damage'}]})
    assessment = assess_skills(spec, SkillRegistry.from_directory())
    assert any('failed verification' in err for err in assessment['catalog_errors'])
    assert not any(candidate['classification'] == 'fixed_plan_pin'
                   for candidate in assessment['requirements'][0]['candidates'])
