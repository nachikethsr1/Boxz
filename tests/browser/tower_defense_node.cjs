// Functional stub tests. Canvas, input, requestAnimationFrame are not a browser.
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const context2d = new Proxy({}, {get:(o,k)=>o[k]||(()=>{}),set:(o,k,v)=>(o[k]=v,true)});
const handlers = {}, canvas = {width:720,height:400,getContext:()=>context2d,
  getBoundingClientRect:()=>({left:10,top:20,width:360,height:200}),
  addEventListener:(n,f)=>handlers['canvas_'+n]=f};
const elements = {game:canvas,status:{textContent:''}, upgrade:{addEventListener:(n,f)=>handlers.upgrade=f},restart:{addEventListener:(n,f)=>handlers.restart=f}};
const context = vm.createContext({console,document:{getElementById:id=>elements[id]},
  window:{addEventListener:(n,f)=>handlers[n]=f},requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}});
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'),context,{timeout:3000});
const read=exp=>vm.runInContext(exp,context,{timeout:3000});
const run=exp=>vm.runInContext(exp,context,{timeout:3000});
assert.equal(read('economy.balance()'),120);
assert.throws(()=>run('createWaveSpawner(0,1,()=>{})'),/Invalid/);
assert.throws(()=>run('createWaveSpawner(1,-1,()=>{})'),/Invalid/);
run('let waveCalls=0;let probe=createWaveSpawner(2,1,()=>waveCalls++,1)');
assert.equal(read('probe.update(0,NaN)'),false);assert.equal(read('probe.update(1,1)'),false);
run('probe.update(0,.5)');assert.equal(read('waveCalls'),2,'edition wave emits expected initial count');

run('chooseTile(2,2)'); assert.equal(read('towers.length'),0,'cannot build on path');
handlers.canvas_pointerdown({clientX:10+((2*80+40)/2),clientY:20+((1*80+40)/2)});
assert.equal(read('towers.length'),1, 'pointer mapping builds on scaled canvas');
assert.equal(read('economy.balance()'),60);
run('chooseTile(2,1)');assert.equal(read('towers.length'),1,'select existing tower');
handlers.upgrade();assert.equal(read('selected.level'),2);assert.equal(read('economy.balance()'),10);
handlers.upgrade();assert.equal(read('selected.level'),2,'insufficient money blocks upgrade');
run('for (let i=0;i<60;i++) update(1/60)');
assert.equal(read('waves.wave()'),1);assert(read('enemies.length')>0);
run('for(let i=0;i<180;i++) update(1/60)');
assert(read('towers[0].cooldown')>0 || read('shots.length')>0 || read('score')>0,'tower targets and fires');
run('render()');assert(elements.status.textContent.includes('Wave'));
handlers.restart();assert.equal(read('towers.length'),0);assert.equal(read('lives'),5);
// Force an enemy to cross the exit to exercise base damage and loss.
run('enemies=[{x:731,y:200,waypointIdx:0,speed:100,progress:0,hp:1,maxHp:1,vx:100,vy:0,flash:createHitFlash()}]; lives=1; update(.05)');
assert.equal(read('outcome'),'lost');assert.equal(read('lives'),0);
handlers.restart();
// A deterministic complete playthrough with two towers, no injected rewards.
run('chooseTile(1,1); chooseTile(4,1); for(let i=0;i<18000 && outcome==="playing";i++) update(1/60)');
assert.equal(read('outcome'),'won', 'two towers can clear all three waves');
assert.equal(read('waves.wave()'),3);assert(read('score')>0);
handlers.keydown({code:'KeyR',preventDefault(){}}); assert.equal(read('outcome'),'playing');
console.log('Tower defense placement, upgrades, waves, win/loss, pointer and rendering checks passed');
