import os
from pathlib import Path
import shutil
import subprocess
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

from boxz.plan import numbered_block_shooter as shooter
from boxz.plan.integration import PlannerAdapter
from boxz.chat.conversation_engine import ConversationEngine
from boxz.skills.text_registry import TextRegistry


def test_exact_route_and_no_silent_custom_requirement_substitution(tmp_path):
    assert shooter.matches('Build a numbered block shooter prototype')
    assert not shooter.matches('Build a numbered block shooter prototype with dragons')
    planner = PlannerAdapter(workspace=tmp_path)
    blocked = planner.handle('Build a numbered block shooter prototype with dragons')
    assert blocked.outcome == 'unsupported' and blocked.run is None
    assert not list(tmp_path.iterdir())
    built = planner.handle('Build a numbered block shooter prototype')
    assert built.run.ok and (built.run.path / 'game.js').exists()
    assert 'not browser-tested' in built.text


def test_pinned_skill_change_is_refused(tmp_path):
    registry = TextRegistry.load([])
    with pytest.raises(ValueError, match='unavailable'):
        shooter.reviewed_code(registry)


def test_custom_notebook_remains_blocked(tmp_path):
    engine = ConversationEngine(planner=PlannerAdapter(workspace=tmp_path))
    engine.handle('A game where a player shoots numbered falling blocks and dragons fly.')
    turn = engine.handle('build it')
    assert turn.reply.outcome == 'unsupported' and turn.reply.run is None
    assert not list(tmp_path.iterdir())


def test_real_chromium_gameplay(tmp_path):
    browser, playwright = os.environ.get('BOXZ_CHROMIUM'), os.environ.get('BOXZ_PLAYWRIGHT_CORE')
    if not shutil.which('node') or not browser or not playwright or not Path(browser).is_file() or not Path(playwright).is_file():
        pytest.skip('requires real Chromium and Playwright Core')
    built = shooter.build(tmp_path)
    assert built.ok, built.message
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(built.path)))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        script = Path(__file__).parent / 'browser' / 'numbered_block_shooter.cjs'
        from boxz.app.server import inline_project
        files = {name: (built.path / name).read_bytes() for name in ('index.html', 'style.css', 'game.js')}
        (built.path / 'single.html').write_bytes(inline_project(files))
        for name in ('index.html', 'single.html'):
            result = subprocess.run(['node', str(script), f'http://127.0.0.1:{server.server_port}/{name}'],
                                    capture_output=True, text=True, timeout=30)
            assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown(); thread.join(timeout=5); server.server_close()


def test_app_build_requires_format_choice_and_delivers_prototype(tmp_path, monkeypatch):
    from boxz.app.server import BoxzApp
    from boxz.chat.engine import ChatEngine
    from boxz.config import ModelConfig
    from boxz.model.transformer import build_model
    from boxz.tokenizer.bpe import BPETokenizer

    tok = BPETokenizer().train('hello game player numbered blocks shooter ' * 80, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=2, d_model=16, d_ff=32, context_length=128)
    app = BoxzApp.__new__(BoxzApp)
    app.engine = ChatEngine(build_model(cfg, seed=0), tok, use_conversation=True, max_context_tokens=96)
    monkeypatch.chdir(tmp_path)
    app.lock = threading.Lock(); app.artifacts = {}; app.pending_format = None
    app.output_format = None; app.format_request = ''
    choice = app.chat({'message': 'Build a numbered block shooter prototype'})
    assert choice['finish_reason'] == 'format_choice'
    result = app.chat({'message': 'Single file', 'file_format': 'single', 'choice_id': choice['format_choice']['id']})
    assert result['finish_reason'] == 'conversation_build', result
    assert result.get('artifact') and 'numbered' in result['text'].lower()


def test_coverage_records_pinned_skill_only_for_fixed_prototype():
    from boxz.skills.coverage import report
    coverage = report()
    assert 'numbered_block_shooter' in coverage['connected'][shooter.SKILL]
    assert 'numbered_block_shooter' not in coverage['unavailable_plans']


def test_modified_bullet_skill_hash_is_refused():
    from dataclasses import replace
    registry = TextRegistry.load()
    original = registry.skills[shooter.SKILL]
    registry.skills[shooter.SKILL] = replace(original, fields={**original.fields, 'IMPLEMENTATION': original.fields['IMPLEMENTATION'] + '\n// changed'})
    with pytest.raises(ValueError, match='changed'):
        shooter.reviewed_code(registry)


def test_streaming_ui_build_download_is_shooter_after_prior_platformer(tmp_path, monkeypatch):
    import io
    import zipfile
    from boxz.app.server import BoxzApp
    from boxz.chat.engine import ChatEngine
    from boxz.config import ModelConfig
    from boxz.model.transformer import build_model
    from boxz.tokenizer.bpe import BPETokenizer

    tok = BPETokenizer().train('hello game platformer numbered blocks shooter ' * 80, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=2, d_model=16, d_ff=32, context_length=128)
    (tmp_path / 'data').symlink_to(Path(__file__).resolve().parents[1] / 'data', target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    app = BoxzApp.__new__(BoxzApp)
    app.engine = ChatEngine(build_model(cfg, seed=0), tok, use_conversation=True, max_context_tokens=96)
    app.lock = threading.Lock(); app.artifacts = {}; app.pending_format = None
    app.output_format = None; app.format_request = ''

    def stream(payload):
        return list(app.chat_stream(payload))[-1]['final']

    initial = stream({'message': 'Build a platformer game'})
    assert initial['finish_reason'] == 'format_choice'
    previous = stream({'message': 'Single HTML file', 'file_format': 'single',
                       'choice_id': initial['format_choice']['id']})
    assert previous.get('artifact'), previous
    choice = stream({'message': 'Build a numbered block shooter prototype'})
    assert choice['finish_reason'] == 'format_choice'
    result = stream({'message': 'Single HTML file', 'file_format': 'single',
                     'choice_id': choice['format_choice']['id']})
    assert result.get('artifact'), result
    token = result['artifact']['url'].split('/')[-1][:-4]
    with zipfile.ZipFile(io.BytesIO(app.artifacts[token])) as archive:
        html = archive.read('index.html').decode('utf-8')
    assert 'Numbered Block Shooter' in html and 'createNumberedBlockGame' in html
    assert 'platformer' not in html.lower()
