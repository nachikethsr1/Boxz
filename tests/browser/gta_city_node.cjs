// Node DOM/canvas stub integration checks. Not a real browser or visual test.
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const canvasContext = new Proxy({}, {get(target, key) { return target[key] || (()=>{}); }, set(target, key, value) { target[key]=value; return true; }});
const canvas = {width:800,height:600,getContext:()=>canvasContext};
const status = {textContent:''};
const handlers = {};
const context = vm.createContext({
  console, Math, Number, Object,
  document:{getElementById: id => id === 'city' ? canvas : status},
  window:{addEventListener:(name, fn)=>{(handlers[name] ||= new Set()).add(fn);},
    removeEventListener:(name, fn)=>{if (handlers[name]) handlers[name].delete(fn);}},
  requestAnimationFrame:()=>{}
});
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context, {timeout:3000});
const read = expression => vm.runInContext(expression, context, {timeout:3000});
const exec = code => vm.runInContext(code, context, {timeout:3000});
const fire = (name, code) => {for (const fn of [...(handlers[name] || [])]) fn({code, repeat:false, preventDefault(){}});};
assert.equal(read('city.length'),6);
assert.equal(read('city[0][0].type'),'intersection');
assert.equal(read('player.state'),'on_foot');
let x = read('player.x');
fire('keydown', 'KeyD'); exec('step(0.05)'); fire('keyup', 'KeyD');
assert(read('player.x') > x, 'keyboard movement advances player');
// The selected vector-normalization skill is actually called for walking.
exec('globalThis.normalizeCalls = 0; const originalNormalize = vec2Normalize; vec2Normalize = v => { normalizeCalls++; return originalNormalize(v); };');
fire('keydown', 'KeyD'); fire('keydown', 'KeyS'); exec('step(0.05)');
fire('keyup', 'KeyD'); fire('keyup', 'KeyS');
assert(read('normalizeCalls') > 0, 'walking uses the reviewed normalization skill');
exec('interact()');
assert.equal(read('player.state'),'driving');
assert.equal(read('car.driverId'),read('player.id'));
x = read('car.x');
fire('keydown', 'KeyW'); exec('step(0.05)'); fire('keyup', 'KeyW');
assert(read('car.x') > x, 'car accelerates and moves');
assert.equal(read('player.x'),read('car.x'));
exec('interact()');
assert.equal(read('player.state'),'on_foot');
assert.equal(read('car.driverId'),null);
exec('player.x = 450; player.y = 450; step(0)');
assert.equal(read('mission.status'),'completed');
assert.equal(read('player.money'),100);
exec('step(0)');
assert.equal(read('player.money'),100, 'mission pays once');
exec('resetGame(); player.x = 190; player.y = 250;');
fire('keydown', 'KeyD'); exec('step(0.05)'); fire('keyup', 'KeyD');
assert.equal(read('player.x'),190, 'body extent collision blocks overlap with building');
exec('resetGame();');
assert.equal(read('mission.status'),'active');
assert.equal(read('player.money'),0);
assert.equal(read('player.state'),'on_foot');
assert(status.textContent.includes('Money'));
assert(handlers.keydown.size && handlers.keyup.size && handlers.blur.size);
// Blur must release all movement even if keyup never arrives.
fire('keydown', 'KeyD'); fire('blur'); x = read('player.x'); exec('step(0.05)');
assert.equal(read('player.x'), x, 'blur releases the mapped controls');
for (let i = 0; i < 4; i++) exec('resetGame()');
assert.equal(handlers.keyup.size, 1, 'reset removes old input listeners');
console.log('Node integration passed: city, walk, enter, drive, exit, goal, collision and reset.');
