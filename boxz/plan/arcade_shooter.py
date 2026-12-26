"""Pinned single-player arena-shooter plan; not a general-purpose composer."""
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
    'run_test_suite': 'ae0f15d79fa3ee58afd784ae0eae4b44e8c4249892255efe7fad53111937170e',
    'load_image_async': '37386b63c0f89811300884243f59032d22ba9f484f1df641b68b52d81ca8932d',
    'draw_ui_button': '96d41a12dfea1ad3404c8dcb43210ab1947558ceb00dd76b312de3c5f206f9ce',
    'hit_test_button_rect': '92f4de4a91afa6841cd6ce9e9f918c7af05499f779d06910fc6905e1e4e5b1d0',
    'create_encounter_director': '9267d37fe3dde624b89f99732a47341cdd89d26a52d00b98da19913b2be81010',
    'create_ecs_registry': 'ee91b3166202a4a03a7b1f36e3122992885d1763db88184c708e0a9a7a02a63d',
    'create_object_id_map': 'aac3ee47e054ac3bed1b1e1d8322671c020874a2b10d9cfca0ed833f7cb79541',
    'create_budgeted_queue': '776cef7999778c7bbcdce99b58d7083c0e211f9c8832884e9e1ad9a507f81255',
    'steer_avoid_circle_obstacles': 'e9259b470e0bfb195ceef2dc1d7a123586daf59654712991d2d2af46126c75e9',
    'boids_flocking_step': 'd978ad4d3dd44d00c7cdf7d2f02e6a03ee098aedea76d514d556be45140f1506',
    'create_fps_monitor': 'a9cae9bbbb4bfd4eff4ee4b5bd9a866b964177622f7236d76230a96c1d2b4649',
    'throttle_fixed_call': 'f445ced70391be96f18124ef5fa29d136d05e0b20d6565107446ac4c09ed37f3',
    'batch_rects_by_color': 'c704678e191535030d0d84ef377d9f227ea44a175448ef28bfb791defa02b104',
    'create_static_layer_cache': 'b8437f8e4e0d22b9d7f88aa940715cdbee83d2081edae655f8ac1efad192f6d9',
    'circle_circle_resolve': 'ed7151c51d59f9b0ad4f835c0ae32bb4ef7181977507b4dade8d10bab95931cb',
    'spawn_spread_bullets': '6ce40d60db80e9a37fc6ccb2950d6d8aa69bf18e32d32c08658985d1e06d80dc',
    'spawn_radial_burst': 'd3e653a0b5a14183a1ac0565a79a843f87b540c4f5652555078eaf0df577ec75',
    'update_homing_missile': 'cf91339b576ceec740aa5c5028ffcead53d23a2bc51ec9b90244c1b481344b91',
    'create_weapon_fire_control': '463998f21b240df2a0955f84677cec076909088e594c6dc23f762f9f4db67458',
    'check_hit_invulnerability': 'b5a8fecdcfb18a0ffbf25fb5ad892960ef377007d2f3da2f541de7b95d5e2ea4',
    'pick_weighted_entry': '9dc43c7ca1fe48421a34afbbc3af5bc542c45644091af7465557df311d2b3f23',
    'build_wave_schedule': '7739aa5f4543171f92717f8a83f00a40283685464fc4ea36b218f4ce09468e5c',
    'create_wave_spawner': 'f1c7d42fa7c087800be34c9c2486e4dfef33786ec9a7a42120e6121288ededb7',
    'create_combo_multiplier': 'b9b728c7cc700e635c1ef3b4df58be90c100cd0ab545e341d36da617937e755a',
    'create_boss_phase_controller': '3dc2ed9822b70f150f92429e862c7ebedeb182e98f37293d63911d25d158f1ef',
    'create_powerup_timer': '0a365e783354b70c280da8845f10fb8cfb4ab595259af34bc3846580476be4f1',
    'update_screen_wrap': '489b9787bb7ebce019268a03b912483bd0cf0e05dc7bfddc91879c3f149d0221',
    'steering_separation': 'c9544a37844d8f9250b5fcc6354aec4d73c986ebd2c0695679ab882ff2839ae6',
    'steering_seek_arrive': 'b6f49c5023fd1a1a7b4c1ffc2792fcb11e19c98368cb427bfa4f50945eb981a4',
    'point_in_circle': 'e09f36cee257b5a4e461869cab3557a79e6f831833f0dba4e9957ce95ffa1c13',
    'create_touch_button': '8053d152be117f6c46c09fafb77acdb42206ed279f883a64f885f4de9bdc5f53',
    'draw_radial_glow': '649ae4f441cc09cd12b7dfb649bf70972464695ade087594a13fcf86eadae32d',
    'draw_vignette': 'e666d3c2b50a06f74d229c285db0859616cc689a51a64eb9f5a0c69e3a834f2e',
    'create_entity_counter': '0710896e2f20588e013c078b386491ebf87568fbfc08e3c753fd12cce7c91f1d',
    'draw_ring_outline': '493a4e8e147b12017306528d8af056636a5a48fe95dbf173cb249d03854ddc41',
    'create_particle_emitter': 'd241ce4dda49a8839286e6e3f17d248a245e1c64e0cf3f8f9d309c25bd600d0a',
    'draw_screen_flash': '19ba8aaa2d1983f405010e839a36e3b8dfaf6226e174c199af8c4a4c3e56edf5',
    'create_fixed_timestep_loop': '2742998d6dfbebcc3fa5fc00f9113f5846ad6e487d15755763ab9963faae2df3',
    'draw_health_pip_row': '3b527282b5675b0297cff7681555b7920342b3daafa7d9239711dd026613f84d',
    'create_input_mapper': '678d0ffc70263c4ad4fe1fff5eb29b889bdd15c4b0dc9b8455ef37f73564e757',
    'vec2_create': '01c7af9015a86cdde56863f4edae2aae6685262990d6fdd1709d280f77f23d56',
    'vec2_add': 'ff14113908675236c06fac7afc9991241e8cc848adb2f5c414c4ad30beabbcac',
    'vec2_sub': '213b606f6b430bef885c744f074d7fd90b72d2d97a44fc0cd6cad6e34eaeef1d',
    'vec2_scale': 'bd42607ab505ed4cefa5f13109f6f4f8663e476094b58a1f0ade9bf5351a42b9',
    'vec2_distance_sq': '986776035fa2e98ff1d7059d0d6f79437681372c6a1763d78d19e61c348ccbe8',
    'create_object_pool': 'b19a75a441cd5d01b43233f366fee2a1b270eef766f81fd5a5c8b02613de5c5d',
    'clamp_delta_time': '6b781f603c496c2fb647616a3721a038447650d05c79bc75ca90c3fc528d9d72',
    'create_screen_shake': '0af7fe05c7ff5d8a3298280ff6ba9bc43a377ed3008534bdc2780a57d653bdab',
    'create_hitstop_freeze': '34451005014f233ffa2c2118469c51e335508e1973423a08c7131b72a85f3e86',
    'create_squash_stretch': '1db50929ab71cad8622aae3f89ed18fd4141ba4fee6ff41196c72630aeb23152',
    'pulse_sine_value': '89d205012f415711010ae2d7725cfea6d868cf7f94f310d3e7355c2a6683d864',
    'draw_contact_shadow': 'a8ae0870e08bc2cca0cd77c59e21d9488fe4bb51c44307c8ca8ae72e08dbbb5e',
    'create_toast_banner': 'a8540d82af5849f2ab23d5236840ad51b4b2f9ce51b24271fc60e0cc16257726',
    'create_audio_context': '3825d692d3a9dbed541c9e754befbb05c57be9658561ccd416626f4f14ad4787',
    'play_tone_sfx': '4f20b82892751293cc87d2fd9a6daf02d08c6ced9dc89200f97934b74e99bfbe',
    'play_noise_burst': 'ab8016362181057eb399b31cdb63ff13a6fea55e7b0cf61cc6d8e5fe30e50611',
    'read_gamepad_state': 'a603a877d548ced53feb90c1b32e9a5d5ef7478cc030754350056cc286a666be',
}


NEW_REVIEWED = {'2D Physics and Collision Skill Library.txt': {
    'aabb_push_out': 'f8e845546503ffce860dbf8e4cfb539f9e7ce90e54480bd10c02af170572e1b7',
    'clamp_arena_bounds': '5c390c4b280ab594a92c63e41ebed6f1e7a281738678ca660e4fd84b61458e46',
    'circle_bounce_resolve': '3fe54dbd00d99967b4fc4040d6d985d27fcf4195659e961101db19ef9ac58655',
    'circle_overlap': 'a56bcbb2ebca82125f8d4b534367e6d723cbe7489161d5c5ee5a922058e5a8ea',
    'substep_movement': '0dae6c6d715f3ef62bae02fcdae04fb39318ae09f3f006e2d7544377cfd05176',
}, 'AI and Game Logic Skill Library.txt': {
    'ai_patrol_waypoints': '0359a9990f960c6cb666ab2c1e7e9c30494d97ea1a88bba50bdba5f99a7f2220',
    'ai_wander_timer': '287ffb52c5690c0b52515a1de9aadc489a12d3de45ffd0ffc5ee0fb9f4cc9584',
    'pick_nearest_entity': 'd27680a3f3e3e3e03ef2432299e72108eb3316fb194c8139f4d5d3ee29834241',
    'ai_chase_target': '7f3e0fd66b8700042bfd8883a6f85c8b17f267aff4520aa3281a7605c5cc75db',
    'ai_flee_target': '7a5c17274f509896cbaa17a14de3f7031ad63546ee9a59a850f8cfb7eedf6e5f',
}, 'Game Architecture Skill Library.txt': {
    'create_scene_stack': 'a4c11d8fb0990f74eba10b9e20ed10d7de99b11722aba5257aa9d8eefe852be4',
}, 'Mobile Controls and Touch Skill Library.txt': {
    'create_virtual_joystick': 'a99881757598d6dc75bf9b01590f5178bdb12f3b7652964b1d6597f975e69b50',
    'apply_joystick_deadzone': '0be1eb4d46d04d98cc521457d73d1c10bd0e389e29b2958f0c4e4cdd02ac1e55',
    'detect_is_touch_device': '299929b4e021fc974805a17737c4f3d046072ef99e279431034219b6668a5ae1',
    'unify_move_input': 'b77b8cf4bd92aae4eb5c4e2ef0f3fef02e44f2e59e7f1b7d408efb0fa6372348',
}, 'Performance Optimization Skill Library.txt': {
    'create_spatial_hash': 'a1cdfa7aa7c226dab379ebdd2b795e4e352b5dd32c017cf1afba82358c464c40',
    'compact_dead_items': '2ca5e182e3042dcf9c33e03fe29306597e5b84d0920d0cec7731d88cd1655459',
}}

def reviewed_new_code(registries=None):
    parts=[]
    for filename,pins in NEW_REVIEWED.items():
        source = registries[filename] if registries is not None else TextRegistry.load([LIBRARIES_DIR/filename])
        resolved=source.resolve_dependencies(pins)
        if not resolved['ok'] or resolved['order']!=list(pins):
            raise ValueError('Shooter dependencies changed or are unresolved; review required')
        for sid,expected in pins.items():
            skill=source.get_skill(sid);code=skill.fields.get('IMPLEMENTATION','')
            if not skill.fields.get('LANGUAGE','').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest()!=expected:
                raise ValueError(f'{sid} changed; review required')
            parts.append('// Reviewed source: '+filename+' / '+sid+'\n'+code)
    return '\n\n'.join(parts)


NEW_STYLE_REVIEWED = {'CSS Animations and Mobile UI Skill Library.txt': {
    'css_progress_bar_smooth': 'd92eb00f77dbd109959c29aae07344312e7257f7ccf270c54f624ad78d8d7bc9',
}}


def reviewed_new_style(registry=None):
    filename = 'CSS Animations and Mobile UI Skill Library.txt'
    source = registry or TextRegistry.load([LIBRARIES_DIR / filename])
    pins = NEW_STYLE_REVIEWED[filename]
    resolved = source.resolve_dependencies(pins)
    if not resolved['ok'] or resolved['order'] != list(pins):
        raise ValueError('Shooter style dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in pins.items():
        skill = source.get_skill(sid); code = skill.fields.get('IMPLEMENTATION', '')
        if not skill.fields.get('LANGUAGE', '').lower().startswith('css') or hashlib.sha256(code.encode()).hexdigest() != expected:
            raise ValueError(f'{sid} changed; review required')
        parts.append(code)
    return '\n'.join(parts)


def matches(message: str) -> bool:
    text = re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$', '', message, flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
                             r'(?:(?:me|us)\s+)?(?:(?:a|an)\s+)?(?:simple\s+|basic\s+)?'
                             r'(?:arcade|arena)[ -]shooter(?:\s+game)?[.!?]*\s*', text, re.I))


def is_request(message: str) -> bool:
    return bool(re.search(r'\b(?:make|build|create)\b', message, re.I) and
                re.search(r'\b(?:arcade|arena)[ -]shooter\b', message, re.I))


def reviewed_code(registry: TextRegistry | None = None) -> tuple[list[str], str]:
    reviewed_new_style()
    registry = registry or TextRegistry.load()
    resolved = registry.resolve_dependencies(REVIEWED)
    if not resolved['ok'] or resolved['order'] != list(REVIEWED):
        raise ValueError('Shooter dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in REVIEWED.items():
        skill = registry.get_skill(sid)
        code = skill.fields.get('IMPLEMENTATION', '')
        if (not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or
                hashlib.sha256(code.encode()).hexdigest() != expected):
            raise ValueError(f'{sid} changed; review required')
        parts.append('// Original text skill: ' + sid + '\n' + code)
    return list(REVIEWED), '\n\n'.join(parts)+'\n\n'+reviewed_new_code()


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Arena Shooter</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Arena Shooter</h1><p>Move with WASD or arrow keys; firing targets the nearest enemy automatically. Enable target lock to keep aiming at one enemy until it is defeated. When injured, every fourth defeated enemy can drop a temporary green health kit. Avoid the solid barriers, survive three waves and defeat the boss, or choose survival mode and restart for endless encounters. P or the on-screen Pause control pauses; R restarts.</p><p id="status" aria-live="polite"></p><div id="health" class="hp-track" role="progressbar" aria-label="Lives" aria-valuemin="0" aria-valuemax="5" aria-valuenow="5"><div id="health-fill" class="hp-fill"></div></div><canvas id="game" width="720" height="420" aria-label="Top-down arcade shooter"></canvas><button id="restart">Restart</button> <button id="pause" aria-pressed="false">Pause</button> <button id="target-lock" aria-pressed="false">Target lock: off</button> <button id="mode" aria-pressed="false">Survival: off (restart to apply)</button> <button id="sound">Sound: off</button> <button id="perf-toggle" aria-pressed="false">Show performance</button> <button id="self-check">Run quick checks</button><p id="self-check-status" aria-live="polite">Quick checks are limited; they do not verify full gameplay or device compatibility.</p><p id="perf" hidden>Estimating frame rate…</p><p>On touchscreens, use the directional buttons or the left joystick. A compatible gamepad's left stick can also move.</p><div id="touch"></div></main><script src="game.js"></script></body></html>'''
CSS = '''*{box-sizing:border-box}body{margin:0;background:#0f172a;color:#f1f5f9;font:16px system-ui,sans-serif}main{max-width:760px;margin:auto;padding:1rem 1rem 150px}canvas{display:block;max-width:100%;height:auto;background:#101b34;border:2px solid #64748b}button{font:inherit;padding:.65rem;margin:.6rem 0}#status{min-height:1.5em}@media (hover:hover) and (pointer:fine){#touch{display:none}}@media (any-pointer:coarse){#touch{display:block}}'''
GLUE = r'''
const canvas=document.getElementById('game'),ctx=canvas.getContext('2d'),status=document.getElementById('status');
const healthEl=document.getElementById('health'),healthFill=document.getElementById('health-fill');let displayedLives=-1;
const perfEl=document.getElementById('perf'),perfButton=document.getElementById('perf-toggle'),fpsMonitor=createFpsMonitor();
let lastRender=null;const refreshPerf=createPeriodicRunner(.5,()=>{perfEl.textContent=`Estimated ${fpsMonitor.fps()} FPS · ${fpsMonitor.frameMs()} ms/frame`;});
const background=createStaticLayerCache(canvas.width,canvas.height,(c,w,h)=>{
 c.fillStyle='#101b34';c.fillRect(0,0,w,h);const stars=[];
 for(let i=0;i<48;i++)stars.push({x:(i*137)%w,y:(i*79)%h,width:i%7===0?3:2,height:i%7===0?3:2,color:i%3===0?'#475569':'#334155'});
 drawBatchedRects(c,stars);
});
const enemyIndex=createSpatialHash(64);
const barriers=[{x:235,y:95,width:48,height:48},{x:438,y:270,width:48,height:48}];
const avoidanceBarriers=barriers.map(b=>({x:b.x+b.width/2,y:b.y+b.height/2,radius:Math.hypot(b.width,b.height)/2}));
function actorAgainstBarriers(actor){
 const body={x:actor.x-actor.radius,y:actor.y-actor.radius,width:actor.radius*2,height:actor.radius*2,vx:actor.vx||0,vy:actor.vy||0};
 for(const barrier of barriers)resolveAabbStatic(body,barrier);
 actor.x=body.x+actor.radius;actor.y=body.y+actor.radius;
 if(Number.isFinite(actor.vx))actor.vx=body.vx;if(Number.isFinite(actor.vy))actor.vy=body.vy;
}
function projectileHitsBarrier(b){return barriers.some(r=>b.x+b.radius>r.x && b.x-b.radius<r.x+r.width && b.y+b.radius>r.y && b.y-b.radius<r.y+r.height);}

const input=createInputMapper({left:['KeyA','ArrowLeft'],right:['KeyD','ArrowRight'],up:['KeyW','ArrowUp'],down:['KeyS','ArrowDown']});
const touchParent=document.getElementById('touch');
const joystick=isTouchDevice()?createVirtualJoystick(touchParent):null;
const touch={left:createTouchButton(touchParent,'←',{right:'160px',bottom:'24px',size:'56px'}),
  right:createTouchButton(touchParent,'→',{right:'24px',bottom:'24px',size:'56px'}),
  up:createTouchButton(touchParent,'↑',{right:'92px',bottom:'90px',size:'56px'}),
  down:createTouchButton(touchParent,'↓',{right:'92px',bottom:'24px',size:'56px'})};
let player,enemies,bullets,hostile,waves,weapon,invuln,combo,powerups,particles,outcome;
let shake,hitstop,squash,banner,elapsed,bulletPool,telemetry,spawnPending,spawnDelay,effectsQueue,enemyRegistry,collectibles,defeatedCount,director,mode='classic',survivalPreferred=false,lockedId=null,lockEnabled=false,audio=null,soundEnabled=false,paused=false;
const soundButton=document.getElementById('sound'),pauseButton=document.getElementById('pause'),lockButton=document.getElementById('target-lock'),modeButton=document.getElementById('mode');
const scenes=createSceneStack();
const canvasPause={x:canvas.width-108,y:8,width:100,height:36};let pauseHover=false;
// Embedded art has no network dependency; vector drawing remains the fallback.
let healthKitImage=null;
const healthKitSvg='<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18"><rect x="0" y="0" width="18" height="18" rx="3" fill="#22c55e"/><path d="M7 3h4v4h4v4h-4v4H7v-4H3V7h4z" fill="#052e16"/></svg>';
loadImageAsync('data:image/svg+xml;charset=utf-8,'+encodeURIComponent(healthKitSvg)).then(img=>{healthKitImage=img;}).catch(()=>{});

function drawCanvasPause(c){if(outcome==='playing')drawUiButton(c,{...canvasPause,label:paused?'Resume':'Pause'},{hovered:pauseHover});}
const pauseScene={render(c){c.save();c.fillStyle='rgba(2,6,23,.7)';c.fillRect(0,0,canvas.width,canvas.height);c.fillStyle='#f8fafc';c.font='bold 28px system-ui';c.textAlign='center';c.fillText('PAUSED',canvas.width/2,canvas.height/2);c.restore();drawCanvasPause(c);}};
function resetGame(){
  if(paused){scenes.pop();paused=false;pauseButton.setAttribute('aria-pressed','false');pauseButton.textContent='Pause';}
  mode=survivalPreferred?'survival':'classic';director=createEncounterDirector({startBudget:15,budgetGrowth:2,cooldownSec:3,maxBudget:80});
  player={x:360,y:210,radius:12,lives:5};enemies=[];bullets=[];hostile=[];enemyRegistry=createIdRegistry();collectibles=createEcsRegistry();defeatedCount=0;lockedId=null;lockEnabled=false;lockButton.setAttribute('aria-pressed','false');lockButton.textContent='Target lock: off';
  telemetry=createTelemetryCounter();effectsQueue=createBudgetQueue(4,48);
  bulletPool=createObjectPool(()=>({}),(obj,source)=>{for(const key of Object.keys(obj))delete obj[key];Object.assign(obj,source);},32);
  weapon=createWeaponController({fireRate:6,magSize:18,reloadSec:.7});invuln=createInvulnTimer(1);
  combo=createComboSystem();powerups=createPowerupManager();particles=createParticleEmitter(160);outcome='playing';
  shake=createScreenShake();hitstop=createHitstop();squash=createSquashStretch();banner=createToastBanner();elapsed=0;
  spawnPending=[];spawnDelay=0;
  waves=createWaveSpawner(3,1,(wave,i,count)=>{
    if(i!==0)return;
    spawnPending=buildWaveSchedule({count,intervalSec:.2,startDelaySec:0,enemyType:'grunt'}).map(item=>({...item,wave,count}));
    spawnDelay=spawnPending[0]?.delaySec||0;
  },2);
}
function spawnWaveEnemy({wave,index,count}){
 const a=Math.PI*2*index/count,boss=mode==='classic' && wave===3 && index===0;
 const difficulty=mode==='survival'?Math.min(wave,20):wave;
 const archetype=boss?{type:'boss',hp:180,speed:38,radius:26,color:'#c084fc'}:pickWeightedEntry([
  {type:'grunt',weight:5,hp:28+difficulty*7,speed:55,radius:14,color:'#fb7185'},
  {type:'swift',weight:2,hp:20+difficulty*5,speed:78,radius:11,color:'#fbbf24'},
  {type:'flocker',weight:2,hp:24+difficulty*5,speed:62,radius:11,color:'#e879f9'},
  {type:'scout',weight:2,hp:25+difficulty*6,speed:55,radius:12,color:'#34d399'},
  {type:'roamer',weight:1,hp:25+difficulty*6,speed:55,radius:12,color:'#22d3ee'},
  {type:'armored',weight:1,hp:52+difficulty*10,speed:38,radius:17,color:'#a78bfa'}]);
 const x=360+Math.cos(a)*340,y=210+Math.sin(a)*240;
 const anchorX=Math.max(30,Math.min(canvas.width-30,x)),anchorY=Math.max(30,Math.min(canvas.height-30,y));
 const enemy={x,y,vx:0,vy:0,maxSpeed:archetype.speed,
   waypoints:[{x:Math.max(20,anchorX-45),y:anchorY},{x:Math.min(canvas.width-20,anchorX+45),y:anchorY}],wpIdx:0,
   radius:archetype.radius,hp:archetype.hp,maxHp:archetype.hp,type:archetype.type,color:archetype.color,
   boss,phases:boss?createBossPhaseController():null,shotTimer:1};
 enemyRegistry.add(enemy);enemies.push(enemy);
}
function updateSpawns(dt){
 if(!spawnPending.length)return;
 spawnDelay-=dt;
 while(spawnPending.length&&spawnDelay<=0){
  spawnWaveEnemy(spawnPending.shift());
  if(spawnPending.length)spawnDelay+=spawnPending[0].delaySec;
 }
}
function queueEffect(x,y,count,color){return effectsQueue.push(()=>particles.emit(x,y,count,{color}));}
function dropHealth(x,y){
 if(collectibles.query('position','healthKit').length>=8)return false;
 const id=collectibles.createEntity();
 collectibles.addComponent(id,'position',{x:Math.max(12,Math.min(canvas.width-12,x)),y:Math.max(12,Math.min(canvas.height-12,y))});
 collectibles.addComponent(id,'healthKit',{remaining:10});return true;
}
function updateHealthKits(dt){
 for(const id of collectibles.query('position','healthKit')){
  const pos=collectibles.getComponent(id,'position'),kit=collectibles.getComponent(id,'healthKit');
  kit.remaining-=dt;
  if(kit.remaining<=0){collectibles.destroyEntity(id);continue;}
  if(player.lives<5 && pointInCircle(pos.x,pos.y,player.x,player.y,player.radius+10)){
   player.lives=Math.min(5,player.lives+1);collectibles.destroyEntity(id);banner.show('Health +1');
  }
 }
}

function hitPlayer(){if(!invuln.isInvulnerable()){player.lives--;invuln.trigger();shake.add(5);hitstop.trigger(.04);squash.setImpulse(1.3,.7);if(player.lives<=0){player.lives=0;outcome='lost';}}}
function update(rawDt){
  const dt=clampDeltaTime(rawDt,.05);if(outcome!=='playing')return;
  elapsed+=dt;shake.update(dt);squash.update(dt);banner.update(dt);
  if(hitstop.update(dt))return;
  effectsQueue.flush();weapon.update(dt);invuln.update(dt);combo.update(dt);powerups.update(dt);particles.update(dt);
  let pad=null;try { if(typeof navigator!=='undefined')pad=readGamepadState(); } catch (_) { /* gamepad access may be blocked */ }
  const joy=joystick?applyDeadzone(joystick.getVector()):{x:0,y:0};
  const direction=getUnifiedMove({left:input.isHeld('left')||touch.left.isDown(),right:input.isHeld('right')||touch.right.isDown(),
    up:input.isHeld('up')||touch.up.isDown(),down:input.isHeld('down')||touch.down.isDown()},
    {x:joy.x+(pad?.lx||0),y:joy.y+(pad?.ly||0)});
  Object.assign(player,vec2Add(player,vec2Scale(direction,180*dt)));
  wrapScreenBounds(player,canvas.width,canvas.height,0);actorAgainstBarriers(player);updateHealthKits(dt);
  if(mode==='classic'){
    if(waves.wave()>=3 && enemies.length===0 && spawnPending.length===0){outcome='won';return;}
    const started=waves.update(enemies.length+spawnPending.length,dt);updateSpawns(dt);
    if(started){banner.show('Wave '+waves.wave());if(waves.wave()===2)powerups.activate('spread',10);}
  } else {
    director.update(dt,enemies.length+spawnPending.length);
    if(!spawnPending.length && enemies.length<24){
      const encounter=director.trySpawnEncounter((budget,wave)=>{
        const count=Math.min(8,24-enemies.length,Math.max(1,Math.floor(budget/5)));
        spawnPending=buildWaveSchedule({count,intervalSec:.2,startDelaySec:0,enemyType:'grunt'}).map(item=>({...item,wave,count}));
        spawnDelay=spawnPending[0]?.delaySec||0;return count;
      });
      if(encounter)banner.show('Encounter '+encounter.wave);
    }
    updateSpawns(dt);
  }
  let target=lockEnabled && lockedId!==null ? enemyRegistry.get(lockedId) : null,nearest=Infinity;
  if(target && (target.hp<=0 || !enemies.includes(target))){lockedId=null;target=null;}
  if(!target){
    for(const e of enemies){if(e.hp<=0)continue;const d=vec2DistSq(e,player);if(d<nearest){nearest=d;target=e;}}
    if(lockEnabled && target)lockedId=enemyRegistry.add(target);
  }
  if(target && weapon.tryFire()){
    const aim=vec2Sub(target,player),angle=Math.atan2(aim.y,aim.x);
    bullets.push(...spawnSpreadBullets(player.x,player.y,angle,powerups.isActive('spread')?3:1,.4,380,14).map(b=>bulletPool.acquire(b)));
    if(soundEnabled && audio?.ctx)playToneSfx(audio.ctx,{startFreq:440,endFreq:620,duration:.06,volume:.03});
  }
  for(const e of enemies){
    if(e.type==='flocker'){
      const dx=player.x-e.x,dy=player.y-e.y,d=Math.hypot(dx,dy);
      if(d>0){e.vx+=(dx/d)*90*dt;e.vy+=(dy/d)*90*dt;}
      stepBoid(e,enemies.filter(other=>other.type==='flocker'),{radius:90,sepDist:28},dt);
    }
    else if(e.type==='scout' && vec2DistSq(e,player)>180*180)patrolWaypoints(e,e.waypoints,e.maxSpeed*.65,dt);
    else if(e.type==='roamer' && vec2DistSq(e,player)>180*180)wanderStep(e,e.maxSpeed*.6,dt);
    else if(e.type==='swift'||e.type==='scout'||e.type==='roamer')chaseTarget(e,player,e.maxSpeed,dt);
    else if(e.type==='armored' && fleeTarget(e,player,e.maxSpeed*.7,65,dt)){}
    else steerSeekArrive(e,player,e.boss?110:25,dt);
    steerAvoidObstacles(e,avoidanceBarriers,75,180,dt);
    applySeparation(e,enemies,32,50,dt);
    actorAgainstBarriers(e);
    if(e.type==='scout'||e.type==='roamer')keepInsideBounds(e,canvas.width,canvas.height,0);
    if(circleOverlap(player,e)){hitPlayer();resolveCircleCircle(player,e,0);}
    if(e.boss){
      const phase=e.phases.evaluate(Math.max(0,e.hp/e.maxHp)).phase;
      e.shotTimer-=dt;
      if(e.shotTimer<=0){const burst=spawnRadialBurst(e.x,e.y,phase===3?10:7,120,0,1);
        for(let i=0;i<burst.length;i++)burst[i].homing=phase>=2 && i%2===0;
        hostile.push(...burst);e.shotTimer=phase===3?1.2:2;}
    }
  }
  // Resolve enemy pairs once each, including coincident centers. One pass is
  // intentionally bounded and does not guarantee complete dense-pack resolution.
  for(let i=0;i<enemies.length;i++)for(let j=i+1;j<enemies.length;j++){
    if(circleOverlap(enemies[i],enemies[j]))resolveCircleBounce(enemies[i],enemies[j],0);
  }
  actorAgainstBarriers(player);for(const enemy of enemies)actorAgainstBarriers(enemy);
  enemyIndex.clear();for(const enemy of enemies)if(enemy.hp>0)enemyIndex.insert(enemy);
  for(const b of bullets){
    b.life-=dt;if(b.life<=0)continue;
    substepMotion(b,dt,4,()=>{
      if(projectileHitsBarrier(b)){b.life=0;return false;}
      for(const e of enemyIndex.query(b)){if(e.hp>0 && circleOverlap(b,e)){
        e.hp-=b.damage;b.life=0;shake.add(.5);queueEffect(b.x,b.y,3,'#fbbf24');return false;}}
      return true;
    });
  }
  for(const b of hostile){
    if(b.homing)updateHomingMissile(b,player,1.3,dt);else{b.x+=b.vx*dt;b.y+=b.vy*dt;}
    b.life-=dt;
    if(projectileHitsBarrier(b))b.life=0;
    else if(pointInCircle(b.x,b.y,player.x,player.y,player.radius+b.radius)){hitPlayer();b.life=0;}
  }
  compactAlive(bullets,b=>{const live=b.life>0 && b.x>=0 && b.y>=0 && b.x<=canvas.width && b.y<=canvas.height;if(!live)bulletPool.release(b);return live;});
  compactAlive(hostile,b=>b.life>0 && b.x>=0 && b.y>=0 && b.x<=canvas.width && b.y<=canvas.height);
  for(const e of enemies)if(e.hp<=0){enemyRegistry.remove(e.id);if(lockedId===e.id)lockedId=null;defeatedCount++;if(player.lives<5 && defeatedCount%4===0)dropHealth(e.x,e.y);combo.registerHit(e.boss?500:100);queueEffect(e.x,e.y,12,'#38bdf8');if(soundEnabled && audio?.ctx)playNoiseBurst(audio.ctx,.08,.025);}
  compactAlive(enemies,e=>e.hp>0);input.endFrame();
}
function render(){
  const now=performance.now();if(lastRender!==null){const dt=(now-lastRender)/1000;if(dt>0&&dt<1){fpsMonitor.tick(dt);refreshPerf(dt);}}lastRender=now;
  ctx.clearRect(0,0,canvas.width,canvas.height);background.draw(ctx);
  ctx.save();ctx.translate(shake.x(),shake.y());
  for(const b of barriers){ctx.fillStyle='#475569';ctx.fillRect(b.x,b.y,b.width,b.height);ctx.strokeStyle='#94a3b8';ctx.strokeRect(b.x,b.y,b.width,b.height);}
  for(const e of enemies){ctx.fillStyle=e.color||(e.boss?'#c084fc':'#fb7185');ctx.beginPath();ctx.arc(e.x,e.y,e.radius,0,Math.PI*2);ctx.fill();
    if(e.boss)drawRing(ctx,e.x,e.y,e.radius+5,'#fbbf24',2);
    if(lockEnabled && e.id===lockedId)drawRing(ctx,e.x,e.y,e.radius+9,'#67e8f9',2);}
  for(const id of collectibles.query('position','healthKit')){
    const p=collectibles.getComponent(id,'position');
    if(healthKitImage)ctx.drawImage(healthKitImage,p.x-9,p.y-9,18,18);
    else {ctx.fillStyle='#22c55e';ctx.fillRect(p.x-9,p.y-9,18,18);
      ctx.fillStyle='#052e16';ctx.fillRect(p.x-2,p.y-6,4,12);ctx.fillRect(p.x-6,p.y-2,12,4);}
  }
  for(const b of bullets){ctx.fillStyle='#fde047';ctx.beginPath();ctx.arc(b.x,b.y,b.radius,0,Math.PI*2);ctx.fill();}
  for(const b of hostile){ctx.fillStyle='#f472b6';ctx.beginPath();ctx.arc(b.x,b.y,b.radius,0,Math.PI*2);ctx.fill();}
  particles.render(ctx);
  drawContactShadow(ctx,player.x,player.y+12,13,4,.3);
  if(!invuln.shouldBlink()){const scale=squash.scale();ctx.save();ctx.translate(player.x,player.y);ctx.scale(scale.scaleX,scale.scaleY);ctx.fillStyle='#38bdf8';ctx.beginPath();ctx.arc(0,0,player.radius,0,Math.PI*2);ctx.fill();ctx.restore();}
  if(powerups.isActive('spread')){drawRadialGlow(ctx,player.x,player.y,40,'rgba(250,204,21,.25)','rgba(250,204,21,0)');drawRing(ctx,player.x,player.y,pulseValue(elapsed,2,17,21),'#facc15',2);}
  ctx.restore();drawVignette(ctx,canvas.width,canvas.height,.3);banner.draw(ctx,canvas.width);
  drawHealthPips(ctx,20,20,player.lives,5,6,18);
  if(invuln.isInvulnerable())drawScreenFlash(ctx,canvas.width,canvas.height,'#f8fafc',.05);
  drawCanvasPause(ctx);
  const incoming=findNearest(player,hostile);
  const danger=incoming && vec2DistSq(incoming,player)<100*100;
  if(player.lives!==displayedLives){displayedLives=player.lives;healthEl.setAttribute('aria-valuenow',String(player.lives));healthFill.style.width=`${player.lives*20}%`;}
  const state=weapon.state();telemetry.set('enemies',enemies.length);
  const locked=lockEnabled && lockedId!==null ? enemyRegistry.get(lockedId) : null;
  const phaseLabel=mode==='survival'?`Survival · Encounter ${director.wave()}`:`Wave ${waves.wave()}/3`;
  status.textContent=`${phaseLabel} · Enemies ${telemetry.get('enemies')} · Score ${combo.score()} · Combo ×${combo.multiplier()} · Ammo ${state.ammo}/${state.magSize}`+
   (locked?` · Locked: ${locked.type||'enemy'}`:'')+
    (danger?' · Incoming projectile!':'')+(state.reloading?' · Reloading':'')+(powerups.isActive('spread')?' · Spread fire':'')+
    (outcome==='won'?' · You win!':outcome==='lost'?' · Game over.':paused?' · Paused.':'');
}
function togglePause(){
  if(outcome!=='playing')return;
  if(paused){scenes.pop();paused=false;}else{scenes.push(pauseScene);paused=true;}
  pauseButton.textContent=paused?'Resume':'Pause';pauseButton.setAttribute('aria-pressed',String(paused));
}
function pausePoint(event){
 const rect=canvas.getBoundingClientRect();if(!rect.width||!rect.height)return false;
 return isPointInRect((event.clientX-rect.left)*canvas.width/rect.width,(event.clientY-rect.top)*canvas.height/rect.height,canvasPause);
}
canvas.addEventListener('pointermove',event=>{pauseHover=pausePoint(event);});
canvas.addEventListener('pointerleave',()=>{pauseHover=false;});
canvas.addEventListener('pointerdown',event=>{
 if(event.pointerType==='mouse' && event.button!==0)return;
 if(outcome==='playing' && pausePoint(event)){event.preventDefault();togglePause();}
});
document.getElementById('self-check').addEventListener('click',()=>{
 const checks=createTestRunner();
 checks.test('Pause hitbox',expect=>expect(isPointInRect(canvasPause.x+1,canvasPause.y+1,canvasPause)).toBe(true));
 checks.test('Outside hitbox',expect=>expect(isPointInRect(-1,-1,canvasPause)).toBe(false));
 checks.test('Distance math',expect=>expect(vec2DistSq({x:0,y:0},{x:3,y:4})).toBe(25));
 checks.test('Entity lifecycle',expect=>{const ecs=createEcsRegistry(),id=ecs.createEntity();ecs.addComponent(id,'probe',1);ecs.destroyEntity(id);expect(ecs.query('probe').length).toBe(0);});
 const result=checks.run();
 document.getElementById('self-check-status').textContent=`${result.passed}/${result.total} quick checks passed. Limited checks do not verify full gameplay or device compatibility.`;
});
pauseButton.addEventListener('click',togglePause);
perfButton.addEventListener('click',()=>{perfEl.hidden=!perfEl.hidden;perfButton.setAttribute('aria-pressed',String(!perfEl.hidden));perfButton.textContent=perfEl.hidden?'Show performance':'Hide performance';});
modeButton.addEventListener('click',()=>{survivalPreferred=!survivalPreferred;modeButton.setAttribute('aria-pressed',String(survivalPreferred));modeButton.textContent=survivalPreferred?'Survival: on (restart to apply)':'Survival: off (restart to apply)';});
lockButton.addEventListener('click',()=>{lockEnabled=!lockEnabled;lockedId=null;lockButton.setAttribute('aria-pressed',String(lockEnabled));lockButton.textContent=lockEnabled?'Target lock: on':'Target lock: off';});
document.getElementById('restart').addEventListener('click',resetGame);
soundButton.addEventListener('click',()=>{
  if(soundEnabled){soundEnabled=false;soundButton.textContent='Sound: off';return;}
  try { if(!audio)audio=createAudioEngine(); if(!audio.ctx){soundButton.textContent='Sound unavailable';return;}
    audio.unlock();soundEnabled=true;soundButton.textContent='Sound: on';
  } catch (_) {soundEnabled=false;soundButton.textContent='Sound unavailable';}
});
window.addEventListener('keydown',e=>{if(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.code))e.preventDefault();if(e.code==='KeyR'&&!e.repeat)resetGame();else if(e.code==='KeyP'&&!e.repeat)togglePause();});
scenes.push({update,render});resetGame();scenes.render(ctx);const loop=createFixedTimestepLoop(dt=>scenes.update(dt),()=>scenes.render(ctx));loop.start();
'''


def build(workspace: Path) -> RunResult:
    result = RunResult(ok=False, stage='validate', trace=['reviewed_arcade_shooter_adapter'])
    try:
        order, code = reviewed_code()
        js = code + '\n' + GLUE
        syntax = validate(js, 'javascript')
        if syntax.status != 'passed':
            raise ValueError('JavaScript syntax could not be verified: ' + str(syntax))
        workspace.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix='arena-shooter-', dir=str(workspace)))
        for name, body in {'index.html': HTML, 'style.css': CSS + '\n' + reviewed_new_style() + '\n@media (prefers-reduced-motion:reduce){.hp-fill{transition:none}}', 'game.js': js}.items():
            (path / name).write_text(body, encoding='utf-8')
        result.project = SimpleNamespace(order=order)
        result.path, result.ok, result.stage = path, True, 'assembled'
        result.trace.extend(['resolved reviewed dependencies', 'javascript syntax passed',
                             'behaviour not verified for this build', 'real browser not tested'])
        result.message = ('Built a basic single-player arena shooter from reviewed text skills and adapter code. '
                          'Move to survive three waves and defeat a boss; firing is automatic. '
                          'JavaScript syntax passed; this build was not behaviour-tested or tested in a real browser.')
    except (ValueError, OSError, UnicodeError) as exc:
        result.problems.append(str(exc))
        result.message = 'Could not assemble the arcade shooter: ' + str(exc)
    return result
