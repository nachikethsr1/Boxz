import threading

import pytest

from boxz.app.server import BoxzApp
from boxz.chat.engine import ChatEngine
from boxz.config import ModelConfig
from boxz.model.transformer import build_model
from boxz.nlp.definitions import candidates, interpret_building_defense, load_definitions
from boxz.tokenizer.bpe import BPETokenizer


def test_definitions_are_loaded_from_all_three_files():
    entries = load_definitions()
    assert len(entries) == 398
    assert {item.source for item in entries} == {'Basic Definition.txt', 'Medium Definition.txt', 'Advanced Definition.txt'}
    assert next(d for d in entries if d.id == 'building_structure').meaning


def test_candidates_preserve_ambiguity_and_span():
    match = next(m for m in candidates('ride a bike') if m['phrase'] == 'bike')
    assert set(match['candidates']) == {'bicycle', 'motorbike'}
    assert not candidates('biker')  # no substring match


@pytest.mark.parametrize('text', [
    'Make me a game where I need to secure my building from opponents men.',
    'Make a game to protect my house against enemies.',
    "Create a game to defend a fort from the opponent's men.",
    'Build a game protecting the base from enemy units.',
])
def test_defense_interpretation(text):
    result = interpret_building_defense(text)
    assert result and result['goal'] == 'defend'
    assert 'building_structure' in result['evidence'][1]['candidates']
    assert 'enemy' in result['evidence'][2]['candidates']
    assert result['original_request'] == text


@pytest.mark.parametrize('text', [
    'Make a game without enemies to protect my building from enemies',
    "Don't protect my building from enemies",
    'Make a game where enemies protect my building',
    'Secure my building against floods',
    'Protect enemies from my building',
])
def test_no_unsupported_inference(text):
    assert interpret_building_defense(text) is None


def test_real_chat_and_format_gate_do_not_substitute_tower_game(tmp_path, monkeypatch):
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
    request = 'Make me a game where I need to secure my building from opponents men.'
    prompt = app.chat({'message': request})
    assert prompt['finish_reason'] == 'format_choice'
    result = app.chat({'message': 'Single file', 'file_format': 'single',
                       'choice_id': prompt['format_choice']['id']})
    assert 'protecting a building from enemy units' in result['text']
    assert "can't yet build" in result['text']
    assert 'artifact' not in result
    assert not list(tmp_path.glob('projects/**/*'))


def test_every_definition_is_discoverable_by_its_id_phrase():
    # Tests the whole library rather than sampling just the defense example.
    for definition in load_definitions():
        matches = candidates(definition.id.replace('_', ' '))
        assert any(definition.id in match['candidates'] for match in matches), definition.id


def test_generic_reading_covers_all_levels_and_keeps_evidence():
    from boxz.nlp.definitions import interpret_request
    reading = interpret_request('Make a game with health regeneration, autosave, and a player')
    options = [option for mention in reading['mentions'] for option in mention['candidates']]
    ids = {option['id'] for option in options}
    assert {'player', 'health_regeneration', 'autosave'} <= ids
    assert {option['source'] for option in options} == {'Basic Definition.txt', 'Medium Definition.txt', 'Advanced Definition.txt'}
    assert all(option['meaning'] and option['line'] > 0 for option in options)


def test_ambiguous_context_is_ranked_but_not_silently_resolved():
    from boxz.nlp.definitions import interpret_request
    reading = interpret_request('Make a game with a bike for pedaling')
    mention = next(m for m in reading['mentions'] if m['phrase'] == 'bike')
    assert mention['ambiguous']
    assert {o['id'] for o in mention['candidates']} == {'bicycle', 'motorbike'}
    assert mention['candidates'][0]['id'] == 'bicycle'
    assert 'pedal' in mention['candidates'][0]['context_cues']
    neutral = next(m for m in interpret_request('a bike')['mentions'] if m['phrase'] == 'bike')
    assert neutral['ambiguous'] and not any(o['context_cues'] for o in neutral['candidates'])


def test_negation_is_not_treated_as_a_positive_requirement():
    from boxz.nlp.definitions import interpret_request
    items = {m['phrase']: m for m in interpret_request('game without enemies with coins')['mentions']}
    assert items['enemies']['polarity'] == 'possibly_negated'
    assert items['coins']['polarity'] == 'uncertain'


def test_conversation_passes_reading_to_planner():
    from boxz.chat.conversation_engine import ConversationEngine
    from boxz.plan.integration import PlannerReply
    class CapturePlanner:
        def handle(self, message, context):
            self.context = context
            return PlannerReply(handled=True, outcome='unsupported', text='Not built')
    planner = CapturePlanner()
    turn = ConversationEngine(planner=planner).handle('Make me a game where I need to secure my building from opponents men.')
    assert turn.definition_reading == planner.context['definition_reading']
    assert any(m['phrase'] == 'opponents men' for m in turn.definition_reading['mentions'])
    assert turn.to_dict()['definition_reading']['original_text'].endswith('opponents men.')
    assert turn.action != 'build'


def test_generic_tile_uses_context_to_suggest_specialized_entries():
    from boxz.nlp.definitions import interpret_request
    mention = next(m for m in interpret_request('make a farming game with a tile for crops')['mentions'] if m['phrase'] == 'tile')
    entries = {item['id']: item for item in mention['candidates']}
    assert 'tile_general' in entries
    assert entries['soil_tile']['match_type'] == 'context_candidate'
    assert 'farm' in entries['soil_tile']['context_cues']
    assert mention['ambiguous']
