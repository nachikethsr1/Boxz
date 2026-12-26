import json
import threading

from boxz.app.server import BoxzApp
from boxz.chat.conversation import ConversationState
from boxz.chat.conversation_engine import ConversationEngine
from boxz.chat.design_notebook import DesignNotebook
from boxz.chat.engine import ChatEngine
from boxz.config import ModelConfig
from boxz.model.transformer import build_model
from boxz.plan.integration import PlannerAdapter
from boxz.tokenizer.bpe import BPETokenizer


def test_notes_revision_and_tentative_statements_are_traceable():
    notebook = DesignNotebook()
    initial = 'I have an idea: blocks fall. Each bullet does one damage.'
    changed = 'Actually, each bullet should do two damage.'
    assert notebook.record(initial, 1)
    assert notebook.record('We can upgrade bullet damage, bullet speed, and reload speed.', 2)
    assert notebook.record(changed, 3)
    assert notebook.record('Maybe each bullet does five damage.', 4)
    assert not notebook.record('What happens when bullets hit blocks?', 5)
    assert notebook.notes[0]['text'] == initial
    assert notebook.notes[-1]['status'] == 'idea'
    assert [(a['value'], a['current']) for a in notebook.attributes] == [(1, False), (2, True)]
    assert notebook.attributes[0]['superseded_by'] == notebook.attributes[1]['revision']
    assert notebook.attributes[1]['source'] == changed
    assert not any(a['value'] == 5 for a in notebook.attributes)
    # An upgrade target must not be confused with starting bullet damage.
    assert notebook.record('Upgrade bullet damage to 9.', 6)
    assert notebook.attributes[-1]['value'] == 2


def test_notebook_roundtrip_does_not_share_mutable_objects():
    state = ConversationState()
    state.design.record('A game where a player collects a star.', 1,
                        {'mentions': [{'candidates': [{'id': 'player'}]}]})
    data = state.to_dict()
    restored = ConversationState.from_dict(json.loads(json.dumps(data)))
    assert restored.to_dict() == data
    data['design']['notes'][0]['definition_candidates'].append('invented')
    assert 'invented' not in state.design.notes[0]['definition_candidates']
    restored.reset()
    assert not restored.design.active
    assert state.design.active


def test_other_game_and_questions_do_not_get_confused():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where a chef cooks meals for customers.')
    engine.handle('Customers get impatient over time.')
    before = len(engine.state.design.notes)
    engine.handle('Could customers fly?')
    assert len(engine.state.design.notes) == before
    assert 'chef' in engine.state.design.notes[0]['text']
    assert 'impatient' in engine.state.design.notes[1]['text']
    turn = engine.handle('build it')
    assert turn.reply.outcome == 'unsupported'
    assert not turn.reply.run and turn.action != 'build'
    assert engine.state.stage == 'specifying'


def test_explicit_new_game_isolates_prior_design_and_villains():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where a player shoots falling blocks.')
    engine.handle('The villain is a dragon.')
    engine.handle('Start a new game')
    assert not engine.state.design.active
    assert not engine.state.villains
    engine.handle('A game where a chef cooks food for customers.')
    notes = ' '.join(n['text'] for n in engine.state.design.notes).lower()
    assert 'chef' in notes and 'blocks' not in notes and 'dragon' not in notes


def test_independent_conversations_and_unrelated_chat():
    one, two = ConversationEngine(), ConversationEngine()
    one.handle('I want a game where a player rides a dragon.')
    two.handle('Hi, how are you?')
    assert one.state.design.active
    assert not two.state.design.active
    before = len(one.state.design.notes)
    one.handle('Thanks!')
    assert len(one.state.design.notes) == before


def test_full_app_discussion_format_gate_and_safe_build(tmp_path, monkeypatch):
    tok = BPETokenizer().train('hello world game player building enemies ' * 80, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=2, d_model=16,
                      d_ff=32, context_length=128)
    app = BoxzApp.__new__(BoxzApp)
    app.engine = ChatEngine(build_model(cfg, seed=0), tok, use_conversation=True, max_context_tokens=96)
    assert app.engine.planner is not None
    monkeypatch.chdir(tmp_path)
    app.lock = threading.Lock()
    app.artifacts = {}
    app.pending_format = None
    app.output_format = None
    app.format_request = ''
    idea = ('I have an idea: a guy stands at the bottom and shoots at numbered blocks falling from the sky. '
            'Each bullet does one damage and a block breaks when its number reaches zero.')
    app.chat({'message': idea})
    app.chat({'message': 'We can upgrade bullet damage, bullet speed, and reload speed.'})
    app.chat({'message': 'Actually, each bullet should do two damage.'})
    answer = app.chat({'message': 'What happens to the blocks when a bullet hits them?'})
    assert 'one damage' in answer['text'] and 'latest stated bullet damage is 2' in answer['text']
    prompt = app.chat({'message': "Let's build it."})
    assert prompt['finish_reason'] == 'format_choice'
    result = app.chat({'message': 'Single file', 'file_format': 'single',
                       'choice_id': prompt['format_choice']['id']})
    assert result['finish_reason'] == 'conversation_unsupported'
    assert result['trace']['tool'] == 'conversation+planner'
    assert result['trace']['handoff_outcome'] == 'unsupported'
    assert 'artifact' not in result
    assert not list(tmp_path.glob('projects/**/*'))
    assert app.engine.dialogue.state.stage == 'specifying'
    assert len(app.engine.dialogue.state.design.notes) == 3
    assert app.engine.dialogue.state.design.attributes[-1]['value'] == 2


def test_questions_requesting_custom_build_are_preserved_and_guarded():
    for text in (
        'Can you make a game where numbered blocks fall and the player shoots them?',
        'Make a game without enemies where a bird collects coins.',
        'Could you make a game where I drive a car?',
    ):
        engine = ConversationEngine(planner=PlannerAdapter())
        turn = engine.handle(text)
        assert engine.state.design.notes[0]['text'] == text
        assert turn.reply is not None and turn.reply.outcome == 'unsupported'
        assert turn.reply.run is None and turn.action != 'build'


def test_tentative_relation_evidence_is_not_an_accepted_requirement():
    notebook = DesignNotebook()
    notebook.record('A game where the player shoots an enemy.', 1,
                    {'mentions': [{'phrase': 'enemy', 'polarity': 'mentioned',
                                   'candidates': [{'id': 'enemy'}, {'id': 'npc'}]}]},
                    language={'actions': [{'subject': 'enemy', 'action': 'attack', 'target': 'player'}]})
    note = notebook.notes[0]
    assert note['mentions'][0]['candidates'] == ['enemy', 'npc']
    assert note['relation_suggestions'][0]['subject'] == 'enemy'
    assert note['suggestions_status'] == 'unverified'
    assert note['text'] == 'A game where the player shoots an enemy.'


def test_contradictory_and_conditional_damage_does_not_overwrite():
    notebook = DesignNotebook()
    notebook.record('I have an idea: each bullet does one damage.', 1)
    notebook.record('Each bullet does not do two damage.', 2)
    notebook.record('If each bullet does five damage, that could be too easy.', 3)
    notebook.record('Upgrade bullet damage to 9.', 4)
    assert len(notebook.attributes) == 1
    assert notebook.attributes[0]['value'] == 1
    assert len(notebook.notes) == 4


def test_simple_reviewed_game_still_builds_via_app(tmp_path, monkeypatch):
    tok = BPETokenizer().train('hello world game tower defense ' * 80, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=2, d_model=16,
                      d_ff=32, context_length=128)
    app = BoxzApp.__new__(BoxzApp)
    app.engine = ChatEngine(build_model(cfg, seed=0), tok, use_conversation=True, max_context_tokens=96)
    assert app.engine.planner is not None
    monkeypatch.chdir(tmp_path)
    app.lock = threading.Lock()
    app.artifacts = {}
    app.pending_format = None
    app.output_format = None
    app.format_request = ''
    prompt = app.chat({'message': 'Build a tower defense game'})
    assert prompt['finish_reason'] == 'format_choice'
    result = app.chat({'message': 'Split files', 'file_format': 'split',
                       'choice_id': prompt['format_choice']['id']})
    assert result['finish_reason'] == 'conversation_build'
    assert result.get('artifact')
    assert not app.engine.dialogue.state.design.active
