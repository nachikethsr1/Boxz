"""Optional real-Chromium gameplay smoke tests; see environment variables below."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import shutil
import subprocess
import threading

import pytest

from boxz.app.server import inline_project
from boxz.plan import arcade_shooter, brick_breaker, dungeon, grid_games, racing, skill_runner, falling_blocks, tower_defense


def test_generated_games_in_real_headless_chromium(tmp_path):
    browser = os.environ.get('BOXZ_CHROMIUM')
    playwright = os.environ.get('BOXZ_PLAYWRIGHT_CORE')
    if not shutil.which('node') or not browser or not playwright:
        pytest.skip('requires BOXZ_CHROMIUM and BOXZ_PLAYWRIGHT_CORE')
    if not Path(browser).is_file() or not Path(playwright).is_file():
        pytest.skip('configured Chromium or Playwright Core is missing')
    plans = {
        '2048': grid_games.build('2048', tmp_path),
        'match3': grid_games.build('match3', tmp_path),
        'minesweeper': grid_games.build('minesweeper', tmp_path),
        'sokoban': grid_games.build('sokoban', tmp_path),
        'brick': brick_breaker.build(tmp_path),
        'racing': racing.build(tmp_path),
        'dungeon': dungeon.build(tmp_path),
        'shooter': arcade_shooter.build(tmp_path),
        'runner': skill_runner.build(tmp_path),
        'blocks': falling_blocks.build(tmp_path),
        'tower': tower_defense.build(tmp_path),
    }
    assert all(result.ok for result in plans.values()), {k: v.message for k, v in plans.items()}
    # Exercise the same validated bundling path used for single-file downloads.
    for name in plans:
        root = plans[name].path
        files = {filename: (root / filename).read_bytes() for filename in ('index.html', 'style.css', 'game.js')}
        (root / 'single.html').write_bytes(inline_project(files))
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(tmp_path)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        urls = {name: f'http://127.0.0.1:{server.server_port}/{result.path.name}/index.html'
                for name, result in plans.items()}
        for name in plans:
            urls[name + '_single'] = f'http://127.0.0.1:{server.server_port}/{plans[name].path.name}/single.html'
        script = Path(__file__).parent / 'browser' / 'real_games.cjs'
        result = subprocess.run(['node', str(script), json.dumps(urls)], capture_output=True,
                                text=True, timeout=45)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
