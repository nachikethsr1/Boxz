import io
import json
import threading
import zipfile
from pathlib import Path

from boxz.app.server import BoxzApp


def app():
    instance = BoxzApp.__new__(BoxzApp)
    instance.artifacts = {}
    instance.lock = threading.Lock()
    return instance


def reply(path, ok=True):
    return {'tools': {'conversation': {'reply': {'run': {
        'ok': ok, 'path': str(path), 'stage': 'verified',
        'claims': ['one check passed'], 'verify': {'ok': True}}}}}}


def create_project(path):
    path.mkdir(parents=True)
    for name in ('index.html', 'game.js', 'style.css'):
        (path / name).write_text(name)


def test_artifact_snapshots_only_known_project_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    project = Path('projects/game')
    create_project(project)
    (project / 'private.txt').write_text('must not be included')
    instance = app()
    result = reply(project)
    instance._attach_artifact(result)
    artifact = result['artifact']
    token = artifact['url'].split('/')[-1][:-4]
    with zipfile.ZipFile(io.BytesIO(instance.artifacts[token])) as z:
        assert set(z.namelist()) == {'index.html', 'game.js', 'style.css', 'boxz-build-report.json'}
        report = json.loads(z.read('boxz-build-report.json'))
        assert report['claims'] == ['one check passed']
    (project / 'game.js').write_text('changed')
    with zipfile.ZipFile(io.BytesIO(instance.artifacts[token])) as z:
        assert z.read('game.js') == b'game.js'


def test_outside_paths_symlinks_and_failed_builds_are_not_exported(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    outside = Path('elsewhere')
    create_project(outside)
    Path('projects').mkdir()
    Path('projects/escape').symlink_to(outside.resolve(), target_is_directory=True)
    for path, ok in [(outside, True), (Path('projects/escape'), True), (outside, False)]:
        instance = app()
        result = reply(path, ok)
        instance._attach_artifact(result)
        assert 'artifact' not in result
        assert not instance.artifacts
    create_project(Path('projects/incomplete'))
    (Path('projects/incomplete') / 'game.js').unlink()
    (Path('projects/incomplete') / 'game.js').symlink_to(outside.resolve() / 'game.js')
    result = reply('projects/incomplete')
    app()._attach_artifact(result)
    assert 'artifact' not in result


def test_single_file_constraint_is_reported_not_silently_ignored(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    project = Path('projects/game')
    create_project(project)
    result = reply(project)
    result['text'] = 'Built project.'
    planner = result['tools']['conversation']['reply']
    planner['decision'] = {'understood': {'constraints': ['single file']}}
    instance = app()
    instance._attach_artifact(result)
    assert 'single-file format was not fulfilled' in result['text']
    token = result['artifact']['url'].split('/')[-1][:-4]
    with zipfile.ZipFile(io.BytesIO(instance.artifacts[token])) as z:
        report = json.loads(z.read('boxz-build-report.json'))
        assert report['known_limitations'] == result['artifact']['known_limitations']


def test_download_endpoint_and_reset_invalidate_snapshot(tmp_path, monkeypatch):
    import urllib.error
    import urllib.request
    from boxz.app.server import make_server
    monkeypatch.chdir(tmp_path)
    project = Path('projects/game')
    create_project(project)
    instance = app()
    result = reply(project)
    instance._attach_artifact(result)
    server = make_server(instance, host='127.0.0.1', port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f'http://127.0.0.1:{server.server_address[1]}' + result['artifact']['url']
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            assert response.headers['Content-Type'] == 'application/zip'
            assert 'attachment' in response.headers['Content-Disposition']
            assert response.headers['X-Content-Type-Options'] == 'nosniff'
            assert zipfile.is_zipfile(io.BytesIO(response.read()))
        instance.artifacts.clear()
        try:
            urllib.request.urlopen(url, timeout=10)
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
        else:
            assert False, 'cleared artifact must not be downloadable'
    finally:
        server.shutdown()
        server.server_close()


def test_previews_match_zip_and_do_not_require_disk_after_snapshot(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    project = Path('projects/game')
    create_project(project)
    dangerous = '<script>window.notExecuted = true</script>\n& hello'
    (project / 'index.html').write_text(dangerous, encoding='utf-8')
    instance = app()
    result = reply(project)
    instance._attach_artifact(result)
    artifact = result['artifact']
    previews = {item['name']: item['content'] for item in artifact['previews']}
    assert previews['index.html'] == dangerous
    token = artifact['url'].split('/')[-1][:-4]
    with zipfile.ZipFile(io.BytesIO(instance.artifacts[token])) as archive:
        assert set(previews) == set(archive.namelist())
        for name, content in previews.items():
            assert content.encode('utf-8') == archive.read(name)
    (project / 'index.html').write_text('changed later')
    assert previews['index.html'] == dangerous


def test_non_utf8_file_preview_reports_error_without_losing_download(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    project = Path('projects/game')
    create_project(project)
    (project / 'game.js').write_bytes(b'\xff')
    instance = app()
    result = reply(project)
    instance._attach_artifact(result)
    preview = next(item for item in result['artifact']['previews'] if item['name'] == 'game.js')
    assert preview['content'] is None
    assert 'not UTF-8' in preview['error']
    assert instance.artifacts
