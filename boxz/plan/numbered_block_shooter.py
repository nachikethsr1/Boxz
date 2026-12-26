"""Small explicitly requested numbered-block shooter; not a general composer."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace

from ..coding.engine import validate
from ..skills.text_registry import TextRegistry
from .orchestrator import RunResult

SKILL = 'spawn_spread_bullets'
DIGEST = '6ce40d60db80e9a37fc6ccb2950d6d8aa69bf18e32d32c08658985d1e06d80dc'


def matches(message: str) -> bool:
    # Explicit prototype request only; never silently drop custom requirements.
    return bool(re.fullmatch(r'\s*(?:(?:please|can you)\s+)?(?:build|make|create)\s+(?:(?:a|the)\s+)?numbered[ -]block shooter prototype[.!?]*\s*', message or '', re.I))


def is_request(message: str) -> bool:
    return bool(re.search(r'\b(?:build|make|create)\b', message or '', re.I)
                and re.search(r'\bnumbered[ -]block shooter\b', message or '', re.I))


def reviewed_code(registry: TextRegistry | None = None) -> str:
    registry = registry or TextRegistry.load()
    skill = registry.skills.get(SKILL)
    if skill is None:
        raise ValueError('Reviewed bullet skill unavailable or ambiguous')
    resolution = registry.resolve_dependencies([SKILL])
    code = skill.fields.get('IMPLEMENTATION', '')
    if (not resolution['ok'] or resolution['order'] != [SKILL]
            or not skill.fields.get('LANGUAGE', '').lower().startswith('javascript')
            or hashlib.sha256(code.encode()).hexdigest() != DIGEST):
        raise ValueError('Bullet skill or dependencies changed; review required')
    return '// Pinned reviewed text skill: spawn_spread_bullets\n' + code


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Numbered Block Shooter</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Numbered Block Shooter</h1><p>Move with arrows or A/D. Hold space or Fire to shoot. Destroy blocks to earn one point each; spend points on upgrades before they reach the bottom.</p><p id="status" aria-live="polite"></p><canvas id="game" width="480" height="600" aria-label="Numbered block shooter playfield"></canvas><div><button id="left">Left</button><button id="fire">Fire</button><button id="right">Right</button></div><div><button id="damage">Damage +1</button><button id="speed">Bullet speed +60</button><button id="reload">Reload faster</button><button id="restart">Restart</button></div></main><script src="game.js"></script></body></html>'''
CSS = '''*{box-sizing:border-box}body{margin:0;background:#101628;color:#f5f7ff;font:16px system-ui}main{max-width:520px;margin:auto;padding:1rem}canvas{display:block;width:100%;height:auto;border:2px solid #7184ad;background:#17233a;touch-action:none}button{font:inherit;margin:.2rem;padding:.6rem;touch-action:none}#status{min-height:3em}'''
JS = r'''
function createNumberedBlockGame() {
 const state={playerX:240, bullets:[], blocks:[], points:0, destroyed:0, damage:1,
   bulletSpeed:300, reload:0.5, cooldown:0, spawnTimer:0, running:true};
 function spawn(){ const hp=1+Math.floor(state.destroyed/4);
   state.blocks.push({x:Math.floor(Math.random()*9)*48,y:0,w:44,h:36,hp}); }
 function fire(){if(!state.running||state.cooldown>0)return false;
   state.bullets.push(...spawnSpreadBullets(state.playerX,550,-Math.PI/2,1,0,state.bulletSpeed,state.damage));
   state.cooldown=state.reload;return true;}
 function upgrade(kind){if(state.points<1 || !state.running)return false;
   if(kind==='damage')state.damage++;else if(kind==='speed')state.bulletSpeed+=60;
   else if(kind==='reload'){if(state.reload<=0.1)return false;state.reload=Math.max(0.1,Math.round((state.reload-0.05)*100)/100);}
   else return false;state.points--;return true;}
 function update(dt,input={}){if(!state.running)return;
   dt=Math.max(0,Math.min(0.05,dt));
   state.playerX=Math.max(12,Math.min(468,state.playerX+(Number(!!input.right)-Number(!!input.left))*250*dt));
   state.cooldown=Math.max(0,state.cooldown-dt);if(input.fire)fire();
   state.spawnTimer-=dt;if(state.spawnTimer<=0){spawn();state.spawnTimer=2;}
   for(const block of state.blocks)block.y+=24*dt;
   for(const bullet of state.bullets){const oldY=bullet.y;bullet.y+=bullet.vy*dt;bullet.x+=bullet.vx*dt;
     for(const block of state.blocks){if(block.hp<=0)continue;
       if(bullet.x+bullet.radius>=block.x&&bullet.x-bullet.radius<=block.x+block.w&&
          oldY+bullet.radius>=block.y&&bullet.y-bullet.radius<=block.y+block.h){
         block.hp-=bullet.damage;bullet.hit=true;break;}}
   }
   const destroyed=state.blocks.filter(b=>b.hp<=0).length;state.points+=destroyed;state.destroyed+=destroyed;
   state.blocks=state.blocks.filter(b=>b.hp>0);
   state.bullets=state.bullets.filter(b=>!b.hit&&b.y>-10);
   if(state.blocks.some(b=>b.y+b.h>=580))state.running=false;
 }
 return {state,update,fire,upgrade};
}
const canvas=document.getElementById('game'),ctx=canvas.getContext('2d'),status=document.getElementById('status');
let game=createNumberedBlockGame(),input={left:false,right:false,fire:false},last=0;
function render(){const s=game.state;ctx.clearRect(0,0,480,600);ctx.fillStyle='#70d7ff';ctx.fillRect(s.playerX-12,550,24,20);
 ctx.fillStyle='#ffe277';for(const b of s.bullets){ctx.beginPath();ctx.arc(b.x,b.y,b.radius,0,Math.PI*2);ctx.fill();}
 for(const b of s.blocks){ctx.fillStyle='#b7476d';ctx.fillRect(b.x,b.y,b.w,b.h);ctx.fillStyle='white';ctx.font='20px sans-serif';ctx.textAlign='center';ctx.fillText(String(b.hp),b.x+b.w/2,b.y+25);}
 status.textContent=`Points: ${s.points} · Damage: ${s.damage} · Bullet speed: ${s.bulletSpeed} · Reload: ${s.reload.toFixed(2)}s${s.running?'':' · Game over'}`;}
function loop(t){if(last)game.update(Math.min((t-last)/1000,.05),input);last=t;render();requestAnimationFrame(loop);}
for(const name of ['left','right','fire']){const el=document.getElementById(name);
 el.addEventListener('pointerdown',e=>{e.preventDefault();input[name]=true;el.setPointerCapture(e.pointerId);});
 for(const event of ['pointerup','pointercancel','lostpointercapture'])el.addEventListener(event,()=>{input[name]=false;});}
const keys={ArrowLeft:'left',KeyA:'left',ArrowRight:'right',KeyD:'right',Space:'fire'};
window.addEventListener('keydown',e=>{if(keys[e.code]){e.preventDefault();input[keys[e.code]]=true;}});
window.addEventListener('keyup',e=>{if(keys[e.code]){e.preventDefault();input[keys[e.code]]=false;}});
window.addEventListener('blur',()=>{input={left:false,right:false,fire:false};});
for(const kind of ['damage','speed','reload'])document.getElementById(kind).addEventListener('click',()=>{game.upgrade(kind);render();});
document.getElementById('restart').addEventListener('click',()=>{game=createNumberedBlockGame();input={left:false,right:false,fire:false};render();});
render();requestAnimationFrame(loop);
'''


def build(workspace: Path) -> RunResult:
    result = RunResult(ok=False, stage='validate', trace=['numbered_block_shooter_prototype'])
    try:
        js = reviewed_code() + '\n' + JS
        syntax = validate(js, 'javascript')
        if syntax.status != 'passed':
            raise ValueError('JavaScript syntax could not be verified: ' + str(syntax))
        workspace.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix='numbered-shooter-', dir=str(workspace)))
        for name, text in {'index.html': HTML, 'style.css': CSS, 'game.js': js}.items():
            (path / name).write_text(text, encoding='utf-8')
        result.project = SimpleNamespace(order=[SKILL])
        result.path, result.ok, result.stage = path, True, 'assembled'
        result.trace.extend(['pinned bullet skill verified', 'javascript syntax passed', 'this build not browser tested'])
        result.message = ('Built the fixed numbered-block shooter prototype with a pinned bullet skill and adapter code. '
                          'Shoot falling numbered blocks and spend earned points on damage, bullet speed, and reload upgrades. '
                          'This specific build was not browser-tested; it is not a general custom-game builder.')
    except (ValueError, OSError, UnicodeError) as exc:
        result.problems.append(str(exc)); result.message = 'Could not assemble the prototype: ' + str(exc)
    return result
