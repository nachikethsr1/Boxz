"""The chat file preview in jsdom (not a real browser test)."""
from pathlib import Path
import shutil
import subprocess
import pytest


def test_chat_artifact_ui():
    if not shutil.which('node') or not Path('tools/browser_probe/node_modules/jsdom').is_dir():
        pytest.skip('node and optional jsdom are required')
    result = subprocess.run(['node', 'tests/browser/chat_artifact_dom.cjs'],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_chat_file_format_buttons():
    if not shutil.which('node') or not Path('tools/browser_probe/node_modules/jsdom').is_dir():
        pytest.skip('node and optional jsdom are required')
    result = subprocess.run(['node', 'tests/browser/chat_format_dom.cjs'],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
