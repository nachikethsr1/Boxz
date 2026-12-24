from pathlib import Path
import os
import shutil
import subprocess

import pytest

from boxz.coding.library import validate_project
from boxz.coding.system import CodingSystem
from boxz.coding.text_game import SOURCE, TextGameError, build_platformer, load_reviewed, matches_request


def test_curated_skills_and_syntax():
    project = build_platformer()
    assert set(project.files) == {'index.html', 'app.js', 'style.css'}
    assert 'platformer_move_x' in project.values['skills']
    report = validate_project(project)
    assert not report.failed
    if shutil.which('node'):
        assert report.ok


def test_only_explicit_plain_platformer_request_routes():
    for text in ('make a platform game', 'Please build a basic platformer!', 'create a simple platformer game'):
        assert matches_request(text)
    for text in ('make a platform game with enemies', 'make a 3D platformer', 'what is a platformer?', 'make a snake game'):
        assert not matches_request(text)


def test_build_from_coding_system():
    system = CodingSystem.from_files()
    result = system.handle('make a basic platformer')
    assert result.handled and result.source == 'text_skills'
    assert result.project and result.project.template_id == 'text_skills_platformer'
    assert not result.validation.browser_tested
    assert 'nothing was run in a browser' in result.text.lower()


def test_missing_and_modified_skill_fails_closed(tmp_path):
    original = SOURCE.read_text(encoding='utf-8')
    path = tmp_path / 'skills.txt'
    path.write_text(original.replace('function applyGravity(obj)', 'function changedGravity(obj)'), encoding='utf-8')
    with pytest.raises(TextGameError, match='needs review'):
        build_platformer(path)
    path.write_text(original.replace('=== SKILL: jump\n', '=== SKILL: missing_jump\n'), encoding='utf-8')
    with pytest.raises(TextGameError, match='Missing reviewed skills'):
        load_reviewed(path)


def test_duplicate_reviewed_id_fails_closed(tmp_path):
    text = SOURCE.read_text(encoding='utf-8')
    block = text[text.index('=== SKILL: jump\n'):text.index('=== END SKILL', text.index('=== SKILL: jump\n')) + len('=== END SKILL')]
    path = tmp_path / 'skills.txt'
    path.write_text(text + '\n' + block + '\n', encoding='utf-8')
    with pytest.raises(TextGameError, match='Duplicate'):
        load_reviewed(path)


def test_real_chromium_platformer(tmp_path):
    if os.environ.get('BOXZ_BROWSER_TEST') != '1':
        pytest.skip('set BOXZ_BROWSER_TEST=1 to run the real Chromium test')
    node = shutil.which('node')
    assert node and Path('node_modules/playwright-core').exists() and Path('node_modules/@sparticuz/chromium').exists(), 'install the browser test dependencies'
    for name, content in build_platformer().files.items():
        (tmp_path / name).write_text(content, encoding='utf-8')
    result = subprocess.run([node, 'tests/browser/text_platformer.cjs', str(tmp_path / 'index.html')], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


def test_game_behaviour_in_node_stub(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    app = build_platformer().files['app.js']
    prefix = """
const assert = require('assert');
const handlers = {};
const window = {addEventListener: (event, cb) => (handlers[event] ||= []).push(cb)};
const context = {clearRect(){}, fillRect(){}, fillText(){}};
const canvasStub = {width:800,height:400,getContext: () => context};
const document = {getElementById: () => canvasStub};
function requestAnimationFrame() {}
function press(key) { for (const fn of handlers.keydown || []) fn({key, preventDefault(){}}); }
function release(key) { for (const fn of handlers.keyup || []) fn({key}); }
"""
    suffix = """
for (let i = 0; i < 120; i++) update();
assert.equal(player.y, 312);
assert(player.onGround);
const x = player.x; press('ArrowRight'); for (let i = 0; i < 10; i++) update(); release('ArrowRight');
assert(player.x > x);
press(' '); update(); release(' '); assert(player.y < 312);
for (let i = 0; i < 120; i++) update();
assert(player.onGround);
player.x = goal.x; player.y = goal.y; player.vx = player.vy = 0; update();
assert(won); press('r'); assert(!won && player.x === 50);
draw();
"""
    script = tmp_path / 'test.cjs'
    script.write_text(prefix + app + suffix, encoding='utf-8')
    result = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_full_level_playable_in_node_stub(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    app = build_platformer().files['app.js']
    prefix = '''const window={addEventListener(){}};
const ctxStub={clearRect(){},fillRect(){},fillText(){}};
const document={getElementById:()=>({width:800,height:400,getContext:()=>ctxStub})};
function requestAnimationFrame(){}\n'''
    suffix = '''
let holdingJump = false;
for (let tick=0; tick<900 && !won; tick++) {
  keys.ArrowRight=true;
  if (!player.onGround && player.vy >= 0) holdingJump = false;
  if (player.onGround && ((player.y>300 && player.x>130) ||
    (player.y<240 && player.y>220 && player.x>300) ||
    (player.y<170 && player.y>150 && player.x>500))) holdingJump = true;
  keys[" "] = holdingJump;
  update();
}
if (!won) throw Error('The flag could not be reached from the starting point');
'''
    script = tmp_path / 'play.cjs'
    script.write_text(prefix + app + suffix, encoding='utf-8')
    result = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_request_reaches_text_builder_through_chat():
    from boxz.chat.engine import ChatEngine
    from boxz.config import GenerationConfig, ModelConfig
    from boxz.model.transformer import build_model
    from boxz.tokenizer.bpe import BPETokenizer
    tok = BPETokenizer().train('hello world game ' * 200, vocab_size=280)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=1, d_model=16,
                      d_ff=32, context_length=128)
    engine = ChatEngine(build_model(cfg, seed=0), tok)
    reply = engine.reply('make a platform game', GenerationConfig(max_new_tokens=4))
    assert reply.finish_reason == 'coding_match'
    assert reply.tools['source'] == 'text_skills'
    assert len(reply.tools['project']['files']) == 3


def test_new_platformer_skills_are_pinned_and_fail_closed():
    from dataclasses import replace
    from boxz.coding.text_game import load_reviewed_2d
    from boxz.skills.text_registry import TextRegistry
    registry = TextRegistry.load()
    assert set(load_reviewed_2d(registry)) == {
        'create_coyote_timer', 'create_jump_buffer', 'create_checkpoint_system',
        'apply_variable_jump_cut', 'update_horizontal_accel', 'create_dash_ability',
        'resolve_one_way_platform', 'update_moving_platform', 'update_ladder_climb', 'update_wall_slide_jump'}
    skill = registry.skills['create_jump_buffer']
    registry.skills['create_jump_buffer'] = replace(skill, fields={**skill.fields, 'IMPLEMENTATION': 'changed'})
    with pytest.raises(TextGameError, match='needs review'):
        load_reviewed_2d(registry)


def test_platformer_coyote_buffer_and_reset_in_node(tmp_path):
    if not shutil.which('node'):
        pytest.skip('node not available')
    app = build_platformer().files['app.js']
    prefix = '''const assert = require('assert');
const window = {addEventListener(){}};
const ctxStub = {clearRect(){},fillRect(){},fillText(){}};
const document = {getElementById:()=>({width:800,height:400,getContext:()=>ctxStub})};
function requestAnimationFrame(){}\n'''
    suffix = '''
// Establish ground contact, then leave an edge and jump during grace period.
player.x = 50; player.y = 312; player.onGround = true;
update(); player.x = 50; player.y = 250; player.onGround = false;
keys[' '] = true; update();
assert(player.vy < 0, 'coyote jump is applied after leaving ground');
// Press shortly before landing; the buffered input fires on the next update.
reset(); keys[' '] = false; update();
player.x = 50; player.y = 311; player.vy = 2; player.onGround = false;
keys[' '] = true; update(); assert(player.onGround, 'land while buffering');
update(); assert(player.vy < 0, 'buffered jump fires on landing');
// Reset clears jump buffer and returns to initial checkpoint.
reset(); keys[' '] = false; update();
assert.equal(player.x, player.startX); assert(!won);
'''
    script = tmp_path / 'behaviour.cjs'
    script.write_text(prefix + app + suffix, encoding='utf-8')
    result = subprocess.run(['node', str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_platformer_dash_and_variable_jump_in_node(tmp_path):
    if not shutil.which('node'):
        pytest.skip('node not available')
    app = build_platformer().files['app.js']
    prefix = '''const assert = require('assert');
const window = {addEventListener(){}};
const ctxStub = {clearRect(){},fillRect(){},fillText(){}};
const document = {getElementById:()=>({width:800,height:400,getContext:()=>ctxStub})};
function requestAnimationFrame(){}\n'''
    suffix = '''
for(let i=0;i<120;i++)update();
keys[' '] = true; update(); update(); const beforeRelease=player.vy;
keys[' '] = false; update();
assert(player.vy > beforeRelease, 'releasing jump cuts upward velocity');
reset(); keys[' '] = false; for(let i=0;i<120;i++)update();
const x=player.x; keys.x=true; update();
assert(player.x > x+4, 'dash moves faster than ordinary running');
assert(dash.isDashing(), 'dash duration active');
keys.x=false; for(let i=0;i<15;i++)update();
const after=player.x; keys.x=true; update();
assert(player.x-after<=4, 'dash cannot repeat during cooldown');
reset(); keys.x=false; update(); keys.x=true; const restartX=player.x; update();
assert(player.x>restartX+4, 'reset clears dash cooldown');
'''
    script = tmp_path / 'dash.cjs'
    script.write_text(prefix + app + suffix, encoding='utf-8')
    result = subprocess.run(['node', str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_connected_platformer_ladder_one_way_and_wall_skills(tmp_path):
    if not shutil.which('node'):
        pytest.skip('node not available')
    app = build_platformer().files['app.js']
    prefix = '''const assert = require('assert');
const window = {addEventListener(){}};
const ctxStub = {clearRect(){},fillRect(){},fillText(){}};
const document = {getElementById:()=>({width:800,height:400,getContext:()=>ctxStub})};
function requestAnimationFrame(){}\n'''
    suffix = '''
reset(); player.x=750;player.y=260;player.vy=0;player.onGround=false;
keys.ArrowUp=true;const beforeClimb=player.y;update();
assert(player.y < beforeClimb, 'up climbs ladder rather than applying gravity');
keys.ArrowUp=false;reset();
player.x=moving.x+5;player.y=moving.y-player.height-1;player.vy=3;player.onGround=false;update();
assert(player.onGround && player.y===moving.y-player.height,'lands on moving one-way platform');
const beforeRide=player.x;update();assert(player.x>beforeRide,'moving platform carries a grounded player');
keys.ArrowDown=true;const beforeDrop=player.y;update();keys.ArrowDown=false;
assert(player.y>beforeDrop,'down drops through the one-way platform');
reset();player.x=164;player.y=260;player.vy=8;player.onGround=false;update();
assert(player.vy<6,'wall slide caps falling speed');
reset();player.x=164;player.y=260;player.vy=8;player.onGround=false;keys[' ']=true;update();
assert(player.vx<0 && player.vy<0,'wall jump pushes away and upward');
'''
    script = tmp_path / 'movement.cjs'
    script.write_text(prefix + app + suffix, encoding='utf-8')
    result = subprocess.run(['node', str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
