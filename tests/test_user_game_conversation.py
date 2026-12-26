import threading

from boxz.app.server import BoxzApp
from boxz.chat.engine import ChatEngine
from boxz.config import ModelConfig
from boxz.model.transformer import build_model
from boxz.tokenizer.bpe import BPETokenizer


def app(tmp_path, monkeypatch):
    tokenizer = BPETokenizer().train('hello game player enemy tower defense ' * 80, vocab_size=300)
    cfg = ModelConfig(vocab_size=tokenizer.vocab_size, n_layer=1, n_head=2, d_model=16, d_ff=32, context_length=128)
    result = BoxzApp.__new__(BoxzApp)
    result.engine = ChatEngine(build_model(cfg, seed=0), tokenizer, use_conversation=True, max_context_tokens=96)
    monkeypatch.chdir(tmp_path)
    result.lock = threading.Lock(); result.artifacts = {}; result.pending_format = None
    result.output_format = None; result.format_request = ''
    return result


def test_reported_conversation_remembers_enemy_role_without_premature_build(tmp_path, monkeypatch):
    boxz = app(tmp_path, monkeypatch)
    assert boxz.chat({'message': 'Yoo broo'})['text'] != 'Got it.'
    assert 'how are you' in boxz.chat({'message': 'How are you man'})['text'].lower()
    assert 'shooter' not in boxz.chat({'message': 'Hi'})['text'].lower()
    opening = boxz.chat({'message': 'Lets make a game'})
    assert opening['finish_reason'] != 'format_choice'
    assert 'what kind' in opening['text'].lower()
    interruption = boxz.chat({'message': "Wait i didn't even tell you what to make"})
    assert 'tell me' in interruption['text'].lower()
    request = 'I want to build a tower defense game but in that i should be the enemy'
    turn = boxz.chat({'message': request})
    assert turn['finish_reason'] != 'format_choice'
    assert 'enemy' in turn['text'].lower() and 'control' in turn['text'].lower()
    assert "which part of the project" not in turn['text'].lower()
    assert boxz.engine.dialogue.state.design.notes[0]['text'] == request
    assert boxz.pending_format is None and not list(tmp_path.glob('projects/**/*'))
    # Explicit build still gets the choice; unsupported custom ideas cannot fall
    # through to the ordinary tower-defense game.
    prompt = boxz.chat({'message': 'build it'})
    assert prompt['finish_reason'] == 'format_choice'
    answer = boxz.chat({'message': 'Single HTML file', 'file_format': 'single',
                        'choice_id': prompt['format_choice']['id']})
    assert answer['finish_reason'] == 'conversation_unsupported'
    assert 'artifact' not in answer
    assert any(n['text'] == request for n in boxz.engine.dialogue.state.design.notes)


def test_brainstorm_openings_do_not_trigger_format_choice(tmp_path, monkeypatch):
    boxz = app(tmp_path, monkeypatch)
    for text in ("Let's make a game", "let's build a game", 'I want to make a game'):
        answer = boxz.chat({'message': text})
        assert answer['finish_reason'] != 'format_choice', (text, answer)
    assert not list(tmp_path.glob('projects/**/*'))
