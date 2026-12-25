// Functional Node/canvas stubs; no real browser, layout or touch-device claims.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Target{
 constructor(){this.listeners={};this.style={};this.children=[];this.textContent='';}
 addEventListener(n,fn){(this.listeners[n] ||= new Set()).add(fn)}
 removeEventListener(n,fn){this.listeners[n]?.delete(fn)}
 emit(n,e={}){for(const fn of [...(this.listeners[n]||[])])fn(e)}
 appendChild(el){this.children.push(el)}
 setPointerCapture(){} releasePointerCapture(){} remove(){} setAttribute(){} getBoundingClientRect(){return {left:0,top:0,width:116,height:116}}
}
const win=new Target(), canvas=new Target(),restart=new Target(),status=new Target(),touch=new Target(),sound=new Target(),pauseButton=new Target(),health=new Target(),healthFill=new Target(),perf=new Target(),perfButton=new Target(),lockButton=new Target(),modeButton=new Target(),selfCheck=new Target(),checkStatus=new Target();perf.hidden=true;
let radialGradients=0,cacheBlits=0,backgroundCanvases=0;
const c2d=new Proxy({drawImage(){cacheBlits++},measureText:()=>({width:80}),createRadialGradient(){radialGradients++;return {addColorStop(){}}}},{get:(o,k)=>o[k]||(()=>{}),set:(o,k,v)=>(o[k]=v,true)});
canvas.width=720;canvas.height=420;canvas.getContext=()=>c2d;
let tones=0,noises=0;
const param={setValueAtTime(){},exponentialRampToValueAtTime(){}};
win.AudioContext=class {constructor(){this.state='running';this.currentTime=0;this.sampleRate=8000;this.destination={};}
 createOscillator(){tones++;return {frequency:param,connect(){},start(){},stop(){}};}
 createGain(){return {gain:param,connect(){}};}
 createBuffer(_channels,n){return {getChannelData:()=>new Float32Array(n)}}
 createBufferSource(){noises++;return {connect(){},start(){}};}
};
const nodes={game:canvas,status,restart,touch,sound,pause:pauseButton,health,'health-fill':healthFill,perf,'perf-toggle':perfButton,'target-lock':lockButton,mode:modeButton,'self-check':selfCheck,'self-check-status':checkStatus};
let pad=null,perfNow=0;
const context=vm.createContext({console,performance:{now:()=>perfNow},window:win,navigator:{maxTouchPoints:1,getGamepads:()=>[pad]},document:{getElementById:id=>nodes[id],createElement:tag=>{if(tag==='canvas'){backgroundCanvases++;return {width:0,height:0,getContext:()=>c2d}}return new Target()}},
 requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}});
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context,{timeout:3000});
const run=x=>vm.runInContext(x,context,{timeout:5000});
const read=x=>vm.runInContext(x,context,{timeout:5000});
assert.equal(touch.children.length,5,'joystick and four touch controls');
selfCheck.emit('click');assert(checkStatus.textContent.includes('4/4 quick checks passed'),'self-check runs four isolated cases');
run('var savedRect=isPointInRect;isPointInRect=()=>false');selfCheck.emit('click');assert(checkStatus.textContent.includes('3/4 quick checks passed'),'self-check reports failing check');run('isPointInRect=savedRect');
run('let runnerTest=createTestRunner();runnerTest.test("bad",()=>{throw "failure"});runnerTest.test("async",()=>Promise.resolve());var runnerResult=runnerTest.run()');
assert.equal(read('runnerResult.failed'),2,'exceptions and asynchronous tests are not reported as passes');assert.throws(()=>run('runnerTest.test("",()=>{})'),/Invalid/);

assert(!read('isPointInRect(NaN,0,canvasPause)'),'invalid coordinates rejected');
let prevented=false;canvas.emit('pointerdown',{pointerType:'mouse',button:2,clientX:105,clientY:8,preventDefault(){prevented=true}});
assert(!read('paused')&&!prevented,'secondary click does not pause');
canvas.emit('pointerdown',{pointerType:'touch',clientX:105,clientY:8,preventDefault(){prevented=true}});
assert(read('paused')&&prevented,'canvas button pauses');canvas.emit('pointerdown',{pointerType:'touch',clientX:105,clientY:8,preventDefault(){}});
assert(!read('paused'),'canvas button resumes');

assert.equal(backgroundCanvases,1,'background cached once');
perfButton.emit('click');assert(!perf.hidden,'performance toggle reveals metrics');for(let i=0;i<40;i++){perfNow+=16.667;run('render()')}assert(perf.textContent.includes('FPS'),'frame rate estimate is reported');
assert.throws(()=>run('createPeriodicRunner(0,()=>{})'),/interval/);assert.throws(()=>run('createFpsMonitor(0)'),/alpha/);
assert.equal(backgroundCanvases,1,'background cached once');const initialBlits=cacheBlits;run('render();render()');assert(cacheBlits>=initialBlits+2,'cached background is rendered');assert.equal(backgroundCanvases,1,'render does not rebuild background');
pauseButton.emit('click');assert(read('paused'),'pause button pauses scene');
const pausedElapsed=read('elapsed');run('scenes.update(.05)');assert.equal(read('elapsed'),pausedElapsed,'paused scene does not update gameplay');
pauseButton.emit('click');assert(!read('paused'),'pause button resumes scene');
run('scenes.update(.05)');assert(read('elapsed')>pausedElapsed,'gameplay resumes');
pauseButton.emit('click');restart.emit('click');assert(!read('paused'),'restart clears pause');

assert.equal(read('pickWeightedEntry([{weight:0},{weight:2,item:"yes"}],()=>0).item'),'yes','zero weights cannot be chosen');
assert.equal(read('pickWeightedEntry([{weight:Infinity}],()=>0)'),null,'nonfinite weights ignored');
assert.throws(()=>run('pickWeightedEntry([{weight:1}],()=>1)'),/random/);
run('resetGame();var savedRandom=Math.random;Math.random=()=>0;spawnWaveEnemy({wave:1,index:0,count:3});Math.random=()=>.999;spawnWaveEnemy({wave:1,index:1,count:3});Math.random=savedRandom');
assert.equal(read('enemies[0].type'),'grunt');assert.equal(read('enemies[1].type'),'armored');
run('resetGame();waves={wave:()=>1,update:()=>false};player.x=360;player.y=210;spawnWaveEnemy({wave:1,index:0,count:2});spawnWaveEnemy({wave:1,index:1,count:2});');
assert.equal(read('enemyRegistry.values().length'),2,'spawned enemies are registered');
lockButton.emit('click');run('update(.01)');const firstId=read('lockedId');assert(firstId!==null,'lock acquires a target');
run('player.x=100;update(.01)');assert.equal(read('lockedId'),firstId,'lock persists as nearest enemy changes');
run('enemyRegistry.get(lockedId).hp=0;update(.01)');assert.equal(read('enemyRegistry.get('+firstId+')'),null,'defeated enemy is removed');
run('update(.01)');assert.notEqual(read('lockedId'),firstId,'lock reacquires another target');
lockButton.emit('click');assert.equal(read('lockedId'),null,'disabling lock clears selection');
run('resetGame()');assert.equal(read('enemyRegistry.values().length'),0,'restart clears registry');
// Health kits are ECS entities with bounded count, expiration and collection.
run('resetGame();player.lives=3;dropHealth(player.x,player.y)');assert.equal(read('collectibles.query("position","healthKit").length'),1);
run('updateHealthKits(.01)');assert.equal(read('player.lives'),4,'kit restores one life');assert.equal(read('collectibles.query().length'),0,'collected kit is removed');
run('player.lives=5;dropHealth(player.x,player.y);updateHealthKits(.01)');assert.equal(read('collectibles.query().length'),1,'full health does not waste a kit');
run('updateHealthKits(10)');assert.equal(read('collectibles.query().length'),0,'uncollected kits expire');
run('for(let i=0;i<10;i++)dropHealth(0,0)');assert.equal(read('collectibles.query().length'),8,'kit count is capped');
assert.throws(()=>run('collectibles.addComponent(999,"position",{})'),/Unknown/);
run('resetGame();player.lives=4;defeatedCount=3;waves={wave:()=>1,update:()=>false};enemies=[{x:80,y:80,vx:0,vy:0,maxSpeed:0,radius:10,hp:0,boss:false}];update(.01)');
assert.equal(read('collectibles.query("position","healthKit").length'),1,'fourth defeated enemy drops a kit when injured');
run('resetGame()');assert.equal(read('collectibles.query().length'),0,'restart clears kits');
// Survival is opt-in and starts with a bounded encounter director.
run('resetGame()');assert.equal(read('mode'),'classic');modeButton.emit('click');assert.equal(read('mode'),'classic','preference waits for restart');
restart.emit('click');assert.equal(read('mode'),'survival');run('var originalHitPlayer=hitPlayer;hitPlayer=()=>{};for(let i=0;i<100;i++)update(.05);hitPlayer=originalHitPlayer');
assert(read('director.wave()')>0,'survival starts encounters');assert(read('enemies.length+spawnPending.length')<=24,'survival enemy count is capped');
run('render()');assert(status.textContent.includes('Survival · Encounter'),'survival status identifies mode');
run('let directorProbe=createEncounterDirector({startBudget:5,budgetGrowth:10,cooldownSec:1,maxBudget:20});directorProbe.update(100,0)');
assert.equal(read('directorProbe.budget()'),20,'budget growth capped');
assert.throws(()=>run('createEncounterDirector({cooldownSec:0})'),/Invalid/);assert.throws(()=>run('directorProbe.update(-1,0)'),/Invalid/);
assert.equal(read('directorProbe.trySpawnEncounter((spent,wave)=>spent).wave'),1);assert.equal(read('directorProbe.trySpawnEncounter()'),null,'cooldown blocks immediate respawn');
modeButton.emit('click');restart.emit('click');assert.equal(read('mode'),'classic','classic mode remains available');
// Swift enemies pursue directly; armored enemies retreat when the player is close.
run(`waves={wave:()=>1,update:()=>false};player.x=350;player.y=210;
enemies=[{x:200,y:210,vx:0,vy:0,maxSpeed:80,radius:10,hp:100,type:'swift'},
{x:390,y:210,vx:0,vy:0,maxSpeed:40,radius:10,hp:100,type:'armored'}];update(.05)`);
assert(read('enemies[0].x')>200,'swift enemy chases');
assert(read('enemies[1].x')>390,'armored enemy retreats');
run(`resetGame();waves={wave:()=>1,update:()=>false};player.x=600;player.y=300;
enemies=[{x:100,y:100,vx:0,vy:0,maxSpeed:50,radius:10,hp:100,type:'flocker'},
{x:120,y:100,vx:0,vy:0,maxSpeed:50,radius:10,hp:100,type:'flocker'}];update(.05)`);
assert(read('enemies[0].vx')!==0 && read('enemies[1].vx')!==0,'flock moves with bounded steering');
assert(read('Math.hypot(enemies[0].vx,enemies[0].vy)')<=50.001,'flocking speed is capped');

run(`resetGame();waves={wave:()=>1,update:()=>false};player.x=600;player.y=300;
enemies=[{x:100,y:100,vx:0,vy:0,maxSpeed:50,radius:10,hp:100,type:'scout',waypoints:[{x:150,y:100}],wpIdx:0},
{x:100,y:200,vx:0,vy:0,maxSpeed:50,radius:10,hp:100,type:'roamer',wanderAngle:0,wanderTimer:1}];update(.05)`);
assert(read('enemies[0].x')>100,'distant scout patrols');assert(read('enemies[1].x')>100,'distant roamer wanders');
run('enemies[1].x=-20;update(.05)');assert(read('enemies[1].x')>=read('enemies[1].radius'),'roamer remains inside arena');

run(`resetGame();waves={wave:()=>1,update:()=>false};
enemies=[{x:110,y:100,vx:0,vy:0,maxSpeed:1,radius:2,hp:50,boss:false}];
bullets.push(bulletPool.acquire({x:100,y:100,vx:380,vy:0,life:1,radius:1,damage:14}));update(.05)`);
assert.equal(read('enemies[0].hp'),36,'substepping detects a small target between frame endpoints');
assert.equal(read('effectsQueue.pending()'),1,'projectile impact schedules particles');
run('let effectCalls=[];particles.emit=(...args)=>effectCalls.push(args);update(.01)');assert.equal(read('effectCalls.length'),1,'next update emits queued impact particles');
run('for(let i=0;i<60;i++)queueEffect(i,0,3,"red")');assert.equal(read('effectsQueue.pending()'),48,'visual backlog is bounded');
run('update(.01)');assert.equal(read('effectsQueue.pending()'),44,'per-update work is bounded');
assert.throws(()=>run('createBudgetQueue(0)'),/Invalid/);assert.throws(()=>run('effectsQueue.flush(-1)'),/Invalid/);
run('resetGame()');assert.equal(read('effectsQueue.pending()'),0,'restart drops stale effects');

run(`let blocked={x:barriers[0].x+24,y:barriers[0].y+24,radius:10,vx:10,vy:0};actorAgainstBarriers(blocked)`);
assert(!read('projectileHitsBarrier({x:blocked.x,y:blocked.y,radius:10})'),'actor is pushed outside solid barrier');
assert.throws(()=>run('resolveAabbStatic({x:0,y:0,width:NaN,height:2},{x:0,y:0,width:2,height:2})'),/Invalid/);
assert.throws(()=>run('resolveAabbStatic({x:0,y:0,width:0,height:2},{x:0,y:0,width:2,height:2})'),/Invalid/);
run(`for(let i=0;i<40;i++){const rock={x:100,y:100,width:48,height:48};
 const body={x:96+i%32,y:98+(i*7)%32,width:12,height:12,vx:1,vy:2};
 resolveAabbStatic(body,rock);
 if(body.x<rock.x+rock.width && body.x+body.width>rock.x && body.y<rock.y+rock.height && body.y+body.height>rock.y)throw Error('AABB pushout failed');}`);

run(`let approaching={x:100,y:100,vx:100,vy:0};steerAvoidObstacles(approaching,[{x:150,y:100,radius:16}],64,240,.05)`);
assert.notEqual(read('approaching.vy'),0,'steering responds to obstacle ahead');
run(`resetGame();waves={wave:()=>1,update:()=>false};enemies=[{x:600,y:300,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false}];
let blockedShot=bulletPool.acquire({x:barriers[0].x-4,y:barriers[0].y+24,vx:380,vy:0,life:1,radius:2,damage:14});bullets.push(blockedShot);update(.05)`);
assert(!read('bullets.includes(blockedShot)'),'projectiles stop on barriers');
assert.throws(()=>run('createSpatialHash(0)'),/Invalid/);
run(`let hash=createSpatialHash(16),large={x:0,y:0,radius:60},probeBullet={x:55,y:0,radius:2};hash.insert(large);hash.insert(large)`);
assert.equal(read('hash.query(probeBullet).length'),1,'large multi-cell object is found once');
assert.throws(()=>run('hash.insert({x:0,y:0,radius:-1})'),/Invalid/);
run(`let broad=createSpatialHash(32),sample=[];
for(let i=0;i<80;i++){let o={x:(i*137)%400-40,y:(i*79)%300-30,radius:(i*17)%75};sample.push(o);broad.insert(o)}
for(const a of sample){const candidates=new Set(broad.query(a));for(const b of sample){
 if(a!==b && circleOverlap(a,b) && !candidates.has(b))throw Error('broad phase missed an overlapping circle');}}`);

assert.throws(()=>run('substepMotion({x:0,y:0},.1,0)'),/Invalid/);
assert.throws(()=>run('substepMotion({x:0,y:0,vx:Infinity},.1,4)'),/Invalid/);
run('let stopped={x:0,y:0,vx:10,vy:0};substepMotion(stopped,1,2,()=>false)');assert.equal(read('stopped.x'),2,'callback can stop substeps early');
run('resetGame()');

assert.deepEqual(JSON.parse(run('JSON.stringify(applyDeadzone({x:0,y:0},0))')),{x:0,y:0});
assert.throws(()=>run('applyDeadzone({x:1,y:0},1)'),/deadzone/);
const stick=touch.children[0];let joystickX=read('player.x');
stick.emit('pointerdown',{pointerId:44,clientX:58,clientY:58,preventDefault(){}});
stick.emit('pointermove',{pointerId:44,clientX:80,clientY:58});run('update(.05)');
assert(read('player.x')>joystickX && read('player.x')<joystickX+8,'partial joystick gives partial speed');
win.emit('blur');joystickX=read('player.x');run('update(.05)');assert.equal(read('player.x'),joystickX,'blur releases joystick');
run('resetGame()');
run('resetGame();for(let i=0;i<11;i++)update(.05)');
assert.equal(read('waves.wave()'),1);assert(read('spawnPending.length')>0,'wave spawns are staggered');
run('enemies=[];update(.05)');assert.equal(read('waves.wave()'),1,'pending spawns prevent a new wave');
run('waves={wave:()=>3,update:()=>false};enemies=[];update(.05)');assert.notEqual(read('outcome'),'won','pending spawns prevent premature victory');
run('resetGame()');

run(`let separationCalls=0;const separateOriginal=applySeparation;
applySeparation=(...args)=>{separationCalls++;return separateOriginal(...args)};
resetGame();waves=createWaveSpawner(1,0,()=>{},0);
enemies=[{x:100,y:100,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false},
{x:105,y:100,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false}];update(.05);`);
assert(read('separationCalls')>=2,'each enemy applies separation');
run(`resetGame();waves={wave:()=>1,update:()=>false};enemies=[
{x:100,y:100,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false},
{x:100,y:100,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false}];update(.01)`);
assert(read('Math.hypot(enemies[0].x-enemies[1].x,enemies[0].y-enemies[1].y)')>=19.999,'coincident enemy centers are separated');
run(`let ballA={x:0,y:0,radius:5,vx:1,vy:0},ballB={x:0,y:0,radius:5,vx:-1,vy:0};resolveCircleBounce(ballA,ballB,1)`);
assert.equal(read('ballA.x'),-5);assert.equal(read('ballB.x'),5);assert(read('ballA.vx')<0 && read('ballB.vx')>0,'coincident bounce exchanges velocities');
run(`resetGame();waves={wave:()=>1,update:()=>false};enemies=[{x:player.x,y:player.y,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false}];update(.01)`);
assert.equal(read('player.lives'),4,'contact damages player');
assert(read('Math.hypot(player.x-enemies[0].x,player.y-enemies[0].y)')>=21.999,'contact separates player and enemy');


run('resetGame()');
run(`resetGame();let bulletArray=bullets;let recycled=bulletPool.acquire({x:10,y:10,vx:0,vy:0,life:0,radius:1,damage:1,stale:true});bullets.push(recycled);update(.01)`);
assert.equal(read('bulletPool.activeCount()'),0,'expired projectile returned to pool');assert(read('bullets===bulletArray'),'projectiles compacted in place');
run(`let reused=bulletPool.acquire({x:1,y:1,vx:0,vy:0,life:1,radius:1,damage:1})`);
assert(read('recycled===reused'),'projectile record reused');assert.equal(read('reused.stale'),undefined,'pooled record reset removes stale fields');
run('resetGame()');
assert.equal(tones,0,'audio is not created before opt-in');sound.emit('click');assert.equal(sound.textContent,'Sound: on');
run('for(let i=0;i<100;i++)update(1/60)');assert(tones>0,'opt-in plays firing sounds');
run('for(const enemy of enemies)enemy.hp=0;update(.05)');assert(noises>0,'defeated enemy plays noise');
sound.emit('click');assert.equal(sound.textContent,'Sound: off');run('resetGame()');
let x=read('player.x');
win.emit('keydown',{code:'KeyD',repeat:false,preventDefault(){}});run('update(.05)');
assert(read('player.x')>x,'keyboard movement');
win.emit('blur');x=read('player.x');run('update(.05)');assert.equal(read('player.x'),x,'blur releases movement');
const right=touch.children[2];right.emit('pointerdown',{pointerId:42,preventDefault(){}});
x=read('player.x');run('update(.05)');assert(read('player.x')>x,'touch movement');
win.emit('pointerup',{pointerId:42});x=read('player.x');run('update(.05)');assert.equal(read('player.x'),x,'touch release outside control');
pad={axes:[1,0],buttons:[]};x=read('player.x');run('update(.05)');assert(read('player.x')>x,'gamepad moves player');
pad={axes:[.05,0],buttons:[]};x=read('player.x');run('update(.05)');assert.equal(read('player.x'),x,'gamepad deadzone prevents drift');pad=null;
run('player.x=721; update(.01)');assert.equal(read('player.x'),0,'wrap movement');
run('resetGame(); for(let i=0;i<40;i++)update(1/60)');
assert.equal(read('waves.wave()'),1);assert(read('enemies.length')>0);
run('for(let i=0;i<30;i++)update(1/60)');
assert(read('weapon.state().ammo')<18 || read('combo.score()')>0,'automatic gun fired');
run('resetGame(); hitPlayer(); hitPlayer()');assert.equal(read('player.lives'),4,'invulnerability prevents repeat damage');run('render()');assert.equal(healthFill.style.width,'80%','health bar tracks remaining lives');
run('for(let i=0;i<70;i++)update(1/60); hitPlayer()');assert.equal(read('player.lives'),3,'invulnerability expires');
run('resetGame();powerups.activate("spread",1);update(.05)');assert(read('powerups.isActive("spread")'));
run('hostile=[{x:player.x+30,y:player.y,radius:3,life:1}]');run('render()');assert(status.textContent.includes('Incoming projectile!'),'nearby hostile warning shown');
run('hostile=[];render()');assert(!status.textContent.includes('Incoming projectile!'),'warning clears when danger passes');
const gradientCount=radialGradients;run('render()');assert(radialGradients>=gradientCount+2,'powerup glow and vignette drawn');assert(status.textContent.includes(`Enemies ${read('enemies.length')}`),'HUD displays enemy count');
run('for(let i=0;i<22;i++)update(.05)');assert(!read('powerups.isActive("spread")'),'powerup expires');
// Exercise boss phases, radial attack and homing update through the game loop.
run(`resetGame(); waves=createWaveSpawner(1,0,()=>{},0); enemies=[{x:100,y:100,vx:0,vy:0,maxSpeed:1,radius:26,hp:30,maxHp:180,boss:true,phases:createBossPhaseController(),shotTimer:0}]; update(.05)`);
assert.equal(read('enemies[0].phases.phase()'),3);assert(read('hostile.length')>0,'boss emits radial bullets');
assert(read('hostile.some(b=>b.homing)'),'late-phase boss emits homing missiles');run('update(.05); render()');
run('resetGame(); invuln=createInvulnTimer(0); for(let i=0;i<5;i++)hitPlayer();render()');
assert.equal(read('outcome'),'lost');assert(status.textContent.includes('Game over'));
run('resetGame(); for(let i=0;i<1600 && outcome==="playing";i++){update(.05); for(const e of enemies)e.hp=0; player.lives=5;} render()');
assert.equal(read('outcome'),'won','wave progression ends in victory after wave 3');
assert(read('combo.score()')>0,'kills award score');assert(status.textContent.includes('You win'));
restart.emit('click');assert.equal(read('outcome'),'playing');
console.log('Arena shooter movement, touch, waves, projectiles, boss, win/loss passed');
