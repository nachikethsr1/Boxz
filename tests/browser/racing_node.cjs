// Node stubs exercise movement/logic only; not real browser or physical device.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Target{constructor(){this.listeners={};this.style={};this.children=[];this.textContent='';}addEventListener(n,fn){(this.listeners[n] ||= new Set()).add(fn)}removeEventListener(n,fn){this.listeners[n]?.delete(fn)}emit(n,e={}){for(const fn of [...(this.listeners[n]||[])])fn(e)}appendChild(el){this.children.push(el)}setPointerCapture(){}remove(){}}
const win=new Target(),canvas=new Target(),restart=new Target(),status=new Target(),touch=new Target(),perf=new Target();
const c2d=new Proxy({},{get:(o,k)=>o[k]||(()=>{}),set:(o,k,v)=>(o[k]=v,true)});canvas.width=720;canvas.height=480;canvas.getContext=()=>c2d;
const nodes={game:canvas,status,restart,touch,perf};let perfNow=0;let offscreenCreated=0;
class StubImage {set src(value){this.onload();}}
const context=vm.createContext({console,window:win,Image:StubImage,setTimeout,clearTimeout,document:{getElementById:id=>nodes[id],createElement:tag=>{if(tag==='canvas'){offscreenCreated++;return {width:0,height:0,getContext:()=>c2d};}return new Target()}},performance:{now:()=>perfNow},requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}});
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context,{timeout:3000});
const run=x=>vm.runInContext(x,context,{timeout:5000});const read=x=>vm.runInContext(x,context,{timeout:5000});
assert.equal(touch.children.length,4);
assert.equal(canvas.width,720);win.devicePixelRatio=2;win.emit('resize');assert.equal(canvas.width,1440);assert.equal(canvas.height,960);
assert.equal(canvas.style.height,'auto','responsive aspect ratio preserved');assert.throws(()=>run('resizeHiDpiCanvas(canvas,0,10)'),/Invalid/);
run('stopCanvasResize()');win.devicePixelRatio=1;win.emit('resize');assert.equal(canvas.width,1440,'resize cleanup detaches listener');

assert.equal(offscreenCreated,1,'static track cached once');
for(let i=0;i<40;i++){perfNow+=16.667;run('render()')};assert(perf.textContent.includes('FPS'),'frame counter displayed');
assert.throws(()=>run('createIntervalTask(0,()=>{})'),/interval/);
assert.equal(run('createIntervalTask(1,()=>{})(NaN)'),false,'invalid time rejected');
run('player.angle=0;player.vx=0;player.vy=100');assert.equal(read('sidewaysSpeed(player)'),100,'lateral speed measures drift');
assert(Math.abs(read('slipAngle(player)')-Math.PI/2)<1e-8,'sideways velocity shows right-angle slip');
run('render()');assert(status.textContent.includes('90° slip'),'drift slip angle is displayed');
run('player.vx=-100;player.vy=0');assert.equal(read('slipAngle(player)'),0,'reverse motion is aligned');
run('player.vx=0;player.vy=100');
run('update(.05)');assert.equal(read('skids.toArray().length'),2,'drifting leaves two wheel marks');
assert(read('skids.toArray()[0].y')!==read('skids.toArray()[1].y'),'wheel marks have distinct positions');
run('resetGame()');assert.equal(read('skids.toArray().length'),0,'restart clears skid marks');
assert.throws(()=>run('createRingBuffer(0)'),/positive integer/);
run('let ring=createRingBuffer(2);ring.push(1);ring.push(2);ring.push(3)');
assert.equal(read('JSON.stringify(ring.toArray())'),'[2,3]','ring preserves latest values in order');
run('ring.clear()');assert.equal(read('ring.toArray().length'),0,'ring clears');
let x=read('player.x');win.emit('keydown',{code:'KeyW',repeat:false,preventDefault(){}});run('for(let i=0;i<60;i++)update(1/60)');
assert(read('player.x')>x,'keyboard accelerates');assert(read('trail.toArray().length')<=12,'trail bounded');assert(read('displaySpeed')>0,'speed display follows car');assert(read('playerLap.state().nextCp')>0,'checkpoint reached');
win.emit('keyup',{code:'KeyW'});let angle=read('player.angle');
win.emit('keydown',{code:'KeyD',repeat:false,preventDefault(){}});run('for(let i=0;i<25;i++)update(1/60)');win.emit('blur');assert.notEqual(read('player.angle'),angle,'steering turns car');
restart.emit('click');const up=touch.children[2];up.emit('pointerdown',{pointerId:11,preventDefault(){}});x=read('player.x');run('for(let i=0;i<30;i++)update(1/60)');assert(read('player.x')>x,'touch accelerates');win.emit('pointerup',{pointerId:11});
run('render()');assert(status.textContent.includes('Lap'));
// World constraints and surface physics must be applied in the integrated loop.
run('player.x=-20; player.vx=-100; update(.05)');assert(read('player.x')>=read('player.radius'));
assert(read('getSurfaceModifier("grass").speedMult')<read('getSurfaceModifier("asphalt").speedMult'));
// Checkpoint ordering: wrong checkpoint cannot count; three ordered laps win.
run('resetGame(); player.x=checkpoints[3].x;player.y=checkpoints[3].y;checkCheckpoint(player,playerLap)');assert.equal(read('playerLap.state().nextCp'),0);
run('for(let lap=0;lap<3;lap++)for(const cp of checkpoints){player.x=cp.x;player.y=cp.y;checkCheckpoint(player,playerLap)} update(.01);render()');
assert.equal(read('outcome'),'won');assert(status.textContent.includes('You win'));
restart.emit('click');run('for(let i=0;i<7200 && outcome==="playing";i++)update(1/60)');
assert.equal(read('outcome'),'lost','AI can complete three laps and win');
assert(read('rivalLap.state().finished'),'AI follows ordered checkpoints');
win.emit('keydown',{code:'KeyR',preventDefault(){}});assert.equal(read('outcome'),'playing');
console.log('Racing input, steering, surfaces, AI, ordered laps and win checks passed');

// Heading interpolation takes the short path across the -pi/pi seam.
run('resetGame();displayHeading=Math.PI-.05;player.angle=-Math.PI+.05;update(.05);render()');
assert(Math.abs(read('displayHeading'))>3,'heading interpolation avoids a full rotation');
assert(status.textContent.includes('Heading'), 'heading is shown in the HUD');

assert.equal(read('approachZero(-3,80,.05)'),0,'coasting friction stops without reversing');
run('let coasting=car(300,90);coasting.baseSpeed=170;coasting.vx=80;moveCar(coasting,0,0,.05)');
assert(read('coasting.vx')<80 && read('coasting.vx')>=0,'released throttle decelerates the car');
