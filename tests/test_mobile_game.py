"""The separately adapted single-file mobile demo keeps Boxz's game intact."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / 'examples/boxz-platformer.html'
MOBILE = ROOT / 'examples/boxz-platformer-mobile.html'


def scripts(path):
    return re.findall(r'<script>\n(.*?)</script>', path.read_text(encoding='utf-8'), re.S)


def test_boxz_game_code_remains_unchanged():
    assert len(scripts(ORIGINAL)) == 1
    assert len(scripts(MOBILE)) == 2
    assert scripts(ORIGINAL)[0] == scripts(MOBILE)[0]


def test_mobile_pointer_controls_in_stubbed_dom(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    original, touch = scripts(MOBILE)
    stub = r'''
const assert = require('assert');
const elements = {};
function makeButton() {
  const handlers = {};
  return {handlers, classList: {add(){}, remove(){}, toggle(){}},
    addEventListener(name, fn) { (handlers[name] ||= []).push(fn); },
    setPointerCapture(){},
    emit(name, id=1) { for (const fn of (handlers[name] || []))
      fn({pointerId: id, pointerType:'touch', button:0, preventDefault(){}}); }};
}
for (const name of ['leftButton', 'rightButton', 'jumpButton', 'restartButton']) elements[name]=makeButton();
const contextStub = {clearRect(){},fillRect(){},fillText(){}};
elements.gameCanvas = {width:800,height:400,getContext(){return contextStub;}};
const window = {addEventListener(){}};
const document = {getElementById(name){return elements[name];}};
function requestAnimationFrame(){}
'''
    assertions = r'''
for (let i=0; i<120; i++) update();
assert(player.onGround);
let x0=player.x;
elements.rightButton.emit('pointerdown', 1);
for (let i=0; i<10; i++) update();
assert(player.x>x0, 'holding right moves the player');
elements.jumpButton.emit('pointerdown', 2);
update(); assert(player.y<312, 'jump works while moving');
elements.rightButton.emit('pointerup', 1);
assert.strictEqual(keys.ArrowRight,false);
assert.strictEqual(keys[' '],true, 'releasing movement must not release jump');
elements.jumpButton.emit('pointercancel', 2);
assert.strictEqual(keys[' '],false, 'cancel releases jump');
elements.leftButton.emit('pointerdown', 3);
elements.leftButton.emit('lostpointercapture', 3);
assert.strictEqual(keys.ArrowLeft,false);
player.x=goal.x; player.y=goal.y; player.vx=0; player.vy=0; update();
assert(won); elements.restartButton.emit('click');
assert(!won && player.x===player.startX, 'restart resets game');
'''
    path = tmp_path / 'mobile.cjs'
    path.write_text(stub + original + touch + assertions, encoding='utf-8')
    result = subprocess.run([node, str(path)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
