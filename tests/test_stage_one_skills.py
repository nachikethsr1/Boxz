"""Reviewed collision, movement and input snippets; Node stubs, not a browser."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest
from boxz.skills.text_registry import TextRegistry

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ('aabb_overlap', 'aabb_mtv', 'raycast_aabb', 'update_horizontal_accel',
          'vec2_normalize', 'create_input_mapper', 'create_touch_button')


def test_new_libraries_have_unique_ids_and_new_global_names():
    r = TextRegistry.load()
    assert len(r.skills) == 530
    assert not r.duplicates and not r.issues
    for sid in ('draw_ambient_radial_glow', 'draw_radial_glow',
                'create_arch_command_history', 'create_command_history'):
        assert sid in r.skills
    expected = {'create_game_state_machine': 'createGameStateMachine',
                'draw_minimap_radar': 'drawRadarMinimap',
                'add_micro_shake': 'createMicroShake',
                'draw_screen_vignette': 'drawScreenVignette'}
    for sid, symbol in expected.items():
        assert re.search(r'^function\s+' + symbol + r'\(', r.get_skill(sid).fields['IMPLEMENTATION'], re.M)


def test_fixes_and_input_movement_in_node_stubs(tmp_path):
    if not shutil.which('node'):
        pytest.skip('node is required')
    reg = TextRegistry.load()
    resolved = reg.resolve_dependencies(SKILLS)
    assert resolved['ok'], resolved['errors']
    source = '\n'.join(reg.get_skill(sid).fields.get('IMPLEMENTATION', '') for sid in resolved['order'])
    checks = r'''
const assert = require('assert');
const box = {x:10,y:0,width:10,height:10};
let hit = raycastAabb({x:0,y:0},{x:1,y:0},20,box);
assert.equal(hit.distance, 10); assert.equal(hit.y, 0);
assert.equal(raycastAabb({x:15,y:5},{x:1,y:0},2,box), null);
assert.equal(raycastAabb({x:15,y:5},{x:1,y:0},5,box).distance, 5);
assert.equal(raycastAabb({x:0,y:-1},{x:1,y:0},100,box), null);
assert.equal(raycastAabb({x:0,y:5},{x:0,y:0},100,box), null);
const outer = {x:0,y:0,width:100,height:100};
let inner = {x:40,y:40,width:10,height:10};
let mtv = aabbMtv(inner, outer); inner.x += mtv.x; inner.y += mtv.y;
assert.equal(aabbOverlap(inner, outer), false, 'contained box must fully separate');
assert.equal(aabbMtv({x:100,y:0,width:5,height:5},outer), null);
let body = {vx: 100, onGround: true};
updatePlatformerMoveX(body, 0, 0.05, {friction: 1000}); assert.equal(body.vx, 50);
updatePlatformerMoveX(body, 0, 1, {friction: 1000}); assert.equal(body.vx, 0);
let normalized = vec2Normalize({x:3,y:4});
assert(Math.abs(normalized.x-0.6) < 1e-9 && Math.abs(normalized.y-0.8) < 1e-9);
assert.deepEqual(vec2Normalize({x:0,y:0}), {x:0,y:0});
class Target {
  constructor() { this.listeners = {}; this.style = {}; this.removed = false; }
  addEventListener(k, fn) { (this.listeners[k] ||= new Set()).add(fn); }
  removeEventListener(k, fn) { this.listeners[k]?.delete(fn); }
  dispatch(k, e={}) { for (const fn of [...(this.listeners[k] || [])]) fn(e); }
  setPointerCapture() {}
  remove() { this.removed = true; }
}
const window = new Target();
const document = {createElement: () => new Target()};
const map = createInputMapper({right:['KeyD','ArrowRight']});
window.dispatch('keydown', {code:'KeyD', repeat:false});
assert(map.isHeld('right') && map.justPressed('right')); map.endFrame();
assert(map.isHeld('right') && !map.justPressed('right'));
window.dispatch('keydown', {code:'ArrowRight', repeat:false});
assert(!map.justPressed('right'), 'second key is not a new action press');
window.dispatch('keyup', {code:'KeyD'});
assert(map.isHeld('right'), 'other bound key is still held');
window.dispatch('keyup', {code:'ArrowRight'}); assert(!map.isHeld('right'));
window.dispatch('keydown', {code:'KeyD', repeat:false});
window.dispatch('blur'); assert(!map.isHeld('right')); map.destroy();
assert.equal(window.listeners.keydown.size, 0);
const parent = {appendChild(child) {this.child = child;}};
const touch = createTouchButton(parent, 'Jump');
touch.element.dispatch('pointerdown', {pointerId:1, preventDefault(){}});
assert(touch.isDown());
window.dispatch('pointerup', {pointerId:2}); assert(touch.isDown());
window.dispatch('pointerup', {pointerId:1}); assert(!touch.isDown());
touch.element.dispatch('pointerdown', {pointerId:3, preventDefault(){}});
window.dispatch('blur'); assert(!touch.isDown());
touch.destroy(); assert(touch.element.removed);
assert.equal(window.listeners.pointerup.size, 0);
console.log('collision, movement and input checks passed');
'''
    script = tmp_path / 'stage-one.cjs'
    script.write_text(source + '\n' + checks, encoding='utf-8')
    result = subprocess.run(['node', str(script)], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
