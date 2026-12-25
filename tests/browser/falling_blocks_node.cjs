const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Target{constructor(){this.listeners={};this.textContent='';this.style={};this.children=[];this.open=false;}addEventListener(n,f){this.listeners[n]=f;}removeEventListener(n){delete this.listeners[n]}contains(){return true}setAttribute(n){if(n==='open')this.open=true}removeAttribute(n){if(n==='open')this.open=false}append(...children){this.children.push(...children)}appendChild(child){this.children.push(child)}showModal(){this.open=true}close(){this.open=false}focus(){}remove(){}}
const win=new Target(),canvas=new Target(),status=new Target(),controls=new Target(),speed=new Target(),shell=new Target();
const c2d=new Proxy({},{get:(o,k)=>o[k]||(()=>{}),set:(o,k,v)=>(o[k]=v,true)});canvas.width=300;canvas.height=600;canvas.getContext=()=>c2d;
const nodes={game:canvas,status,controls,speed,'game-shell':shell};let cacheCount=0;const context=vm.createContext({console,window:win,document:{getElementById:id=>nodes[id],createElement:tag=>{const el=new Target();if(tag==='canvas'){cacheCount++;el.getContext=()=>c2d;}return el;}},requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}});
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context,{timeout:3000});
const run=x=>vm.runInContext(x,context,{timeout:3000});const read=x=>vm.runInContext(x,context,{timeout:3000});
assert.equal(read('machine.current()'),'playing');assert.equal(cacheCount,1,'grid is cached once');assert(read('gridCache!==null'));run('render();render()');assert.equal(cacheCount,1,'render reuses static grid');assert.throws(()=>run('bakeToOffscreenCanvas(0,10,()=>{})'),/Invalid/);
speed.value='0.5';speed.listeners.change();assert.equal(read('timeScaler.apply(1)'),.5,'slow mode scales gameplay time');
assert.throws(()=>run('timeScaler.setScale(NaN)'),/Invalid/);assert.throws(()=>run('timeScaler.apply(-1)'),/Invalid/);
run('timeScaler.hitstop(.1)');assert.equal(read('timeScaler.apply(.05)'),0);assert.equal(read('timeScaler.apply(.05)'),0);assert.equal(read('timeScaler.apply(1)'),.5);
speed.value='1';speed.listeners.change();const x=read('px');
win.listeners.keydown({code:'ArrowLeft',repeat:false,preventDefault(){}});assert.equal(read('px'),x-1);
run('piece=[[1,1,1]];px=3;py=0;act("rotate")');assert.equal(read('piece.length'),3,'piece rotates');
run('act("pause")');const y=read('py');run('machine.update(5)');assert.equal(read('py'),y,'pause freezes falling');
run('act("pause"); machine.update(.7)');assert(read('py')>y,'resuming continues without reset');
run('act("restart"); board[19]=Array(10).fill(1);board[19][4]=0; piece=[[1]];px=4;py=18;pieceId=0;act("drop")');
assert.equal(read('lines'),1);assert.equal(read('score'),100);assert.equal(read('effectsQueue.pending()'),1,'line-clear effect is queued');
run('render();machine.update(0)');assert(status.textContent.includes('1 line cleared!'),'line-clear message shown');assert(read('puffs.length')>0,'line-clear event emits particles');
run('act("pause");machine.update(5)');assert.equal(read('clearNotice'),'1 line cleared!','pause freezes feedback timer');run('act("pause");machine.update(1.5)');assert.equal(read('clearNotice'),'','feedback expires');
assert.throws(()=>run('createTimer(0,()=>{})'),/Invalid/);assert.throws(()=>run('noticeTimer.update(-1)'),/Invalid/);

run('for(let i=0;i<40;i++)bus.emit("linesCleared",1)');assert.equal(read('effectsQueue.pending()'),32,'effect backlog is bounded');
run('machine.update(0)');assert.equal(read('effectsQueue.pending()'),30,'only two effect batches execute per frame');
run('act("pause");machine.update(1)');assert.equal(read('effectsQueue.pending()'),30,'pause freezes queued effects');
run('act("pause");for(let i=0;i<15;i++)machine.update(0)');assert.equal(read('puffs.length'),160,'particle count is bounded');
assert.throws(()=>run('capArraySize([], -1)'),/Invalid/);
assert.throws(()=>run('createWorkQueue(0)'),/Invalid/);
assert.throws(()=>run('effectsQueue.push(1)'),/function/);

run('render(); for(let i=0;i<90;i++)machine.update(1/60)');assert.equal(read('puffs.length'),0,'expired particles are compacted');assert.equal(read('board[19].reduce((a,b)=>a+b,0)'),0,'full line clears');
run('act("restart"); board[0]=Array(10).fill(1);newPiece()');assert.equal(read('machine.current()'),'gameover','blocked spawn ends game');assert(read('gameOverDialog.el.open'),'game-over dialog opens');
run('machine.update(.5);render()');assert(status.textContent.includes('Game over'));
run('act("restart")');assert(!read('gameOverDialog.el.open'),'restart closes dialog');assert.equal(read('machine.current()'),'playing');assert.equal(read('score'),0);
assert(controls.listeners.click && win.listeners.keydown);
console.log('Falling blocks movement, rotation, pause, lines, game-over and restart passed');
