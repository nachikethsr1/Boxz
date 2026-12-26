"""A pinned, reviewed tower-defense plan assembled from text skills.

This is one bounded integration, not arbitrary composition of text snippets.
"""
from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

from ..coding.engine import validate
from ..skills.text_registry import LIBRARIES_DIR, TextRegistry
from .orchestrator import RunResult

REVIEWED = {
    'can_place_tower_on_tile': '01f33b89aaa64dba02300a84679d1dede8bb65a4b272b96fc59a24ca606a6a46',
    'occupy_grid_tile': '97d1bc243f677ef10cd4681852a8c98e9997a6ec249d17448a02d268a70a4ea7',
    'select_tower_target': '68a01e96ef6c984dfb65d95a7f7247e9fb7994d8a93e3c571825fe6f6a11201a',
    'rotate_turret_toward': 'e66e5cb124bc21236567584dc8c7f7ba63e3a84656f5cb447753ae1210438553',
    'predict_lead_position': 'bbe84a781b453228d67962a627f689b7ccd71bbecdf1dbc3ee09fafa8883ca30',
    'follow_lane_waypoints': 'fd2b5907df0197c15679d2f99523355626c8d64629558948bf6dd62dac82cfb5',
    'apply_splash_damage': 'c292ba22f29652355a28a82fc7f40d17fa3b86303bd779ab948baee2f1ee2f34',
    'create_resource_economy': '201407fb07a9bc624973e326ccb48f1c60a15a2096d84550a7871604871f24f1',
    'upgrade_tower_stats': 'c638c980cba898f0ce1b13666592f579366e8872987160484e075d3bb9776bb2',
    'create_fixed_timestep_loop': '2742998d6dfbebcc3fa5fc00f9113f5846ad6e487d15755763ab9963faae2df3',
    'draw_progress_arc': '967bcc6f155a1a2f87c39b971d0f4876e0853e08b86c1dadb4bbfd94e59977de',
    'draw_health_pip_row': '3b527282b5675b0297cff7681555b7920342b3daafa7d9239711dd026613f84d',
    'draw_rounded_rect': '2cda76ff03d21459055e08d82e143de037e2e98cca258b89006d049c2777cbeb',
    'create_floating_popups': '80b3b9b14a1e1bb861f4b94f6f7e1c08ef48445c661edc1ae8d5ac656e49cd93',
    'create_hit_flash': '57fcc4d94f5a674bdebf9fe1d33bf11cce2c95c572cd289376af102962765204',
    'draw_drop_shadow': 'a15180d73d7641a8c4ee71871ecc17af4602858fcb100f5b85a3aaa3f3dd2115',
    'draw_directional_arrow': 'e494b09bdb4b903fdbfbe497a647ef0729fab46c3f153bb85f5a31225a4102f0',
    'create_score_ticker': '1cc09685f3feb41475de7b5f6a4483e9cecbb5f2c384444dab8a2de939a2fc7c',
    'create_smooth_bar': '767ff949a7af2707d086a8c3bed2123bd1e28213587fe15bc39f5f5541cad4bd',
    'clamp_delta_time': '6b781f603c496c2fb647616a3721a038447650d05c79bc75ca90c3fc528d9d72',
}


NEW_REVIEWED = {'AI and Game Logic Skill Library.txt': {
    'create_wave_spawner': '7642361356bce7477b05cf9007665f057569e26cd9d948aea54e573229393502',
}}


def reviewed_new_code(registry=None):
    filename = 'AI and Game Logic Skill Library.txt'
    source = registry or TextRegistry.load([LIBRARIES_DIR / filename]); pins = NEW_REVIEWED[filename]
    resolved = source.resolve_dependencies(pins)
    if not resolved['ok'] or resolved['order'] != list(pins):
        raise ValueError('Tower-defense wave dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in pins.items():
        skill = source.get_skill(sid); code = skill.fields.get('IMPLEMENTATION', '')
        if not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest() != expected:
            raise ValueError(f'{sid} changed; review required')
        parts.append('// Reviewed source: ' + filename + ' / ' + sid + '\n' + code)
    return '\n'.join(parts)


def matches(message: str) -> bool:
    text = re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$', '', message, flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
                             r'(?:(?:me|us)\s+)?(?:a\s+)?(?:simple\s+|basic\s+)?'
                             r'tower[ -]defen[cs]e(?:\s+game)?[.!?]*\s*', text, re.I))


def is_request(message: str) -> bool:
    return bool(re.search(r'\b(?:make|build|create)\b', message, re.I) and
                re.search(r'\btower[ -]defen[cs]e\b', message, re.I))


def reviewed_code(registry: TextRegistry | None = None) -> tuple[list[str], str]:
    registry = registry or TextRegistry.load()
    resolved = registry.resolve_dependencies(REVIEWED)
    if not resolved['ok'] or resolved['order'] != list(REVIEWED):
        raise ValueError('Tower-defense dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in REVIEWED.items():
        skill = registry.get_skill(sid)
        code = skill.fields.get('IMPLEMENTATION', '')
        if (not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or
                hashlib.sha256(code.encode()).hexdigest() != expected):
            raise ValueError(f'{sid} changed; review required')
        parts.append('// Original text skill: ' + sid + '\n' + code)
    return list(REVIEWED), '\n\n'.join(parts) + '\n\n' + reviewed_new_code()


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Tower Defense</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Tower Defense</h1><p>Tap an empty grass tile to build a tower ($60). Select a tower and press Upgrade ($50). Stop three enemy waves. R restarts.</p><p id="status" aria-live="polite"></p><canvas id="game" width="720" height="400" tabindex="0" aria-label="Tower defense board. Use arrow keys to select a tile, then Enter to build or select a tower."></canvas><div><button id="upgrade">Upgrade ($50)</button><button id="restart">Restart</button></div><p>Keyboard: arrow keys select a tile, Enter builds or selects, U upgrades.</p></main><script src="game.js"></script></body></html>'''
CSS = '''*{box-sizing:border-box}body{margin:0;background:#0f172a;color:#f1f5f9;font:16px system-ui,sans-serif}main{max-width:760px;margin:auto;padding:1rem}canvas{display:block;max-width:100%;height:auto;background:#164e3e;border:2px solid #64748b;touch-action:manipulation}button{font:inherit;padding:.65rem;margin:.6rem .4rem 0 0}#status{min-height:1.5em}'''
GLUE = r'''
const canvas = document.getElementById('game'), ctx = canvas.getContext('2d');
const status = document.getElementById('status');
const TILE = 80, COLS = 9, ROWS = 5, PATH_ROW = 2;
const waypoints = [{x: TILE*COLS+12, y: PATH_ROW*TILE+TILE/2}];
let grid, towers, enemies, shots, economy, waves, popups, ticker, lifeBar;
let lives, score, selected, cursor, outcome;
function resetGame() {
  grid = Array.from({length:ROWS}, (_,r) => Array.from({length:COLS}, () => r===PATH_ROW ? 1 : 0));
  towers=[]; enemies=[]; shots=[]; economy=createResourceEconomy(120,2);
  popups=createFloatingPopups(); ticker=createScoreTicker(); lifeBar=createSmoothBar(1);
  lives=5; score=0; selected=null; cursor={col:2,row:1}; outcome='playing';
  waves=createWaveSpawner(3,2,(wave,index) => {
    enemies.push({x:-20-index*35,y:PATH_ROW*TILE+TILE/2, waypointIdx:0, speed:35+wave*2,
      progress:0,hp:38+wave*8,maxHp:38+wave*8, vx:35+wave*2,vy:0,flash:createHitFlash()});
  }, 2);
}
function chooseTile(col,row) {
  if (outcome!=='playing' || row<0 || row>=ROWS || col<0 || col>=COLS) return;
  cursor={col,row};
  const existing=towers.find(t=>t.col===col && t.row===row);
  if (existing) { selected=existing; return; }
  if (!canPlaceTower(grid,col,row) || !economy.spend(60)) return;
  setTileOccupancy(grid,col,row,2);
  selected={col,row,x:col*TILE+TILE/2,y:row*TILE+TILE/2,angle:0,range:150,
    level:1,damage:18,fireRate:1.8,cooldown:0,value:60};
  towers.push(selected);
}
function upgradeSelected() {
  if (outcome!=='playing' || !selected || !economy.spend(50)) return;
  upgradeTower(selected,50); popups.spawn(selected.x,selected.y,'UP!','#facc15');
}
canvas.addEventListener('pointerdown', e => {
  const rect=canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const x=(e.clientX-rect.left)*canvas.width/rect.width, y=(e.clientY-rect.top)*canvas.height/rect.height;
  chooseTile(Math.floor(x/TILE),Math.floor(y/TILE));
});
document.getElementById('upgrade').addEventListener('click',upgradeSelected);
document.getElementById('restart').addEventListener('click',resetGame);
window.addEventListener('keydown',e => {
  if(e.target?.tagName==='BUTTON' && (e.code==='Space'||e.code==='Enter'))return;
  const dirs={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
  if (dirs[e.code]) { e.preventDefault(); const [dx,dy]=dirs[e.code];
    cursor.col=Math.max(0,Math.min(COLS-1,cursor.col+dx));cursor.row=Math.max(0,Math.min(ROWS-1,cursor.row+dy));
  } else if (e.code==='Enter') {e.preventDefault();chooseTile(cursor.col,cursor.row);}
  else if (e.code==='KeyU') upgradeSelected();
  else if (e.code==='KeyR') resetGame();
});
function update(rawDt) {
  const dt=clampDeltaTime(rawDt,0.05);
  if (outcome!=='playing') return;
  economy.update(dt);popups.update(dt);ticker.update(dt);lifeBar.update(lives/5,dt);
  if (waves.wave()>=3 && enemies.length===0 && shots.length===0) {outcome='won'; return;}
  waves.update(enemies.length,dt);
  for (const enemy of enemies) {
    enemy.flash.update(dt);
    if (followLaneWaypoints(enemy,waypoints,dt)) {enemy.escaped=true; lives--;}
  }
  enemies=enemies.filter(e=>!e.escaped);
  if (lives<=0) {lives=0;outcome='lost';return;}
  for (const tower of towers) {
    tower.cooldown=Math.max(0,tower.cooldown-dt);
    const target=selectTowerTarget(tower,enemies,'first');
    if (!target) continue;
    const lead=predictLeadPosition(tower,target,300);
    if (rotateTurretToward(tower,lead,7,dt) && tower.cooldown===0) {
      tower.cooldown=1/tower.fireRate;
      shots.push({x:tower.x,y:tower.y,tx:lead.x,ty:lead.y,speed:300,damage:tower.damage});
    }
  }
  for (const shot of shots) {
    const dx=shot.tx-shot.x,dy=shot.ty-shot.y,distance=Math.hypot(dx,dy),step=shot.speed*dt;
    if (distance<=step) {
      shot.done=true;
      const alive=enemies.filter(e=>e.hp>0);
      applySplashDamage(shot.tx,shot.ty,27,shot.damage,alive);
      for (const e of alive) if (Math.hypot(e.x-shot.tx,e.y-shot.ty)<=27) e.flash.trigger();
    } else {shot.x+=dx/distance*step;shot.y+=dy/distance*step;}
  }
  shots=shots.filter(s=>!s.done);
  for (const e of enemies) if (e.hp<=0) {economy.add(12);score+=100;popups.spawn(e.x,e.y,'+100','#facc15');}
  enemies=enemies.filter(e=>e.hp>0);
  ticker.setTarget(score);
}
function render() {
  ctx.clearRect(0,0,canvas.width,canvas.height);
  for(let r=0;r<ROWS;r++) for(let c=0;c<COLS;c++) {
    ctx.fillStyle=r===PATH_ROW?'#8b7355':((r+c)%2?'#145b42':'#176b4b');ctx.fillRect(c*TILE,r*TILE,TILE-1,TILE-1);
  }
  ctx.strokeStyle='#fef08a';ctx.lineWidth=2;ctx.strokeRect(cursor.col*TILE+2,cursor.row*TILE+2,TILE-4,TILE-4);
  for(const t of towers) {
    drawDropShadow(ctx,t.x,t.y+20,20,7,.3);
    drawRoundedRect(ctx,t.x-19,t.y-19,38,38,7,t===selected?'#fbbf24':'#38bdf8');
    drawArrow(ctx,t.x,t.y,t.angle,18,'#0f172a');
    drawProgressArc(ctx,t.x,t.y,25,1-Math.min(1,t.cooldown*t.fireRate),'#e2e8f0',3);
  }
  for(const e of enemies) {
    ctx.fillStyle=e.flash.isFlashing()?'#fff':'#ef4444';ctx.beginPath();ctx.arc(e.x,e.y,14,0,Math.PI*2);ctx.fill();
    ctx.fillStyle='#0f172a';ctx.fillRect(e.x-15,e.y-23,30,4);ctx.fillStyle='#4ade80';ctx.fillRect(e.x-15,e.y-23,30*Math.max(0,e.hp/e.maxHp),4);
  }
  for(const s of shots){ctx.fillStyle='#fef08a';ctx.beginPath();ctx.arc(s.x,s.y,4,0,Math.PI*2);ctx.fill();}
  popups.draw(ctx);
  drawHealthPips(ctx,18,18,lives,5,5,16);
  lifeBar.draw(ctx,15,32,80,8);
  status.textContent=`Wave ${waves.wave()}/3 · Money $${economy.balance()} · Score ${ticker.value()}` +
    (selected?` · Tower level ${selected.level}`:'') + (outcome==='won'?' · You win!':outcome==='lost'?' · Game over.':'');
}
resetGame();render();
const loop=createFixedTimestepLoop(update,render);loop.start();
'''


def build(workspace: Path) -> RunResult:
    result = RunResult(ok=False, stage='validate', trace=['reviewed_tower_defense_adapter'])
    try:
        order, code = reviewed_code()
        js = code + '\n' + GLUE
        syntax = validate(js, 'javascript')
        if syntax.status != 'passed':
            raise ValueError('JavaScript syntax could not be verified: ' + str(syntax))
        workspace.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix='tower-defense-', dir=str(workspace)))
        for name, body in {'index.html': HTML, 'style.css': CSS, 'game.js': js}.items():
            (path / name).write_text(body, encoding='utf-8')
        result.project = SimpleNamespace(order=order)
        result.path, result.ok, result.stage = path, True, 'assembled'
        result.trace.extend(['resolved reviewed dependencies', 'javascript syntax passed',
                             'behaviour not verified for this build', 'real browser not tested'])
        result.message = ('Built a basic tower-defense game from reviewed text skills and adapter code. '
                          'Place and upgrade towers to defend against three waves. '
                          'JavaScript syntax passed; this build was not behaviour-tested or tested in a real browser.')
    except (ValueError, OSError, UnicodeError) as exc:
        result.problems.append(str(exc))
        result.message = 'Could not assemble tower defense: ' + str(exc)
    return result
