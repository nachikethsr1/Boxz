import io
import json
import threading
import zipfile
from pathlib import Path

import pytest
from boxz.app.server import BoxzApp, inline_project, is_coding_request


class Reply:
    def __init__(self, text, reason):
        self.text, self.reason = text, reason
    def to_dict(self):
        return {'text': self.text, 'finish_reason': self.reason, 'tools': {}}


class Engine:
    def __init__(self):
        self.messages = []
    def reply(self, message, cfg):
        self.messages.append(message)
        return Reply('done', 'conversation_build' if message == 'build it' else 'conversation_discuss')
    def reset(self):
        self.messages.clear()


def app():
    a = BoxzApp.__new__(BoxzApp)
    a.engine = Engine()
    a.lock = threading.Lock()
    a.artifacts = {}
    a.pending_format = None
    a.output_format = None
    return a


def test_format_is_asked_before_request_and_selection_replays_original():
    a = app()
    question = a.chat({'message': 'Make a platformer with coins'})
    assert question['finish_reason'] == 'format_choice'
    assert a.engine.messages == []
    choice_id = question['format_choice']['id']
    with pytest.raises(ValueError):
        a.chat({'message': 'Single file', 'file_format': 'single', 'choice_id': 'wrong'})
    a.chat({'message': 'Single file', 'file_format': 'single', 'choice_id': choice_id})
    assert a.engine.messages == ['Make a platformer with coins']
    assert a.output_format == 'single'
    a.chat({'message': 'build it'})
    assert a.engine.messages[-1] == 'build it'
    assert a.output_format is None
    assert a.chat({'message':'Make a platformer'})['finish_reason'] == 'format_choice'


def test_new_message_and_reset_invalidate_old_choice():
    a = app()
    choice = a.chat({'message':'Make a game'})['format_choice']['id']
    a.chat({'message':'hello'})
    with pytest.raises(ValueError):
        a.chat({'message':'single', 'file_format':'single', 'choice_id':choice})
    choice = a.chat({'message':'Create a website'})['format_choice']['id']
    a.reset()
    with pytest.raises(ValueError):
        a.chat({'message':'split', 'file_format':'split', 'choice_id':choice})


def test_examples_of_recognized_requests_and_explanation():
    for text in ['Make a game', 'Build a website', 'Write a Python function', 'Code a platformer']:
        assert is_coding_request(text)
    assert is_coding_request('Build a minesweeper game')
    assert not is_coding_request('How do I write a Python function?')
    assert not is_coding_request('hello')
    a = app()
    assert a.chat({'message':'build a snake'})['finish_reason'] == 'format_choice'
    assert not a.engine.messages


def sample_files():
    return {'index.html': b'<html><head><link rel="stylesheet" href="style.css"></head><body><script src="game.js"></script></body></html>',
            'style.css': b'body {color: red}', 'game.js': b'console.log(42);'}


def test_single_bundle_contains_exact_code_and_no_external_project_links():
    files = sample_files()
    html = inline_project(files)
    assert b'<style>\n' + files['style.css'] + b'\n</style>' in html
    assert b'<script>\n' + files['game.js'] + b'\n</script>' in html
    assert b'src="game.js"' not in html
    assert b'href="style.css"' not in html


def test_bundle_refuses_unsafe_or_unknown_shapes():
    files = sample_files()
    files['game.js'] = b'const x="</script>";'
    with pytest.raises(ValueError):
        inline_project(files)
    files = sample_files()
    files['index.html'] = b'<html>unknown</html>'
    with pytest.raises(ValueError):
        inline_project(files)


def test_single_artifact_contains_one_project_file_and_report(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = Path('projects/game')
    p.mkdir(parents=True)
    for name, body in sample_files().items():
        (p / name).write_bytes(body)
    result = {'text':'Built', 'tools':{'conversation':{'reply':{'run':{
        'ok':True, 'path':str(p), 'stage':'verified', 'claims':[], 'verify':{}}}}}}
    a = app()
    a._attach_artifact(result, 'single')
    artifact = result['artifact']
    assert artifact['files'] == ['index.html']
    token = artifact['url'].split('/')[-1][:-4]
    with zipfile.ZipFile(io.BytesIO(a.artifacts[token])) as archive:
        assert set(archive.namelist()) == {'index.html', 'boxz-build-report.json'}
        assert archive.read('index.html') == inline_project(sample_files())
        report = json.loads(archive.read('boxz-build-report.json'))
        assert 'not been independently tested' in report['known_limitations'][0]


def test_gta_request_warns_that_draft_skills_are_not_connected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = Path('projects/game')
    p.mkdir(parents=True)
    for name, body in sample_files().items():
        (p / name).write_bytes(body)
    result = {'text':'Built', 'tools':{'conversation':{'reply':{'run':{
        'ok':True, 'path':str(p), 'stage':'verified', 'claims':[], 'verify':{}}}}}}
    a = app()
    a.format_request = 'Make a top-down city where you can drive a car.'
    a._attach_artifact(result, 'split')
    assert 'text skills were not used' in result['text']
    assert 'City and vehicle features are not verified' in result['text']
    token = result['artifact']['url'].split('/')[-1][:-4]
    with zipfile.ZipFile(io.BytesIO(a.artifacts[token])) as archive:
        report = json.loads(archive.read('boxz-build-report.json'))
        assert any('GTA-style' in item for item in report['known_limitations'])
