"""Reviewed fixed-plan 2D racing game assembled from pinned text skills."""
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
    'wrap_angle': 'b93084ee303a0e086a2ec61ec63b93a21bb5ea13391b79b759d5f5cecb2f4e9c',
    'lerp_angle': 'c333a746902b54c147254f74b75e0da3b2477ed3ddb65c5558757cf6e0356929',
    'deg_to_rad': 'c9c985aebc9d2e2facb335b707ab2ab39741c959ef89adad004a616b06c1352f',
    'rad_to_deg': 'e0228727bced0b768fd4d71a3c0402d34c1affa57ed49e6a8278527a5fa56c4a',
    'apply_car_thrust_steer': '5ed1ac3089440193fe23f4b17f182c7c96db7216cf44061370abf0f35d079724',
    'apply_drift_physics': 'ee84737199626844b3ab563f81328837d43858873e70cea7fa58b8ec7b5fe879',
    'get_surface_modifier': '378665e5a43bf0ddcf252b2f5227bbe225a9b83d63555853e04a7263a1515d44',
    'create_lap_tracker': 'c6bf02e4161e1bddd07d9d85c2fd80d47fd4bfd8098ab833550b85d4f6509fcb',
    'compute_rubber_band_speed': '04eff85d29a2e2244c7df4ffe9320e6d74c1f9f860428ac2eb7de4cb2f71612d',
    'steer_ai_racing_line': '545be64e34d5b9f63e1344b3a3f59c99f7d0d0454f867850aa011e9dcfb7ad5c',
    'create_physics_world_bounds': 'c5fcd407a8e4f5bbf58a11677f54d35d25c9e20e53f620c551df42448fd419a1',
    'create_ring_buffer': '2aa6d2824ec572c6a8afb9287e296b1b41bb2bac7c1885403f127f00d5c146e6',
    'damp_value': '50a17fd34f919c6bc76a904fc822bfab1f94db15b56b23e16c9c197ae3c61df1',
    'vec2_create': '01c7af9015a86cdde56863f4edae2aae6685262990d6fdd1709d280f77f23d56',
    'vec2_rotate': 'a23e6624ba08e44c667c45aa0433eabd8da53155069388c229ef27f221be71a1',
    'vec2_perp': '0c5b10396a06aa8ebc143daadc6337ab0e4eac73a38ef443e360af010b66ab3d',
    'vec2_dot': 'acac62131706873283e0b8aba527b6faeda3657cbddf9282a3af18575ed334f0',
    'attach_child_part': '5aa1f2861e820ed5ef7f7ab8f365747533c336fd211c0f0802c5c302f286ca9f',
    'draw_motion_trail': '0884d90c0f1713c3ec33007c577186afdfb335a7e28029acbc5ec255ca0f8185',
    'draw_minimap_radar': '804b586771a0661e1ae459afceb11d1a0495bc92ed39190c739129b31d0f3bcb',
    'compute_day_night_tint': 'cff37b1c584349b50d7b63af76f5ddb0964635b1bf08e1221cfe78992dbe57cb',
    'create_match_timer': 'd2d7242a8291c32d674dbeedf8c89445987851bc9a71a1140d436619cbacf22f',
    'compute_hud_scale': '057a1c92166272c8ccf524b2f7e7b799d5aa1814bfec66a6b1599c7ce9586518',
    'map_range': '848e64513bb89ebf88b84842392e622a269645eef1af39771f7843ccaf4a4a03',
    'create_world_clock': '73f720f04813649533907b79057c54506bff548ef86236dd6279ebc78962f052',
    'draw_progress_arc': '967bcc6f155a1a2f87c39b971d0f4876e0853e08b86c1dadb4bbfd94e59977de',
    'draw_sprite_flipped': 'ae5a20d6d5713644b4ff65cca087509180052ba6e995261c094d1635895e587d',
    'draw_drop_shadow': 'a15180d73d7641a8c4ee71871ecc17af4602858fcb100f5b85a3aaa3f3dd2115',
    'draw_directional_arrow': 'e494b09bdb4b903fdbfbe497a647ef0729fab46c3f153bb85f5a31225a4102f0',
    'create_fixed_timestep_loop': '2742998d6dfbebcc3fa5fc00f9113f5846ad6e487d15755763ab9963faae2df3',
    'create_input_mapper': '678d0ffc70263c4ad4fe1fff5eb29b889bdd15c4b0dc9b8455ef37f73564e757',
    'create_touch_button': '8053d152be117f6c46c09fafb77acdb42206ed279f883a64f885f4de9bdc5f53',
    'clamp_delta_time': '6b781f603c496c2fb647616a3721a038447650d05c79bc75ca90c3fc528d9d72',
}


NEW_REVIEWED = {'2D Physics and Collision Skill Library.txt': {
    'apply_friction_stop': '1799cc931c49a55df6b9dc48b72caf66944798745adc06b1d2c0fc39fe7bf088',
}, 'HTML and Canvas 2D Skill Library.txt': {
    'setup_hidpi_canvas': 'be28b4fc4774a29a940614c08ba40e8dd8a00a76d3151c13028e7a314289419e',
    'bind_canvas_resize': 'dab4eb64fd3f6874eeec34229d7c81f5c82df5d0da056401839a5a3387f5151f',
    'load_image_asset': 'c872190209449400b026033546d04c1073804c2cc1535ee5b3525616d1699158',
}, 'JS Fundamentals and Math Skill Library.txt': {
    'wrap_angle_diff': '7495e6510a666ac7a761e154e561d9cea5e6758aa0e573d64ddef21d97e94dda',
}, 'Performance Optimization Skill Library.txt': {
    'create_fps_counter': 'defd4a3f5a40b008130ce154b7d7743ad03a339c4a523cb61ffaf73a6b3926e3',
    'throttle_interval': '0880fce3cc93342cbde233c04ca1bf906a4d35d08abbcbe5cf6e9ec6e603862e',
    'create_static_cache': '60ad4278b5aaff24a406c8ba7f9adc0655d0cf26740e551874b61034d9d9e8bf',
}}

def reviewed_new_code(registry=None, registries=None):
    parts = []
    for filename, pins in NEW_REVIEWED.items():
        source = (registries[filename] if registries is not None else
                  registry if registry is not None and filename == 'Performance Optimization Skill Library.txt' else
                  TextRegistry.load([LIBRARIES_DIR / filename]))
        resolved = source.resolve_dependencies(pins)
        if not resolved['ok'] or resolved['order'] != list(pins):
            raise ValueError('Racing dependencies changed or are unresolved; review required')
        for sid, expected in pins.items():
            skill = source.get_skill(sid); code = skill.fields.get('IMPLEMENTATION', '')
            if not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest() != expected:
                raise ValueError(f'{sid} changed; review required')
            parts.append('// Reviewed source: ' + filename + ' / ' + sid + '\n' + code)
    return '\n\n'.join(parts)


def matches(message: str) -> bool:
    text = re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$', '', message, flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
                             r'(?:(?:me|us)\s+)?(?:(?:a|an)\s+)?(?:simple\s+|basic\s+)?'
                             r'(?:top[ -]down\s+)?racing\s+game[.!?]*\s*', text, re.I))


def is_request(message: str) -> bool:
    return bool(re.search(r'\b(?:make|build|create)\b', message, re.I) and
                re.search(r'\bracing\s+game\b', message, re.I))


def reviewed_code(registry: TextRegistry | None = None) -> tuple[list[str], str]:
    registry = registry or TextRegistry.load()
    resolved = registry.resolve_dependencies(REVIEWED)
    if not resolved['ok'] or resolved['order'] != list(REVIEWED):
        raise ValueError('Racing dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in REVIEWED.items():
        skill = registry.get_skill(sid)
        code = skill.fields.get('IMPLEMENTATION', '')
        if (not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or
                hashlib.sha256(code.encode()).hexdigest() != expected):
            raise ValueError(f'{sid} changed; review required')
        parts.append('// Original text skill: ' + sid + '\n' + code)
    return list(REVIEWED), '\n\n'.join(parts)+'\n\n'+reviewed_new_code()


HTML='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Racing</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Top-Down Racing</h1><p>W/up accelerates, S/down reverses; A/D or arrows steer. Pass the yellow checkpoints in order and complete three laps before the rival. R restarts.</p><p id="status" aria-live="polite"></p><p id="perf" aria-live="off">Frame rate: measuring…</p><canvas id="game" width="720" height="480" aria-label="Racing track"></canvas><button id="restart">Restart</button><p>On touchscreens, use the directional buttons at the bottom.</p><div id="touch"></div></main><script src="game.js"></script></body></html>'''
CSS='''*{box-sizing:border-box}body{margin:0;background:#0f172a;color:#f1f5f9;font:16px system-ui,sans-serif}main{max-width:760px;margin:auto;padding:1rem 1rem 150px}canvas{display:block;max-width:100%;height:auto;background:#225b3c;border:2px solid #64748b}button{font:inherit;padding:.65rem;margin:.6rem 0}#status{min-height:1.5em}@media (hover:hover) and (pointer:fine){#touch{display:none}}'''
GLUE=r'''
const canvas=document.getElementById('game'),ctx=canvas.getContext('2d'),status=document.getElementById('status');
const WORLD_W=720,WORLD_H=480;
const stopCanvasResize=bindCanvasResize(canvas,null,{width:WORLD_W,height:WORLD_H,responsive:true});
// Self-contained decorative flag; gameplay keeps its vector marker if loading fails.
let checkpointImage=null;
const checkpointSvg='<svg xmlns="http://www.w3.org/2000/svg" width="22" height="28" viewBox="0 0 22 28"><path d="M4 2v24" stroke="#f8fafc" stroke-width="3"/><path d="M6 3h14l-4 6 4 6H6z" fill="#facc15" stroke="#713f12"/></svg>';
loadImage('data:image/svg+xml;charset=utf-8,'+encodeURIComponent(checkpointSvg)).then(image=>{checkpointImage=image;}).catch(()=>{});

const perf=document.getElementById('perf'),fpsCounter=createFpsCounter();let lastFrame=null;
const refreshFps=createIntervalTask(.5,()=>{perf.textContent=`Frame rate: ${fpsCounter.fps()} FPS (estimate)`;});
const trackCache=createStaticCache(WORLD_W,WORLD_H,c=>{
 c.fillStyle='#286747';c.fillRect(0,0,WORLD_W,WORLD_H);
 c.fillStyle='#475569';c.fillRect(60,40,600,400);c.fillStyle='#286747';c.fillRect(185,160,350,160);
});
const input=createInputMapper({left:['KeyA','ArrowLeft'],right:['KeyD','ArrowRight'],up:['KeyW','ArrowUp'],down:['KeyS','ArrowDown']});
const parent=document.getElementById('touch');
const touch={left:createTouchButton(parent,'←',{right:'160px',bottom:'24px',size:'56px'}),right:createTouchButton(parent,'→',{right:'24px',bottom:'24px',size:'56px'}),
 up:createTouchButton(parent,'↑',{right:'92px',bottom:'90px',size:'56px'}),down:createTouchButton(parent,'↓',{right:'92px',bottom:'24px',size:'56px'})};
const checkpoints=[{x:240,y:100},{x:600,y:100},{x:600,y:380},{x:120,y:380},{x:120,y:100}];
let player,rival,playerLap,rivalLap,timer,clock,outcome,trail,skids,skidTimer,displaySpeed,displayHeading;
function car(x,y){return{x,y,vx:0,vy:0,angle:0,accel:210,maxSpeed:155,turnRate:degToRad(160),radius:12};}
function resetGame(){player=car(145,95);rival=car(145,125);playerLap=createLapTracker(checkpoints.length,3);rivalLap=createLapTracker(checkpoints.length,3);
 timer=createMatchClock(180);clock=createWorldClock(120);outcome='playing';trail=createRingBuffer(12);skids=createRingBuffer(120);skidTimer=0;displaySpeed=0;displayHeading=player.angle;}
function progress(lap){const s=lap.state();return (s.lap-1)*checkpoints.length+s.nextCp;}
function surface(c){return c.x<185||c.x>535||c.y<160||c.y>320?'asphalt':'grass';}
function moveCar(c,throttle,steer,dt){
 const surfaceStats=getSurfaceModifier(surface(c));
 c.maxSpeed=c.baseSpeed*surfaceStats.speedMult;
 applyCarThrustSteer(c,throttle,steer,dt);applyDriftPhysics(c,surfaceStats.grip,dt);
 if(!throttle){c.vx=approachZero(c.vx,80,dt);c.vy=approachZero(c.vy,80,dt);}
 constrainToArena(c,WORLD_W,WORLD_H,.15);
}
function sidewaysSpeed(car){
 const forward=vec2Rotate({x:1,y:0},car.angle);
 return Math.abs(vec2Dot({x:car.vx,y:car.vy},vec2Perp(forward)));
}
function slipAngle(car){
 if(Math.hypot(car.vx,car.vy)<1)return 0;
 const diff=Math.abs(angleDiff(car.angle,Math.atan2(car.vy,car.vx)));
 return Math.min(diff,Math.PI-diff); // reverse motion is aligned rather than sideways
}
function checkCheckpoint(c,lap){
 const state=lap.state(),cp=checkpoints[state.nextCp];
 if(Math.hypot(c.x-cp.x,c.y-cp.y)<38)lap.hit(state.nextCp);
}
function update(rawDt){
 const dt=clampDeltaTime(rawDt,.05);if(outcome!=='playing')return;
 clock.update(dt);timer.update(dt);
 const throttle=Number(input.isHeld('up')||touch.up.isDown())-Number(input.isHeld('down')||touch.down.isDown());
 const steer=Number(input.isHeld('right')||touch.right.isDown())-Number(input.isHeld('left')||touch.left.isDown());
 player.baseSpeed=170;moveCar(player,throttle,steer,dt);
 const aiTarget=checkpoints[rivalLap.state().nextCp];
 const aiSteer=steerTowardWaypoint(rival,aiTarget,2.5);
 rival.baseSpeed=computeRubberBandSpeed(112,progress(rivalLap)*100,progress(playerLap)*100,.1);
 moveCar(rival,1,aiSteer,dt);
 checkCheckpoint(player,playerLap);checkCheckpoint(rival,rivalLap);
 trail.push({x:player.x,y:player.y});
 skidTimer=Math.max(0,skidTimer-dt);
 if(skidTimer===0 && sidewaysSpeed(player)>18){
  for(const y of [-7,7])skids.push(computeAttachedWorld(player,{x:-8,y}));
  skidTimer=.06;
 }
 displaySpeed=dampValue(displaySpeed,Math.hypot(player.vx,player.vy),8,dt);
 displayHeading=wrapAngle(lerpAngle(displayHeading,player.angle,Math.min(1,8*dt)));
 if(playerLap.state().finished)outcome='won';else if(rivalLap.state().finished)outcome='lost';else if(timer.isOver())outcome='timeout';
 input.endFrame();
}
function render(){
 const now=performance.now();
 if(lastFrame!==null){const dt=(now-lastFrame)/1000;fpsCounter.tick(dt);refreshFps(dt);}lastFrame=now;
 ctx.clearRect(0,0,WORLD_W,WORLD_H);trackCache.blit(ctx,0,0,WORLD_W,WORLD_H);
 for(const skid of skids.toArray()){ctx.save();ctx.translate(skid.x,skid.y);ctx.rotate(skid.angle);ctx.fillStyle='rgba(15,23,42,.45)';ctx.fillRect(-4,-2,8,4);ctx.restore();}
 const cp=checkpoints[playerLap.state().nextCp];ctx.fillStyle='rgba(250,204,21,.55)';ctx.beginPath();ctx.arc(cp.x,cp.y,38,0,Math.PI*2);ctx.fill();
 if(checkpointImage)drawSpriteFlipped(ctx,checkpointImage,0,0,22,28,cp.x-11,cp.y-14,22,28,player.x>cp.x);
 drawMotionTrail(ctx,trail.toArray(),'#38bdf8',8);
 for(const [c,color] of [[player,'#38bdf8'],[rival,'#fb7185']]){
  drawDropShadow(ctx,c.x,c.y+12,14,5,.3);drawArrow(ctx,c.x,c.y,c.angle,16,color);
 }
 ctx.fillStyle=getDayNightAmbient(clock.cycle01()).rgba;ctx.fillRect(0,0,WORLD_W,WORLD_H);
 drawRadarMinimap(ctx,{x:WORLD_W-100,y:10,size:88,worldW:WORLD_W,worldH:WORLD_H,player,blips:[{x:rival.x,y:rival.y,color:'#fb7185'}]});
 const speed=displaySpeed,scale=computeHudScale(WORLD_W,WORLD_H,720,480);
 drawProgressArc(ctx,40,40,25,mapRange(speed,0,170,0,1),'#38bdf8',4*scale);
 const state=playerLap.state();
 status.textContent=`Lap ${state.lap}/3 · Checkpoint ${state.nextCp+1}/${checkpoints.length} · Time ${timer.formatted()} · Speed ${Math.round(speed)} · Heading ${Math.round(radToDeg(displayHeading))}°`+
  (sidewaysSpeed(player)>18?` · Drifting (${Math.round(radToDeg(slipAngle(player)))}° slip)`:'')+(outcome==='won'?' · You win!':outcome==='lost'?' · Rival wins.':outcome==='timeout'?' · Time up.':'');
}
document.getElementById('restart').addEventListener('click',resetGame);
window.addEventListener('keydown',e=>{if(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.code))e.preventDefault();if(e.code==='KeyR'&&!e.repeat)resetGame();});
resetGame();render();const loop=createFixedTimestepLoop(update,render);loop.start();
'''


def build(workspace: Path) -> RunResult:
    result=RunResult(ok=False,stage='validate',trace=['reviewed_racing_adapter'])
    try:
        order,code=reviewed_code();js=code+'\n'+GLUE;syntax=validate(js,'javascript')
        if syntax.status!='passed':raise ValueError('JavaScript syntax could not be verified: '+str(syntax))
        workspace.mkdir(parents=True,exist_ok=True)
        path=Path(tempfile.mkdtemp(prefix='racing-',dir=str(workspace)))
        for name,body in {'index.html':HTML,'style.css':CSS,'game.js':js}.items():(path/name).write_text(body,encoding='utf-8')
        result.project=SimpleNamespace(order=order);result.path,result.ok,result.stage=path,True,'assembled'
        result.trace.extend(['resolved reviewed dependencies','javascript syntax passed','behaviour not verified for this build','real browser not tested'])
        result.message=('Built a basic top-down racing game from reviewed text skills and adapter code. '
                        'Drive three laps against one AI rival. JavaScript syntax passed; this build was not behaviour-tested or tested in a real browser.')
    except (ValueError,OSError,UnicodeError) as exc:
        result.problems.append(str(exc));result.message='Could not assemble the racing game: '+str(exc)
    return result
