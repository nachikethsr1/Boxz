"""A fixed endless-runner template assembled from explicitly reviewed skills."""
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
    'ease_out_quad': '94e13a318255956b3178cbbc539e26764ac7383b27dbe6683c2e19a3a1497bf2',
    'create_weighted_picker': 'e5f7964da09bce166175da0e4ff85c306f2ca43bdd591eded69ddf09cc67c5ef',
    'create_sprite_animator': '8939d48fb46dd681a94ef7d0c6c68c6d41878addc2151c3dfb9d92f2758df455',
    'set_pixel_art_smoothing': '83c11256b324001a29832898140e3eb66af0473d27b019d024e5ea6cc69647b3',
    'smoothstep': '499180178e3af4f5f00312f3ab0ee6b8eedd8b9d715d4999ea02a10d482fc3b2',
    'draw_parallax_layer': 'ace8bad59512d9b9917b78758280a633f4b461d71241baf0c9c3e29a68f8db5e',
    'wrap_world_coord': '4a845a3f0786cb451dd79c4fb117b95b9f289c03a6120d3b9ca68b48ed866026',
}
NEW_REVIEWED = {
    'CSS Animations and Mobile UI Skill Library.txt': {
        'create_dom_hud_badge': 'f6970c0b5b2e28d87e4cd72fe66121b64ba4c7ea4df423cba808f15673aee41d',
        'trigger_css_anim_once': '0bdf09bf0ee7fadc816df66261947d61fbd3aab951e3233313f7b5d2b98e7eee',
    },
    '2D Physics and Collision Skill Library.txt': {
        'circle_vs_rect': 'b26b21e769b3f0251dc7dbb9e17240778ce6a7b42fd759997e2610b2e990a2be',
        'aabb_overlap': 'e742cc3cd9dcb95b7c1c520d824dbec42d1dd3e1de4a5f49a20931594aabe520',
        'integrate_motion': 'c38fa6aa6d15397183a400b1318d56fcabf428f9dbcc04a5826fb0e185fe5d09',
        'resolve_platform_landing': 'c125162ca55d78c2a3a8ce959cd522de15ffb8c1d56f5e7f61920acbbdcefd08',
    },
    'Game Loops and Rendering Skill Library.txt': {
        'create_fixed_timestep': 'aaf8293a0460a2bce9b4a0d377ed12efa86cd3f5fc0834e9b562eb334d41cffe',
        'create_raf_loop': '21fc8468a2f12bdef404fc37720ca345aecf3688c9bbd5dd0bc8ed1ea896721f',
        'draw_parallax_band': '84a1ca336ffd3482d50ca66e57e5479c9cf51da2d82f3c7b6c5de158fd318cfe',
    },
    'Game Feel and Polish Skill Library.txt': {
        'create_screen_shake': '2dfb58ade5f0394cb8e1005cf156e098d1c27fb1d0c8db15c14b2c21a18287d8',
        'ease_out_back': '5352615256cbcbbc23c59db46ea5a956fe7aad220dbb6163fce254677ccb0dcd',
        'play_sfx_tone': '2861ed54b8b8bf016b8342578070aa8915d421b7a846bbadef0c86c264bcba1e',
        'create_floating_text': 'c29fd7993d641e0c996a3ee973e3970bada6bcdf6840cc2b53a1ab190a359ce7',
        'create_coyote_time': '7e7173c3b041e3160687f512f0caff196b4359700e2fff1a34b56b001d1589fc',
        'create_input_buffer': 'd82607c2ce3e7f6ea4749ad1965a0b907a882316d2343dbf71bdf89e1ed9d377',
        'create_squash_spring': 'f8a0e73b0f3acfcd8126741c6361f17280dc5d0d10043d6f0bd1342a65120b8f',
    },
    'Game Architecture Skill Library.txt': {
        'clone_config': '7dacea558a7b68ccc52501a2c5c5c14018ead555aa2851b350d39216e970c00c',
        'create_entity_manager': '0ca07eedd5b621004b45cfc4d0620b9a459ab4f9e35aa6d7a7c57f1823db92c7',
        'create_event_emitter': '1f57fe0fee6287922572f15f2efba8561c5bb35652c363566ca1d115170569d1',
        'create_fsm': '3974b044a22eba548aa5325dc71181662c973d48d5bf90ad0f847976db4c31de',
        'create_id_generator': '87fa0e98c3314a9afa55e32b165efcf18d566afc4392624f75a8a66a75478505',
        'create_score_state': '1d4b04311a59bcfb42c29283780d6252177144b733d18f54ed8a2977d9901527',
        'create_storage_slot': '19f69eb8a9b90daa6c7b417baccc3ab34f3be1c303674e6622e3767a4593772d',
    },
    'HTML and Canvas 2D Skill Library.txt': {
        'draw_circle': '3c42f46122cdf11be071e4726a02301fa1234d031f3af5d7cf4cc15dcd3863cb',
        'draw_line': 'e09c9002b17699b2e76a115ba9652a2e9dda141273bfce0dc0eca0c908b25c59',
        'draw_progress_bar': 'e4942e678991520b6801cd6fc80ad8dffbd1733ec2af9df5500c5b9b750aca3d',
        'draw_round_rect': 'ac82ac9d069e2239e55f7cf6cf8f4d6bf7bd8cd8f3809aa2e989224a665adc19',
        'draw_text_outlined': '7af3e7d6c2ab2084149bade0218a7faed89b11beabb407b1101477d551f191f4',
        'clear_canvas': '8b8e78b376c6d35eaf0894e516e4846eb3b509796be5a23dccf60b0d635cff5b',
        'create_offscreen_canvas': '77987eb7bd92bd9d97d1755d94bd7fb191cb650faff874dcb7d168ec65367f71',
    },
    'JS Fundamentals and Math Skill Library.txt': {
        'distance_between': '30dc84bdc2d9739f5cc04e78b9bc515dac4d8363d1ac0e1413f9025b5d0912af',
        'vec2_add_sub': '95bc12a39d0f94304afddad654497cf93fdabd9bd294ec9c29a3344b75dbea1b',
        'vec2_normalize': 'e88a390e74035ff7b29e67d3c913bed7bb7f8cfe94b0f1432d36aa506d8d8b45',
        'clamp_value': 'e2af86aa064626a9eb89017a74c28a03101ae066ed2f741c610c7b1757fabd19',
        'lerp_value': '36a122c8a67f706271a2315d717ac27fcdbeb19a4124a9c580b0e23c580759a5',
        'safe_number': '3ff900090a6844983beddc82de4bf297899dc0a80b17a5379659492056f9c9bd',
        'create_timer': '0299e6402c910bd6ac82b98d723d852ba1aa0165e8ad95db9251313614a84bb4',
        'random_range': 'bfa4dc278c92c5076c20151f092dd80a2df36771f3dae8dcd19cdd808f2004e1',
    },
    'Mobile Controls and Touch Skill Library.txt': {
        'create_action_touch_btn': 'ae86092fb704231fe35e382a0954af469cb1dc01e38b889b4d9a29d409196977',
        'trigger_haptic_tap': '47a565f0d095dfdb2aea5b26d2ac305c92d26bf535756d90511e012660fc6be9',
    },
    'Performance Optimization Skill Library.txt': {
        'cull_offscreen_list': '218665a19a4ada49bd4478f1b10df732bb2d13be3dbdcbdda3a51a2b56cd0f50',
        'batch_fill_rects': '3327868b2f39808ed42326dd59c95576e872f11e0e0a10d034e31b43d2f7fc2d',
        'create_object_pool': 'ea332f63f42e356442ca32d0d972267d09401a4ac733c1627ed7e409a7e0ece4',
        'compact_dead_items': '2ca5e182e3042dcf9c33e03fe29306597e5b84d0920d0cec7731d88cd1655459',
    },
}

NEW_STYLE_REVIEWED = {'CSS Animations and Mobile UI Skill Library.txt': {
    'css_mobile_fullscreen_lock': '28ad2c0374d43414f4485ea15850192531825b0743b62c3951dd64fcecb20e24',
    'css_safe_area_hud': '652c14a7a07c5bde219c38e13ecf24a0532fb53dce3936947aebc7b02969b5f4',
    'css_keyframe_pop_in': '71b6f51bb3395de4b662cd842b19bff935cc5a5dd567b70a2e35a824d09a973a',
    'css_keyframe_pulse': 'b72c2feb64c163879db6c099d4fb8a33ef673f293d6086c9186ef6183d5c6621',
    'css_keyframe_shake': '9b185d5459479b47c64a2fad693cce0fd0ff9f1306cde65df89f77e17fc1cfc5',
}}


def matches(message: str) -> bool:
    text = re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$', '', message, flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+(?:(?:me|us)\s+)?(?:(?:a|an)\s+)?(?:simple\s+|basic\s+)?endless[ -]runner(?:\s+game)?[.!?]*\s*', text, re.I))


def is_runner_build_request(message: str) -> bool:
    return bool(re.search(r'\b(?:make|build|create)\b', message, re.I) and re.search(r'\bendless[ -]runner\b', message, re.I))


def _resolve(registry, pins, source):
    resolved = registry.resolve_dependencies(pins)
    if not resolved['ok'] or resolved['order'] != list(pins):
        raise ValueError(f'{source} dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in pins.items():
        skill = registry.get_skill(sid)
        code = skill.fields.get('IMPLEMENTATION', '')
        if not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest() != expected:
            raise ValueError(f'{sid} changed; review required')
        if sid == 'distance_between':
            code = 'const pointDistance = (() => {\n' + code + '\nreturn distance;\n})();'
        parts.append(f'// Reviewed source: {source} / {sid}\n{code}')
    return '\n\n'.join(parts)


def reviewed_style_code(registry=None):
    filename = 'CSS Animations and Mobile UI Skill Library.txt'
    source = registry or TextRegistry.load([LIBRARIES_DIR / filename])
    pins = NEW_STYLE_REVIEWED[filename]
    resolved = source.resolve_dependencies(pins)
    if not resolved['ok'] or resolved['order'] != list(pins):
        raise ValueError('Runner style dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in pins.items():
        skill = source.get_skill(sid); code = skill.fields.get('IMPLEMENTATION', '')
        if not skill.fields.get('LANGUAGE', '').lower().startswith('css') or hashlib.sha256(code.encode()).hexdigest() != expected:
            raise ValueError(f'{sid} changed; review required')
        parts.append(code)
    return '\n'.join(parts)


def reviewed_code(registry=None, registries=None):
    reviewed_style_code()
    parts = [_resolve(registry or TextRegistry.load(), REVIEWED, 'older library')]
    for filename, pins in NEW_REVIEWED.items():
        source = registries[filename] if registries is not None else TextRegistry.load([LIBRARIES_DIR / filename])
        parts.append(_resolve(source, pins, filename))
    return '\n\n'.join(parts)


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Endless Runner</title><link rel="stylesheet" href="style.css"></head><body><main id="game-shell" class="boxz-fullscreen"><h1>Endless Runner</h1><p>Jump over obstacles and collect coins; nearby coins are attracted to you. Press Space, ↑, W or the Jump button. Press R to restart.</p><canvas id="game" width="720" height="360" aria-label="Endless runner game"></canvas><div class="hud-layer"><div class="hud-interactive"><p id="status" aria-live="polite">Ready</p><div id="hud" aria-label="Current score"></div></div><div id="runner-actions" class="hud-interactive"><label>Difficulty (on restart) <select id="difficulty"><option value="easy">Easy</option><option value="normal" selected>Normal</option><option value="hard">Hard</option></select></label> <button id="restart">Restart</button> <button id="sound" aria-pressed="false">Sound: off</button> <button id="haptics" aria-pressed="false">Vibration: off</button> <button id="fullscreen" aria-pressed="false">Fullscreen</button></div></div></main><script src="game.js"></script></body></html>'''
CSS = '''*{box-sizing:border-box}body{font:16px system-ui;background:#172033;color:#f8fafc;margin:0}main{max-width:760px;margin:auto;padding:1rem}canvas{width:100%;height:auto;display:block;border-radius:8px;background:#93c5fd}button{font:inherit;padding:.75rem 1.25rem;touch-action:manipulation;cursor:pointer}'''
JS = r'''
const canvas=document.getElementById('game'),ctx=canvas.getContext('2d');
const statusEl=document.getElementById('status'),soundButton=document.getElementById('sound');
const actionParent=document.getElementById('runner-actions');
const jumpAction=createTouchActionButton(actionParent,'Jump',{id:'jump',inline:true,onPress:()=>jump()});
const jumpButton=jumpAction.element;actionParent.prepend(jumpButton);
const gameShell=document.getElementById('game-shell'),fullscreenButton=document.getElementById('fullscreen'),hapticsButton=document.getElementById('haptics'),difficultyEl=document.getElementById('difficulty');
const defaults={initialSpeed:220,maxSpeed:300,firstDelay:1.4,minDelay:1.1,maxDelay:1.6};
const presets={easy:{initialSpeed:185,maxSpeed:255,firstDelay:1.7,minDelay:1.4,maxDelay:1.9},normal:{},hard:{initialSpeed:250,maxSpeed:330,firstDelay:1.2,minDelay:.95,maxDelay:1.35}};
let config,rewardShake;
let hapticsEnabled=false;
let soundEnabled=false,synth=null;
function playSfx(settings){if(soundEnabled&&synth)synth.play(settings);}
const W=canvas.width,H=canvas.height,ground=300;
const scoreBadge=createHudBadge(document.getElementById('hud'),'Score',0);let shownScore=-1;
const reducedMotion=window.matchMedia?.('(prefers-reduced-motion: reduce)').matches===true;
setCrispPixelArt(ctx);
const {canvas:skyline,ctx:skyctx}=createOffscreen(240,100);
const buildings=[];for(let x=0;x<240;x+=40)buildings.push({x,y:40+(x%80?15:0),width:30,height:60,color:'#94a3b8'});
drawRectBatch(skyctx,buildings);
const {canvas:hills,ctx:hillctx}=createOffscreen(240,90);hillctx.fillStyle='#86efac';hillctx.beginPath();hillctx.moveTo(0,90);hillctx.lineTo(60,35);hillctx.lineTo(120,90);hillctx.lineTo(180,20);hillctx.lineTo(240,90);hillctx.fill();
const bestSlot=createStorageSlot('boxz-endless-runner-best',{best:0});
let best=Math.max(0,safeNumber(bestSlot.load().best));
const ids=createIdGen(),score=createGameState(),coyote=createCoyoteTime(.1),buffer=createInputBuffer(.12),squash=createSquashSpring(),spawnTimer=createTimer(1.4);
const runnerAnim=createSpriteAnimator({run:{row:0,frames:4,fps:8,loop:true}});
const obstaclePool=createPool(()=>({}), (obj,data)=>Object.assign(obj,data),8);
const obstacles=[],coinEntities=createEntityManager(),coins=coinEntities.list(),passedObstacles=new Set();
const events=createEventEmitter();let floating=createFloatingText();
events.on('coin',coin=>{score.addScore(25);playSfx({from:600,to:900,dur:.08,vol:.04});if(!reducedMotion){rewardShake.add(1);floating.spawn(coin.x,coin.y,'+25','#facc15');}});
events.on('obstaclePassed',()=>score.addScore(10));
function makeCoin(x,y){return {x,y,radius:10,age:0,dead:false,
 update(dt){
  this.age+=dt;this.x-=speed*dt;
  const center={x:player.x+player.width/2,y:player.y+player.height/2};
  if(pointDistance(this,center)<70){
   const dir=vecNormalize(vecSub(center,this)),next=vecAdd(this,{x:dir.x*90*dt,y:dir.y*90*dt});
   this.x=next.x;this.y=next.y;
  }
  if(this.x+this.radius<0)this.dead=true;
  else if(circleRectOverlap(this,player)){this.dead=true;events.emit('coin',this);}
 },
 draw(c){const scale=reducedMotion?1:easeOutBack(Math.min(1,this.age/.2));drawCircle(c,this.x,this.y,this.radius*scale,'#facc15','#a16207');}
};}
let player,distance=0,speed=220,previousGround=true;
const machine=createFSM({
  ready:{enter(){statusEl.textContent='Ready — jump to start.';canvas.classList.remove('anim-shake');if(!reducedMotion)replayCssAnim(jumpButton,'anim-pulse');}},
  playing:{enter(){statusEl.textContent='Running';jumpButton.classList.remove('anim-pulse');}},
  over:{enter(){statusEl.textContent=`Game over. Score ${Math.floor(score.get().score)}. Best ${best}. Restart to play again.`;if(!reducedMotion){replayCssAnim(statusEl,'anim-pop-in');replayCssAnim(canvas,'anim-shake');}}}
},'ready');
function clearObstacles(){for(const item of obstacles)obstaclePool.release(item);obstacles.length=0;}
function reset(){clearObstacles();passedObstacles.clear();coinEntities.clear();floating=createFloatingText();rewardShake=createShake();config=mergeConfig(defaults,presets[difficultyEl.value]||{});ids.reset();score.reset();distance=0;speed=config.initialSpeed;
 player={x:100,y:ground-36,width:28,height:36,vx:0,vy:0,onGround:true};
 coyote.consume();buffer.consume();squash.pop(1,1);spawnTimer.reset(config.firstDelay);previousGround=true;machine.set('ready');}
function jump(){if(machine.current()==='over')return;if(machine.current()==='ready')machine.set('playing');buffer.press();if(hapticsEnabled)hapticTap(12);}
function restart(){reset();}
function chooseObstacle(random=Math.random){
 const type=pickWeighted([{item:'standard',weight:3},{item:'wide',weight:1}],random);
 return type==='wide'?{type,width:42,height:randInt(24,34)}:{type,width:26,height:randInt(24,52)};
}
function update(dt){
 jumpAction.endFrame();
 if(!reducedMotion){squash.update(dt);floating.update(dt);rewardShake.update(dt);}
 if(machine.current()!=='playing')return;
 if(!reducedMotion&&player.onGround)runnerAnim.update(dt);
 coyote.update(player.onGround,dt);
 if(buffer.active() && coyote.ready()){player.vy=-560;player.onGround=false;coyote.consume();buffer.consume();playSfx({from:320,to:500,dur:.08,vol:.04});if(!reducedMotion)squash.pop(.8,1.2);}
 buffer.update(dt);
 const prevBottom=player.y+player.height;
 player.onGround=false;integrateMotion(player,dt,1500);
 landOnOneWay(player,prevBottom,{x:0,y:ground,width:W});
 if(player.onGround&&!previousGround&&!reducedMotion)squash.pop(1.2,.8);
 previousGround=player.onGround;
 distance+=speed*dt;speed=lerp(config.initialSpeed,config.maxSpeed,smoothstep(0,5000,distance));
 score.addScore(speed*dt/10);
 if(spawnTimer.update(dt)){
   const shape=chooseObstacle();
   obstacles.push(obstaclePool.get({id:ids.next(),x:W+20,y:ground-shape.height,...shape,alive:true}));
   coinEntities.add(makeCoin(W+180,ground-70));
   spawnTimer.reset(randFloat(config.minDelay,config.maxDelay));
 }
 for(const obstacle of obstacles){obstacle.x-=speed*dt;
   if(obstacle.x+obstacle.width<player.x && !passedObstacles.has(obstacle.id)){passedObstacles.add(obstacle.id);events.emit('obstaclePassed',obstacle);}
   if(obstacle.x+obstacle.width<0){obstacle.alive=false;passedObstacles.delete(obstacle.id);obstaclePool.release(obstacle);}
   else if(aabbOverlap(player,obstacle)){const points=Math.floor(score.get().score);if(points>best){best=points;bestSlot.save({best});}machine.set('over');break;}}
 compactAlive(obstacles,item=>item.alive);
 if(machine.current()!=='playing')return;
 coinEntities.update(dt);
}
function warningOpacity(){
 if(machine.current()!=='playing')return 0;
 let nearest=Infinity;const front=player.x+player.width;
 for(const obstacle of obstacles)if(obstacle.alive && obstacle.x>=front)nearest=Math.min(nearest,obstacle.x-front);
 if(nearest>=180)return 0;
 return reducedMotion?1:easeOutQuad(clamp(1-nearest/180,0,1));
}
function render(){
 const points=Math.floor(score.get().score);if(points!==shownScore){scoreBadge.set(points);shownScore=points;}
 clearCanvas(ctx,W,H,'#bfdbfe');ctx.save();const shakeOffset=reducedMotion?{x:0,y:0}:rewardShake.offset();ctx.translate(shakeOffset.x,shakeOffset.y);
 drawParallaxBand(ctx,skyline,distance,.2,W,ground-100,100);
 drawParallaxLayer(ctx,hills,distance,.4,ground-90,240,W);
 ctx.fillStyle='#166534';ctx.fillRect(0,ground,W,H-ground);drawLine(ctx,0,ground,W,ground,'#14532d',3);
 const mark=wrapCoord(-distance,40);ctx.fillStyle='#4ade80';for(let x=mark-40;x<W;x+=40)ctx.fillRect(x,ground+14,20,4);
 for(const o of cullToView(obstacles,{x:0,y:0,viewW:W,viewH:H})){drawRoundRect(ctx,o.x,o.y,o.width,o.height,4,'#b91c1c');}
 coinEntities.draw(ctx);
 if(!reducedMotion)floating.draw(ctx);
 const scale=reducedMotion?{scaleX:1,scaleY:1}:squash.scale();ctx.save();ctx.translate(player.x+player.width/2,player.y+player.height);ctx.scale(scale.scaleX,scale.scaleY);ctx.fillStyle='#1d4ed8';ctx.fillRect(-player.width/2,-player.height,player.width,player.height);drawCircle(ctx,6,-player.height+10,3,'#fff');
 const leg=(reducedMotion||!player.onGround)?0:(runnerAnim.frame().col%2?3:-3);ctx.fillStyle='#172554';ctx.fillRect(-10,-5,7+leg,5);ctx.fillRect(3,-5,7-leg,5);ctx.restore();ctx.restore();
 drawTextOutlined(ctx,`Score ${Math.floor(score.get().score)}  Best ${best}`,12,12);
 const warning=warningOpacity();if(warning>0){ctx.save();ctx.globalAlpha=warning;drawTextOutlined(ctx,'OBSTACLE',W/2-46,12,{size:14});ctx.restore();}
 drawTextOutlined(ctx,'Speed',W-150,12,{size:14});drawBar(ctx,W-150,32,130,8,clamp((speed-config.initialSpeed)/(config.maxSpeed-config.initialSpeed),0,1),'#38bdf8');
}
const fixed=createFixedTimestep(),loop=createGameLoop(dt=>{fixed.step(dt,update);},render);
if(typeof navigator==='undefined'||typeof navigator.vibrate!=='function'){hapticsButton.disabled=true;hapticsButton.textContent='Vibration unavailable';}
hapticsButton.addEventListener('click',()=>{hapticsEnabled=!hapticsEnabled;hapticsButton.setAttribute('aria-pressed',String(hapticsEnabled));hapticsButton.textContent=hapticsEnabled?'Vibration: on':'Vibration: off';});
if(typeof gameShell.requestFullscreen!=='function'||document.fullscreenEnabled===false){fullscreenButton.disabled=true;fullscreenButton.textContent='Fullscreen unavailable';}
fullscreenButton.addEventListener('click',async()=>{
 try{if(document.fullscreenElement===gameShell)await document.exitFullscreen();else await gameShell.requestFullscreen();}
 catch(_){fullscreenButton.textContent='Fullscreen unavailable';}
});
document.addEventListener('fullscreenchange',()=>{
 const active=document.fullscreenElement===gameShell;
 fullscreenButton.textContent=active?'Exit fullscreen':'Fullscreen';fullscreenButton.setAttribute('aria-pressed',String(active));
});
soundButton.addEventListener('click',()=>{
 if(soundEnabled){soundEnabled=false;soundButton.textContent='Sound: off';soundButton.setAttribute('aria-pressed','false');return;}
 if(!synth)synth=createSfxSynth();
 if(!synth.available()){soundButton.textContent='Sound unavailable';return;}
 synth.unlock();soundEnabled=true;soundButton.textContent='Sound: on';soundButton.setAttribute('aria-pressed','true');
});
document.getElementById('restart').addEventListener('click',restart);
document.addEventListener('keydown',event=>{if(['SELECT','INPUT','TEXTAREA'].includes(event.target?.tagName))return;if(event.target?.tagName==='BUTTON' && event.code==='Space')return;if(['Space','ArrowUp','KeyW','KeyR'].includes(event.code)){event.preventDefault();if(event.repeat)return;if(event.code==='KeyR')restart();else jump();}});
reset();loop.start();
'''



def build(workspace: Path) -> RunResult:
    result = RunResult(ok=False, stage='validate', trace=['reviewed_endless_runner_adapter'])
    try:
        js = reviewed_code() + '\n' + JS
        syntax = validate(js, 'javascript')
        if syntax.status != 'passed':
            raise ValueError('JavaScript syntax could not be verified: ' + str(syntax))
        workspace.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix='runner-', dir=str(workspace)))
        for filename, content in {'index.html': HTML, 'style.css': CSS + '\n' + reviewed_style_code() + '\n.anim-pulse{animation-iteration-count:2}@media (prefers-reduced-motion: reduce){.anim-pop-in,.anim-pulse,.anim-shake{animation:none}}', 'game.js': js}.items():
            (path / filename).write_text(content, encoding='utf-8')
        result.project = SimpleNamespace(order=list(REVIEWED))
        result.path, result.ok, result.stage = path, True, 'assembled'
        result.trace.extend(['resolved reviewed dependencies', 'javascript syntax passed', 'behaviour not verified for this build', 'real browser not tested'])
        result.message = ('Built a basic endless runner from reviewed skills. Jump over obstacles, collect coins and beat your best score. '
                          'JavaScript syntax passed; this build was not behaviour-tested or tested in a real browser.')
    except (ValueError, OSError, UnicodeError) as exc:
        result.problems.append(str(exc)); result.message = 'Could not assemble the runner: ' + str(exc)
    return result
