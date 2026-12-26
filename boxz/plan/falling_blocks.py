"""Fixed-plan falling-block puzzle made from pinned reviewed text skills."""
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
    'ease_in_out_cubic': '557c7c883cbb7eae361a4e4aa27bafdbb593314b1c1d12fbb8e4710006f761ca',
    'create_safe_loop_guard': '52355d1628a296d59f24d3eb4f630673a5e2059968f27b5145c72280fd45e1a3',
    'create_timer': '30fccccd02e8b8117a814c0a0cc75380151afb61451ad2712129c3bcc7977bfa',
    'create_time_scaler': '08add667369b17919e39180eec93f425e67b00a7d0709ee015e198d5b523cb4d',
    'check_piece_fit': '3e2f5e9348dec9a0adad540a68770c22e9528339dbe8c96a315094496f3c2cd4',
    'clear_full_board_lines': 'e00e9172c4a6a5bdb868e7a4c1f30819139340ef9d14785315b3e36898f064ff',
    'rotate_matrix_cw': '11fef28be5aa9f0a51aca7ca2515a1bc4c3fc2740db6eb7ea09d32052bf545cd',
    'seeded_rng_range': '3b1b4bcdbf16ea1e885f44b355aea92e37800fae4ffa7148790336d20bbda41f',
    'draw_outlined_rect': '06c2985d32bf9596e5f6a154ae5b7d54daed9484bf755d290107bf2669e6b621',
    'render_offscreen_cache': 'eb7ea9479da5177cdc382d8d105c994dcae062b43fadb1be247336cd3a5b01cd',
    'draw_pixel_grid_overlay': 'cdb1cf11583ea536d844a33de357a88b3f3b28eeceb7f666a035bdf1cc5d4339',
    'create_game_state_machine': '90a5b8542dae701b884f263b3a7f86a627c933bf128a2aaf54a731d8d2dc888f',
    'create_screen_fade': '99fc33dae5809830d97b8ec62f0a12ef920383aafac297a5feda174badb8b2c3',
    'create_fixed_loop_runner': '594293475ecb9cc900cde16badc6af9af86c52d36d9a6fd4e964d0a3b17c1c9c',
    'draw_pause_dim_panel': 'aa19b39d52b58f183607372efffb21fabdf3a014d9d279f75f5ecb3c9e14b0d1',
    'add_micro_shake': 'e5fcc59116bcef75261647c29b6e299f7c7127381e5f6dbc1a2f7cca6ffb3c4c',
    'spawn_dust_puffs': '7cec396298897fab00b66ba935f0fb78e4b975f84f0d67dcc36412057a7c1573',
    'ease_cubic_inout': 'da68878f0dc9fd19fe3fea8552ba19a7ee0701438359d664b99745626d0ec7b0',
    'compact_in_place': '9f8f534c61f08afa7ac7f309cfdceda3a7630ddd277e114a8af89252af357bb5',
    'create_event_bus': 'ca1857bc45730e89214cfd011b0ef9e974c29f105e6cf40f5230c31b8015cf3e',
}


NEW_REVIEWED = {'CSS Animations and Mobile UI Skill Library.txt': {
    'create_modal_overlay': 'd310f82718360893edefb3d8156397e83348ad4111914247556ac4e0b020e4b8',
}, 'Performance Optimization Skill Library.txt': {
    'budget_queue_flush': '9b67295679cf6077c1fb32e552e0a8bf3e4aff7dc3bdc70e38a22ea9f2cd0447',
    'clamp_max_entities': '03162aefda474d048cf615e8d1da012a48c550966d39bb2bbc7cc23f0617a6c6',
}}


def reviewed_new_code(registries=None):
    parts=[]
    for filename,pins in NEW_REVIEWED.items():
        source=registries[filename] if registries is not None else TextRegistry.load([LIBRARIES_DIR/filename])
        resolved=source.resolve_dependencies(pins)
        if not resolved['ok'] or resolved['order']!=list(pins):
            raise ValueError('Falling-block edition dependencies changed or are unresolved; review required')
        for sid,expected in pins.items():
            skill=source.get_skill(sid);code=skill.fields.get('IMPLEMENTATION','')
            if not skill.fields.get('LANGUAGE','').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest()!=expected:
                raise ValueError(f'{sid} changed; review required')
            parts.append('// Reviewed source: '+filename+' / '+sid+'\n'+code)
    return '\n\n'.join(parts)


def matches(message:str)->bool:
    text=re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$','',message,flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
        r'(?:(?:me|us)\s+)?(?:(?:a|an)\s+)?(?:simple\s+|basic\s+)?'
        r'(?:falling[ -]blocks|tetris)(?:\s+(?:game|puzzle))?[.!?]*\s*',text,re.I))


def is_request(message:str)->bool:
    return bool(re.search(r'\b(?:make|build|create)\b',message,re.I) and re.search(r'\b(?:falling[ -]blocks|tetris)\b',message,re.I))


def reviewed_code(registry:TextRegistry|None=None)->tuple[list[str],str]:
    registry=registry or TextRegistry.load();resolved=registry.resolve_dependencies(REVIEWED)
    if not resolved['ok'] or resolved['order']!=list(REVIEWED):raise ValueError('Falling-block dependencies changed or are unresolved; review required')
    parts=[]
    for sid,expected in REVIEWED.items():
        skill=registry.get_skill(sid);code=skill.fields.get('IMPLEMENTATION','')
        if not skill.fields.get('LANGUAGE','').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest()!=expected:raise ValueError(f'{sid} changed; review required')
        parts.append('// Original text skill: '+sid+'\n'+code)
    return list(REVIEWED),'\n\n'.join(parts)+'\n\n'+reviewed_new_code()

HTML='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Falling Blocks</title><link rel="stylesheet" href="style.css"></head><body><main id="game-shell"><h1>Falling Blocks</h1><p>Move with arrows, rotate with up, hard drop with space, pause with P and restart with R.</p><label>Game speed <select id="speed"><option value="1">Normal</option><option value="0.75">Slower</option><option value="0.5">Slowest</option></select></label><p id="status" aria-live="polite"></p><canvas id="game" width="300" height="600" aria-label="Falling blocks board"></canvas><div id="controls"><button data-action="left">←</button><button data-action="rotate">Rotate</button><button data-action="right">→</button><button data-action="down">↓</button><button data-action="drop">Drop</button><button data-action="pause">Pause</button><button data-action="restart">Restart</button></div></main><script src="game.js"></script></body></html>'''
CSS='''*{box-sizing:border-box}body{background:#0f172a;color:#f1f5f9;font:16px system-ui,sans-serif;margin:0}main{max-width:520px;margin:auto;padding:1rem}canvas{display:block;max-width:100%;height:auto;border:2px solid #64748b}button{font:inherit;padding:.6rem;margin:.2rem}dialog::backdrop{background:rgba(2,6,23,.75)}#status{min-height:1.5em}'''
GLUE=r'''
const canvas=document.getElementById('game'),ctx=canvas.getContext('2d'),status=document.getElementById('status'),controls=document.getElementById('controls');
const speedControl=document.getElementById('speed'),timeScaler=createTimeScaler();
const reducedMotion=window.matchMedia?.('(prefers-reduced-motion: reduce)').matches===true;
speedControl.addEventListener('change',()=>{const value=Number(speedControl.value);if([1,.75,.5].includes(value))timeScaler.setScale(value);});
const shapes=[[[1,1,1,1]],[[1,1],[1,1]],[[0,1,0],[1,1,1]],[[1,0,0],[1,1,1]],[[0,0,1],[1,1,1]],[[0,1,1],[1,1,0]],[[1,1,0],[0,1,1]]];
const colors=['#38bdf8','#facc15','#c084fc','#fb923c','#60a5fa','#4ade80','#fb7185'];
const COLS=10,ROWS=20,TILE=30;
let gridCache=null;
try{gridCache=bakeToOffscreenCanvas(canvas.width,canvas.height,c=>drawDebugGrid(c,canvas.width,canvas.height,TILE,'rgba(255,255,255,.08)'));}catch(_){}
let board,piece,px,py,pieceId,score,lines,fallTime,fade,machine,shake,puffs,bus,effectsQueue,clearNotice,noticeTimer,noticeAge,fatal=false;
const gameOverDialog=createModalOverlay(document.getElementById('game-shell'),'Game over','Restart',()=>act('restart'));
function newPiece(){
 pieceId=Math.floor(randomFloat(0,shapes.length));piece=shapes[pieceId].map(row=>row.slice());px=Math.floor((COLS-piece[0].length)/2);py=0;
 if(!doesPieceFit(board,piece,px,py))machine.setState('gameover');
}
function initGame(){
 gameOverDialog.hide();board=Array.from({length:ROWS},()=>Array(COLS).fill(0));score=0;lines=0;fallTime=0;fade=createScreenFade();
 shake=createMicroShake();puffs=[];bus=createEventBus();effectsQueue=createWorkQueue(2,32);clearNotice='';noticeAge=0;noticeTimer=createTimer(1.5,()=>{clearNotice='';});
 bus.on('linesCleared',count=>{lines+=count;score+=count*count*100;clearNotice=`${count} ${count===1?'line':'lines'} cleared!`;noticeAge=0;noticeTimer.reset();shake.add(3);effectsQueue.push(()=>{puffs.push(...spawnDustPuffs(canvas.width/2,canvas.height-20,8,60));capArraySize(puffs,160);});});
 newPiece();
}
function lockPiece(){
 for(let r=0;r<piece.length;r++)for(let c=0;c<piece[r].length;c++)if(piece[r][c]){
  if(py+r<0){machine.setState('gameover');return;}
  board[py+r][px+c]=pieceId+1;
 }
 const cleared=clearFullLines(board);if(cleared)bus.emit('linesCleared',cleared);newPiece();
}
function stepDown(){if(doesPieceFit(board,piece,px,py+1)){py++;return true;}lockPiece();return false;}
function updatePlaying(dt){
 if(clearNotice)noticeAge=Math.min(1.5,noticeAge+dt);noticeTimer.update(dt);effectsQueue.flush();shake.update(dt);for(const p of puffs){p.life-=dt;p.x+=p.vx*dt;p.y+=p.vy*dt;p.radius+=p.growth*dt;}
 compactArrayInPlace(puffs,p=>p.life>0);
 fallTime+=dt;const speed=Math.max(.12,.65-Math.floor(lines/10)*.05);
 if(fallTime>=speed){fallTime=0;stepDown();}
}
machine=createGameStateMachine({
 playing:{enter:initGame,update:updatePlaying},playing_resume:{update:updatePlaying},paused:{},
 gameover:{enter(){fade.fadeOut(.4);gameOverDialog.show(`Game over — score ${score}`);},update(dt){fade.update(dt)}}
},'playing');
function act(action){
 if(fatal){if(action==='restart')window.location.reload();return;}
 if(action==='restart'){machine.setState('playing');return;}
 if(action==='pause'){if(machine.current()==='playing'||machine.current()==='playing_resume')machine.setState('paused');else if(machine.current()==='paused')machine.setState('playing_resume');return;}
 if(machine.current()!=='playing' && machine.current()!=='playing_resume')return;
 if(action==='left' && doesPieceFit(board,piece,px-1,py))px--;
 else if(action==='right' && doesPieceFit(board,piece,px+1,py))px++;
 else if(action==='down')stepDown();
 else if(action==='rotate'){const rotated=rotateMatrixCW(piece);if(doesPieceFit(board,rotated,px,py))piece=rotated;}
 else if(action==='drop'){while(doesPieceFit(board,piece,px,py+1))py++;lockPiece();fallTime=0;}
}
function clearCueWidth(){
 if(!clearNotice)return 0;
 return canvas.width*(reducedMotion?1:easeInOutCubic(Math.max(0,Math.min(1,noticeAge/.35))));
}
function render(){
 ctx.fillStyle='#172033';ctx.fillRect(0,0,canvas.width,canvas.height);
 const offset=shake.offset();ctx.save();ctx.translate(offset.x,offset.y);
 for(let r=0;r<ROWS;r++)for(let c=0;c<COLS;c++)if(board[r][c])drawStyledBox(ctx,c*TILE,r*TILE,TILE,TILE,colors[board[r][c]-1]);
 for(let r=0;r<piece.length;r++)for(let c=0;c<piece[r].length;c++)if(piece[r][c]&&py+r>=0)drawStyledBox(ctx,(px+c)*TILE,(py+r)*TILE,TILE,TILE,colors[pieceId]);
 if(gridCache)ctx.drawImage(gridCache,0,0);else drawDebugGrid(ctx,canvas.width,canvas.height,TILE,'rgba(255,255,255,.08)');
 for(const p of puffs){ctx.save();ctx.globalAlpha=easeCubicInOut(p.life/p.maxLife);ctx.fillStyle='#fef08a';ctx.beginPath();ctx.arc(p.x,p.y,p.radius,0,Math.PI*2);ctx.fill();ctx.restore();}
 ctx.restore();
 const cueWidth=clearCueWidth();if(cueWidth>0){ctx.fillStyle='#facc15';ctx.fillRect(0,canvas.height-6,cueWidth,6);}
 fade.draw(ctx,canvas.width,canvas.height);
 if(machine.current()==='paused')drawModalCard(ctx,canvas.width,canvas.height,'PAUSED','Press P or Pause to resume');
 status.textContent=`Score ${score} · Lines ${lines}`+(clearNotice?` · ${clearNotice}`:'')+(machine.current()==='paused'?' · Paused':machine.current()==='gameover'?' · Game over':'');
}
controls.addEventListener('click',e=>{const btn=e.target.closest('button[data-action]');if(btn&&controls.contains(btn))act(btn.dataset.action);});
window.addEventListener('keydown',e=>{if(['SELECT','INPUT','TEXTAREA'].includes(e.target?.tagName))return;if(e.target?.tagName==='BUTTON' && (e.code==='Space'||e.code==='Enter'))return;const keys={ArrowLeft:'left',ArrowRight:'right',ArrowDown:'down',ArrowUp:'rotate',Space:'drop',KeyP:'pause',KeyR:'restart'};
 const a=keys[e.code];if(a){e.preventDefault();if(!e.repeat||['left','right','down'].includes(a))act(a);}});
const fixedRunner=createFixedRunner(1/60,.05);let lastFrame=null;
const safeFrame=withErrorGuard(now=>{
 if(fatal)return;
 const elapsed=lastFrame===null?0:Math.max(0,(now-lastFrame)/1000);lastFrame=now;
 fixedRunner.step(elapsed,dt=>machine.update(timeScaler.apply(dt)));
 render();requestAnimationFrame(safeFrame);
},error=>{
 fatal=true;console.error('Falling blocks loop stopped:',error);
 status.textContent='The game stopped due to an error. Reload the page to restart.';
});
safeFrame(0);
'''


def build(workspace:Path)->RunResult:
    result=RunResult(ok=False,stage='validate',trace=['reviewed_falling_blocks_adapter'])
    try:
        order,code=reviewed_code();js=code+'\n'+GLUE;syntax=validate(js,'javascript')
        if syntax.status!='passed':raise ValueError('JavaScript syntax could not be verified: '+str(syntax))
        workspace.mkdir(parents=True,exist_ok=True);path=Path(tempfile.mkdtemp(prefix='falling-blocks-',dir=str(workspace)))
        for name,body in {'index.html':HTML,'style.css':CSS,'game.js':js}.items():(path/name).write_text(body,encoding='utf-8')
        result.project=SimpleNamespace(order=order);result.path,result.ok,result.stage=path,True,'assembled'
        result.trace.extend(['resolved reviewed dependencies','javascript syntax passed','behaviour not verified for this build','real browser not tested'])
        result.message=('Built a basic falling-block puzzle from reviewed text skills and adapter code. '
                        'Move, rotate and drop pieces to clear lines. JavaScript syntax passed; '
                        'this build was not behaviour-tested or tested in a real browser.')
    except (ValueError,OSError,UnicodeError) as exc:
        result.problems.append(str(exc));result.message='Could not assemble falling blocks: '+str(exc)
    return result
