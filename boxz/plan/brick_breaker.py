"""Reviewed brick-breaker plan; only hash-pinned text skills are assembled."""
from __future__ import annotations
import hashlib
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from ..coding.engine import validate
from ..skills.text_registry import LIBRARIES_DIR, TextRegistry
from .orchestrator import RunResult

REVIEWED={
    'aabb_mtv': 'fac96e8fdfa732eb7a0875b0a10cdbe3916f811a17cd39b87884ee6baa9297ec',
    'integrate_velocity_drag': '4b60af288a21761cd176c541a613da5239586bb0248761de1d3348860e14a115',
    'line_segment_intersect': '2c020fbc75eff422de3915458c1bb22b5be0308183d5a501032c1ce6d511d199',
    'raycast_aabb': '423b72cba34d975421222badf7d6e9d429125646566a79c45a7bc5e2e518a404',
    'reflect_velocity': 'c0c504057dc8f40d20a664dfe11131fbad7412050de88318129770984addfcab',
    'apply_ball_spin_magnus': '04e30af5e581181ce66df652ee043fcdbc009f3aa435dc8910294f3afbf03fea',
    'check_goal_scored': '6842672c66cd4d7c8af103e3fc7d054e80733778582e404687b1456167f494ea',
    'compute_paddle_deflection': '0b06e3fab6ffc9bb56a6006f5a90b2cad1d97f9009928ade5e7a92e8a13fe33a',
    'create_spatial_grid_broadphase': 'd768bf6e43bf87030c4945465038c7ec2fd87576e8c7229a0d8d9b10599efa81',
    'vec2_create': '01c7af9015a86cdde56863f4edae2aae6685262990d6fdd1709d280f77f23d56',
    'vec2_length': '65ef689daa9d5e83691aa172a3b89dc0287d51a084d75ff7af012968a8db089c',
    'vec2_normalize': 'd4b649c9bca0457d4cb0507637ecc25d7d238636898b7eef967cec289b4e2088',
    'create_fixed_timestep_loop': '2742998d6dfbebcc3fa5fc00f9113f5846ad6e487d15755763ab9963faae2df3',
    'create_input_mapper': '678d0ffc70263c4ad4fe1fff5eb29b889bdd15c4b0dc9b8455ef37f73564e757',
    'draw_outlined_rect': '06c2985d32bf9596e5f6a154ae5b7d54daed9484bf755d290107bf2669e6b621',
    'create_floating_popups': '80b3b9b14a1e1bb861f4b94f6f7e1c08ef48445c661edc1ae8d5ac656e49cd93',
    'create_score_ticker': '1cc09685f3feb41475de7b5f6a4483e9cecbb5f2c384444dab8a2de939a2fc7c',
}


# Separate source-specific registry avoids replacing existing colliding IDs.
NEW_REVIEWED = {
    'Mobile Controls and Touch Skill Library.txt': {
        'create_pointer_tracker': '039ed3be46958037ade794751a462fd08889c49dc991cc1caaba435671cc5a3d',
        'prevent_context_menu': '737d342cf1dfa199a550a85bf25b9d241655c69584174e04d54a0123976fb778',
    },
    'Game Architecture Skill Library.txt': {
        'create_score_state': '1d4b04311a59bcfb42c29283780d6252177144b733d18f54ed8a2977d9901527',
        'create_storage_slot': '19f69eb8a9b90daa6c7b417baccc3ab34f3be1c303674e6622e3767a4593772d',
        'create_action_registry': '0d57ae9a6f14b493f4f537ac4ecc15b2ba7868d9b8ed6641631dd778e2a9401d',
        'create_pause_toggle': '72180c8a8f07f743b6aff54c46ca0fbcad22b69a0b06e6f92fb7e2023a48e9c2',
    },
    'Game Loops and Rendering Skill Library.txt': {
        'create_sprite_animator': 'fc69847f7a00816064252bfd86a83c98a9a0744ae9dc75d8f29a0ae876bc3b82',
        'draw_sprite_frame': '9e6cadf5fd22512e08ac1d01375ac093b2b3bc8f54d3366ede42be4d2bf5af00',
    },
    'Game Feel and Polish Skill Library.txt': {
        'create_hitstop': 'b7dc4a05ad335cefbb19a42a34131199d3eacd311190b82d9f2007cbf49daf9b',
        'create_squash_spring': 'f8a0e73b0f3acfcd8126741c6361f17280dc5d0d10043d6f0bd1342a65120b8f',
        'create_hit_flash': 'd981763409a0177d4bed3a6831af3f82d290a6c52de2fa85b825b96616554579',
        'create_particle_burst': 'ecbb7496bfd1814b7d0161787e23d64ff5ce61390cfeca0e99ff2cb15b20b140',
    },
}

def reviewed_new_code(registries=None):
    parts = []
    for filename, pins in NEW_REVIEWED.items():
        registry = registries[filename] if registries is not None else TextRegistry.load([LIBRARIES_DIR / filename])
        resolved = registry.resolve_dependencies(pins)
        if not resolved['ok'] or resolved['order'] != list(pins):
            raise ValueError(f'{filename} dependencies changed or are unresolved; review required')
        for sid, expected in pins.items():
            skill = registry.get_skill(sid)
            code = skill.fields.get('IMPLEMENTATION', '')
            if not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest() != expected:
                raise ValueError(f'{sid} changed; review required')
            parts.append('// Reviewed source: ' + filename + ' / ' + sid + '\n' + code)
    return '\n\n'.join(parts)


NEW_STYLE_REVIEWED = {'CSS Animations and Mobile UI Skill Library.txt': {
    'css_button_press_feedback': 'caf256c16c1f7cf66fc485855499eb74fb5dec75301abb17674c8babb220b758',
}}

def reviewed_new_style(registry=None):
    filename = 'CSS Animations and Mobile UI Skill Library.txt'
    registry = registry or TextRegistry.load([LIBRARIES_DIR / filename])
    pins = NEW_STYLE_REVIEWED[filename]
    resolved = registry.resolve_dependencies(pins)
    if not resolved['ok'] or resolved['order'] != list(pins):
        raise ValueError('Button style dependencies changed or are unresolved; review required')
    skill = registry.get_skill('css_button_press_feedback')
    code = skill.fields.get('IMPLEMENTATION', '')
    if skill.fields.get('LANGUAGE', '').lower() != 'css' or hashlib.sha256(code.encode()).hexdigest() != pins[skill.id]:
        raise ValueError('css_button_press_feedback changed; review required')
    return code


def matches(message:str)->bool:
    text=re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$','',message,flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
        r'(?:(?:me|us)\s+)?(?:(?:a|an)\s+)?(?:simple\s+|basic\s+)?'
        r'(?:brick[ -]breaker|breakout)(?:\s+game)?[.!?]*\s*',text,re.I))


def is_request(message:str)->bool:
    return bool(re.search(r'\b(?:make|build|create)\b',message,re.I) and re.search(r'\b(?:brick[ -]breaker|breakout)\b',message,re.I))


def reviewed_code(registry:TextRegistry|None=None)->tuple[list[str],str]:
    registry=registry or TextRegistry.load();resolved=registry.resolve_dependencies(REVIEWED)
    if not resolved['ok'] or resolved['order']!=list(REVIEWED):raise ValueError('Brick-breaker dependencies changed or are unresolved; review required')
    parts=[]
    for sid,expected in REVIEWED.items():
        skill=registry.get_skill(sid);code=skill.fields.get('IMPLEMENTATION','')
        if not skill.fields.get('LANGUAGE','').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest()!=expected:raise ValueError(f'{sid} changed; review required')
        parts.append('// Original text skill: '+sid+'\n'+code)
    reviewed_new_style()  # A bad style pin invalidates the complete plan.
    return list(REVIEWED),'\n\n'.join(parts)+'\n\n'+reviewed_new_code()

HTML='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Brick Breaker</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Brick Breaker</h1><p>Move with arrows or A/D, or drag across the board. Launch with Space or Launch. P pauses, R restarts. Clear every brick.</p><p id="status" aria-live="polite"></p><canvas id="game" width="640" height="480" aria-label="Brick breaker board"></canvas><div id="controls"><button class="game-btn" data-action="left">←</button><button class="game-btn" data-action="launch">Launch</button><button class="game-btn" data-action="right">→</button><button class="game-btn" data-action="pause">Pause / resume</button><button class="game-btn" data-action="restart">Restart</button></div></main><script src="game.js"></script></body></html>'''
CSS='''*{box-sizing:border-box}body{margin:0;background:#0f172a;color:#f1f5f9;font:16px system-ui,sans-serif}main{max-width:680px;margin:auto;padding:1rem}canvas{display:block;max-width:100%;height:auto;border:2px solid #64748b;touch-action:none}button{font:inherit;padding:.65rem;margin:.35rem .3rem 0 0}#status{min-height:1.5em}'''
GLUE=r'''
const canvas=document.getElementById('game'),ctx=canvas.getContext('2d'),status=document.getElementById('status'),controls=document.getElementById('controls');
const input=createInputMapper({left:['ArrowLeft','KeyA'],right:['ArrowRight','KeyD']});
const W=canvas.width,H=canvas.height,R=7;
const reducedMotion=window.matchMedia?.('(prefers-reduced-motion: reduce)').matches===true;
const ballSheet=document.createElement('canvas');ballSheet.width=64;ballSheet.height=16;const ballSheetCtx=ballSheet.getContext('2d');
for(let i=0;i<4;i++){ballSheetCtx.fillStyle='#f8fafc';ballSheetCtx.beginPath();ballSheetCtx.arc(i*16+8,8,7,0,Math.PI*2);ballSheetCtx.fill();ballSheetCtx.fillStyle='#38bdf8';ballSheetCtx.fillRect(i*16+4+i,6,3,3);}
const ballAnim=createSpriteAnimator(4,8);
const bestSlot=createStorageSlot('boxz-brick-breaker-v1',{best:0});
const actions=createActionRegistry(),pointerTracker=createPointerTracker(canvas);
blockContextMenu(canvas);
let paddle,ball,bricks,spatial,popups,ticker,gameState,outcome,launched,pause,particles,hitFlash,hitstop,paddleSpring;
function resetBall(){ballAnim.reset();ball={x:paddle.x+paddle.width/2,y:paddle.y-R-1,vx:100,vy:-260,spin:0};launched=false;}
function rebuildGrid(){spatial.clear();for(const brick of bricks)if(brick.alive)spatial.insertRect(brick);}
function resetGame(){
 paddle={x:270,y:440,width:100,height:14,vx:0};bricks=[];
 for(let r=0;r<4;r++)for(let c=0;c<8;c++)bricks.push({x:28+c*74,y:60+r*27,width:68,height:20,alive:true,color:['#f87171','#fb923c','#facc15','#4ade80'][r]});
 spatial=createSpatialGrid(80);rebuildGrid();popups=createFloatingPopups();ticker=createScoreTicker();
 const stored=bestSlot.load(), best=Number.isSafeInteger(stored.best)&&stored.best>=0?stored.best:0;
 gameState=createGameState(3,best);outcome='playing';pause=createPauseController();particles=createParticles();hitFlash=createHitFlash();hitstop=createHitstop();paddleSpring=createSquashSpring();resetBall();
}
function setPaddle(x){paddle.x=Math.max(0,Math.min(W-paddle.width,x));if(!launched)ball.x=paddle.x+paddle.width/2;}
actions.register('restart',()=>resetGame());
actions.register('pause',()=>{if(outcome==='playing')pause.toggle();});
actions.register('launch',()=>{if(outcome==='playing'&&!pause.isPaused())launched=true;});
actions.register('left',()=>{if(outcome==='playing'&&!pause.isPaused())setPaddle(paddle.x-35);});
actions.register('right',()=>{if(outcome==='playing'&&!pause.isPaused())setPaddle(paddle.x+35);});
function action(name){actions.run(name);}
controls.addEventListener('click',e=>{const btn=e.target.closest('button[data-action]');if(btn&&controls.contains(btn))action(btn.dataset.action);});
function pointer(p){if(outcome!=='playing'||pause.isPaused())return;const rect=canvas.getBoundingClientRect();if(rect.width>0)setPaddle((p.x-rect.left)*W/rect.width-paddle.width/2);}
canvas.addEventListener('pointerdown',e=>{
 const active=pointerTracker.list()[0];if(!active || active.id!==e.pointerId)return;
 pointer(active);try{canvas.setPointerCapture(e.pointerId);}catch(_){}
});
window.addEventListener('keydown',e=>{if(e.target?.tagName==='BUTTON'&&e.code==='Space')return;if(['ArrowLeft','ArrowRight','Space'].includes(e.code))e.preventDefault();if(e.repeat)return;if(e.code==='Space')action('launch');else if(e.code==='KeyR')action('restart');else if(e.code==='KeyP')action('pause');});
function normalAt(x,y,rect){
 const faces=[{d:Math.abs(x-rect.x),x:-1,y:0},{d:Math.abs(x-(rect.x+rect.width)),x:1,y:0},
 {d:Math.abs(y-rect.y),x:0,y:-1},{d:Math.abs(y-(rect.y+rect.height)),x:0,y:1}];
 faces.sort((a,b)=>a.d-b.d);return faces[0];
}
function update(dt){
 if(outcome!=='playing'||pause.isPaused())return;
 dt=Math.max(0,Math.min(dt,.05));if(!reducedMotion&&launched)ballAnim.update(dt);popups.update(dt);ticker.update(dt);particles.update(dt);hitFlash.update(dt);paddleSpring.update(dt);
 if(hitstop.update(dt)){input.endFrame();return;}
 const dir=Number(input.isHeld('right'))-Number(input.isHeld('left'));
 paddle.vx=dir*340;setPaddle(paddle.x+paddle.vx*dt);
 const activePointer=pointerTracker.list()[0];if(activePointer)pointer(activePointer);
 if(!launched){ball.y=paddle.y-R-1;input.endFrame();return;}
 applyBallSpin(ball,.3,dt);
 const old={x:ball.x,y:ball.y};integrateBody(ball,dt,0,0);
 const delta={x:ball.x-old.x,y:ball.y-old.y},distance=Math.hypot(delta.x,delta.y),direction=vec2Normalize(delta);
 // Broad-phase includes the entire swept path, not just the final ball position.
 const area={x:Math.min(old.x,ball.x)-R,y:Math.min(old.y,ball.y)-R,width:Math.abs(delta.x)+2*R,height:Math.abs(delta.y)+2*R};
 let hit=null;
 for(const brick of spatial.queryRect(area)){
  if(!brick.alive)continue;
  const expanded={x:brick.x-R,y:brick.y-R,width:brick.width+2*R,height:brick.height+2*R};
  const overlap=aabbMtv({x:old.x-R,y:old.y-R,width:2*R,height:2*R},brick);
  let candidate;
  if(overlap){const len=Math.hypot(overlap.x,overlap.y);candidate={distance:0,x:old.x+overlap.x,y:old.y+overlap.y,normal:{x:overlap.x/len,y:overlap.y/len}};}
  else {const ray=raycastAabb(old,direction,distance,expanded);if(!ray)continue;candidate={...ray,normal:normalAt(ray.x,ray.y,expanded)};}
  if(ball.vx*candidate.normal.x+ball.vy*candidate.normal.y>=0)continue;
  if(!hit||candidate.distance<hit.distance)hit={...candidate,brick};
 }
 if(hit){
  ball.x=hit.x+hit.normal.x*.1;ball.y=hit.y+hit.normal.y*.1;
  Object.assign(ball,reflectVelocity(ball.vx,ball.vy,hit.normal.x,hit.normal.y,1));
  hit.brick.alive=false;if(!reducedMotion)hitstop.freeze(.035);particles.burst(hit.brick.x+hit.brick.width/2,hit.brick.y+hit.brick.height/2,8,hit.brick.color);
  const oldBest=gameState.get().best;gameState.addScore(100);if(gameState.get().best>oldBest)bestSlot.save({best:gameState.get().best});popups.spawn(hit.brick.x+hit.brick.width/2,hit.brick.y,'+100','#facc15');rebuildGrid();
 }
 if(ball.x<R){ball.x=R;ball.vx=Math.abs(ball.vx);}else if(ball.x>W-R){ball.x=W-R;ball.vx=-Math.abs(ball.vx);}
 if(ball.y<R){ball.y=R;ball.vy=Math.abs(ball.vy);}
 if(ball.vy>0 && old.y+R<=paddle.y && ball.y+R>=paddle.y && ball.x+R>=paddle.x && ball.x-R<=paddle.x+paddle.width){
  if(!reducedMotion)paddleSpring.pop(1.2,.8);ball.y=paddle.y-R;Object.assign(ball,computePaddleBounce(ball.x,paddle.x,paddle.width,Math.max(280,Math.hypot(ball.vx,ball.vy))));
  ball.spin=Math.max(-2,Math.min(2,paddle.vx/340));
 }
 if(checkGoalScored(ball,{x:0,y:H,width:W,height:100,awardTo:'miss'})){
  hitFlash.trigger();if(gameState.loseLife())outcome='lost';else resetBall();
 }
 ticker.setTarget(gameState.get().score);if(bricks.every(b=>!b.alive))outcome='won';input.endFrame();
}
function render(){
 ctx.fillStyle='#111827';ctx.fillRect(0,0,W,H);
 for(const brick of bricks)if(brick.alive)drawStyledBox(ctx,brick.x,brick.y,brick.width,brick.height,brick.color);
 ctx.save();ctx.translate(paddle.x+paddle.width/2,paddle.y+paddle.height/2);const paddleScale=paddleSpring.scale();ctx.scale(paddleScale.scaleX,paddleScale.scaleY);
 drawStyledBox(ctx,-paddle.width/2,-paddle.height/2,paddle.width,paddle.height,hitFlash.on()?'#f8fafc':'#38bdf8');ctx.restore();
 if(!launched){const end=segmentIntersect({x:ball.x,y:ball.y},{x:ball.x+ball.vx*4,y:ball.y+ball.vy*4},{x:0,y:0},{x:W,y:0});
  if(end){ctx.strokeStyle='rgba(255,255,255,.3)';ctx.beginPath();ctx.moveTo(ball.x,ball.y);ctx.lineTo(end.x,end.y);ctx.stroke();}}
 const frame=reducedMotion?0:ballAnim.frameIndex();drawSpriteFrame(ctx,ballSheet,frame*16,0,16,16,ball.x,ball.y,16,16);particles.draw(ctx);popups.draw(ctx);
 status.textContent=`Lives ${gameState.get().lives} · Score ${ticker.value()} · Best ${gameState.get().best} · Bricks ${bricks.filter(b=>b.alive).length}`+(outcome==='won'?' · You win!':outcome==='lost'?' · Game over.':pause.isPaused()?' · Paused.':!launched?' · Launch to play.':'');
}
resetGame();render();const loop=createFixedTimestepLoop(update,render);loop.start();
'''


def build(workspace:Path)->RunResult:
    result=RunResult(ok=False,stage='validate',trace=['reviewed_brick_breaker_adapter'])
    try:
        order,code=reviewed_code();js=code+'\n'+GLUE;syntax=validate(js,'javascript')
        if syntax.status!='passed':raise ValueError('JavaScript syntax could not be verified: '+str(syntax))
        workspace.mkdir(parents=True,exist_ok=True);path=Path(tempfile.mkdtemp(prefix='brick-breaker-',dir=str(workspace)))
        for name,body in {'index.html':HTML,'style.css':CSS+'\n'+reviewed_new_style()+'\n@media (prefers-reduced-motion:reduce){.game-btn{transition:none}}','game.js':js}.items():(path/name).write_text(body,encoding='utf-8')
        result.project=SimpleNamespace(order=order);result.path,result.ok,result.stage=path,True,'assembled'
        result.trace.extend(['resolved reviewed dependencies','javascript syntax passed','behaviour not verified for this build','real browser not tested'])
        result.message=('Built a basic brick-breaker game from reviewed text skills and adapter code. '
                        'Move the paddle and clear the bricks. JavaScript syntax passed; this build '
                        'was not behaviour-tested or tested in a real browser.')
    except (ValueError,OSError,UnicodeError) as exc:
        result.problems.append(str(exc));result.message='Could not assemble brick breaker: '+str(exc)
    return result
