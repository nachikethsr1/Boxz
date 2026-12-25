// Node DOM/canvas stubs: logic tests, not a real browser or device.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Target{constructor(){this.listeners={};this.textContent='';}addEventListener(n,f){(this.listeners[n] ||= new Set()).add(f)}removeEventListener(n,f){this.listeners[n]?.delete(f)}emit(n,e={}){for(const f of [...(this.listeners[n]||[])])f(e)}contains(){return true}setPointerCapture(){}}
const win=new Target(),canvas=new Target(),status=new Target(),controls=new Target();canvas.width=640;canvas.height=480;
canvas.getBoundingClientRect=()=>({left:10,top:20,width:320,height:240});
canvas.getContext=()=>new Proxy({},{get:(o,k)=>o[k]||(()=>{}),set:(o,k,v)=>(o[k]=v,true)});
const saved=new Map();const localStorage={getItem:k=>saved.get(k)||null,setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)};
const nodes={game:canvas,status,controls};const context=vm.createContext({console,localStorage,window:win,document:{getElementById:id=>nodes[id],createElement:()=>({width:0,height:0,getContext:()=>canvas.getContext()})},requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}});
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context,{timeout:3000});
const run=x=>vm.runInContext(x,context,{timeout:3000});const read=x=>vm.runInContext(x,context,{timeout:3000});
assert.equal(read('bricks.length'),32);assert(!read('launched'));let x=read('paddle.x');
win.emit('keydown',{code:'ArrowRight',repeat:false,preventDefault(){}});run('update(.05)');assert(read('paddle.x')>x);win.emit('blur');
canvas.emit('pointerdown',{clientX:170,clientY:80,pointerId:1});assert(Math.abs(read('paddle.x')-270)<.001,'scaled pointer mapping');
canvas.emit('pointerdown',{clientX:300,clientY:80,pointerId:2});assert(Math.abs(read('paddle.x')-270)<.001,'second pointer does not steal control');
win.emit('pointermove',{pointerId:1,clientX:100,clientY:80});run('update(.01)');assert(Math.abs(read('paddle.x')-130)<.001,'active pointer movement is tracked');
canvas.emit('lostpointercapture',{pointerId:1});assert.equal(read('pointerTracker.count()'),1,'lost capture removes its pointer');
win.emit('blur');assert.equal(read('pointerTracker.count()'),0,'blur releases all tracked pointers');
let menuPrevented=false;canvas.emit('contextmenu',{preventDefault(){menuPrevented=true}});assert(menuPrevented,'context menu blocked on game canvas');

run('action("launch")');assert(read('launched'));
run('ballAnim.update(.13)');assert.equal(read('ballAnim.frameIndex()'),1,'ball sprite animation advances');run('render()');
run('action("pause");let pausedBall=JSON.stringify(ball),pausedPaddle=paddle.x;update(.05);render()');
assert(read('pause.isPaused()'));assert.equal(read('JSON.stringify(ball)'),read('pausedBall'),'pause freezes ball');
canvas.emit('pointerdown',{clientX:300,clientY:80,pointerId:1});assert.equal(read('paddle.x'),read('pausedPaddle'),'pointer cannot move paddle while paused');
win.emit('pointerup',{pointerId:1});assert(status.textContent.includes('Paused'));win.emit('keydown',{code:'KeyP',repeat:false,preventDefault(){}});assert(!read('pause.isPaused()'),'P resumes');
run('action("pause");resetGame()');assert(!read('pause.isPaused()'),'restart clears pause');run('action("launch")');
run('let bursts=0;const originalBurst=particles.burst;particles.burst=(...args)=>{bursts++;originalBurst(...args)}');
// A fast ball travels through a brick in a single tick; swept ray must catch it.
run(`bricks=[{x:100,y:100,width:68,height:20,alive:true,color:'red'}, {x:500,y:100,width:68,height:20,alive:true,color:'red'}];rebuildGrid();
 ball={x:130,y:155,vx:0,vy:-1200,spin:0};launched=true;update(.05);`);
assert.equal(read('bursts'),1,'brick destruction emits particles');assert(!read('bricks[0].alive'),'swept collision prevents tunneling');assert(read('ball.vy')>0,'brick collision reflects velocity');assert.equal(read('gameState.get().score'),100);
assert(read('hitstop.active()'),'brick hit triggers hitstop');run('let frozenBall=JSON.stringify(ball);update(.01)');assert.equal(read('JSON.stringify(ball)'),read('frozenBall'),'hitstop freezes movement');assert.equal(JSON.parse(saved.get('boxz-brick-breaker-v1')).best,100,'high score saved');
// If starting overlapped and traveling inward, the MTV pushes it outside and reflects it.
run(`bricks=[{x:100,y:100,width:68,height:20,alive:true,color:'red'},{x:500,y:100,width:68,height:20,alive:true,color:'red'}];rebuildGrid();
 hitstop=createHitstop();ball={x:134,y:124,vx:0,vy:-100,spin:0};update(.01);`);
assert(!read('bricks[0].alive'));assert(read('ball.vy')>0);
// Paddle rebound and spin should preserve finite speed.
run('resetGame(); launched=true; ball={x:310,y:430,vx:0,vy:300,spin:0};update(.05)');
assert(read('ball.vy')<0,'paddle rebounds upward');assert(Number.isFinite(read('ball.vx')));assert(read('paddleSpring.scale().scaleX')>1,'paddle squashes on impact');
run('let spinning={vx:100,vy:50,spin:1};const initialSpeed=Math.hypot(spinning.vx,spinning.vy);for(let i=0;i<100;i++)applyBallSpin(spinning,.8,.01)');
assert(Math.abs(read('Math.hypot(spinning.vx,spinning.vy)-initialSpeed'))<1e-8,'spin rotates without injecting energy');
run('resetGame()');assert.equal(read('gameState.get().best'),200,'high score survives restart');assert.equal(read('gameState.get().score'),0);
saved.set('boxz-brick-breaker-v1','broken JSON');run('resetGame()');assert.equal(read('gameState.get().best'),0,'invalid saves fall back safely');
localStorage.setItem=()=>{throw Error('storage disabled')};
run('resetGame(); launched=true; ball.x=300;ball.y=479;ball.vx=0;ball.vy=250;update(.05)');assert.equal(read('gameState.get().lives'),2);assert(!read('launched'));assert(read('hitFlash.on()'),'losing a life triggers flash');
run('launched=true;gameState.loseLife();ball.x=300;ball.y=479;ball.vx=0;ball.vy=250;update(.05);render()');assert.equal(read('outcome'),'lost');assert(status.textContent.includes('Game over'));
run('resetGame(); bricks=[{x:100,y:100,width:68,height:20,alive:true,color:"red"}];rebuildGrid();launched=true;ball={x:130,y:155,vx:0,vy:-1200,spin:0};update(.05);render()');assert.equal(read('outcome'),'won');assert(status.textContent.includes('You win'));
// Tracker cleanup removes global listeners and returns defensive copies.
const extra=new Target();context.extra=extra;run('let trackerCopy=createPointerTracker(extra)');
extra.emit('pointerdown',{pointerId:22,clientX:10,clientY:20});run('trackerCopy.get(22).x=999');
assert.equal(read('trackerCopy.get(22).x'),10,'pointer snapshots cannot mutate tracker state');
run('trackerCopy.destroy()');assert.equal(read('trackerCopy.count()'),0);
extra.emit('pointerdown',{pointerId:23,clientX:2,clientY:2});assert.equal(read('trackerCopy.count()'),0,'destroy removes listeners');
console.log('Brick breaker controls, swept collisions, spin, paddle, score, win and loss passed');
