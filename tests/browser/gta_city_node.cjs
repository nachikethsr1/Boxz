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
  window:{addEventListener:(name, fn)=>{handlers[name]=fn;}},
  requestAnimationFrame:()=>{}
});
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context, {timeout:3000});
const read = expression => vm.runInContext(expression, context, {timeout:3000});
const exec = code => vm.runInContext(code, context, {timeout:3000});
assert.equal(read('city.length'),6);
assert.equal(read('city[0][0].type'),'intersection');
assert.equal(read('player.state'),'on_foot');
let x = read('player.x');
exec("keys.d = true; step(0.05); keys.d = false;");
assert(read('player.x') > x, 'keyboard movement advances player');
exec('interact()');
assert.equal(read('player.state'),'driving');
assert.equal(read('car.driverId'),read('player.id'));
x = read('car.x');
exec("keys.w = true; step(0.05); keys.w = false;");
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
exec('resetGame(); player.x = 199; player.y = 250; keys.d = true; step(0.05);');
assert.equal(read('player.x'),199, 'building centre-point collision blocks movement');
exec('resetGame();');
assert.equal(read('mission.status'),'active');
assert.equal(read('player.money'),0);
assert.equal(read('player.state'),'on_foot');
assert(status.textContent.includes('Money'));
assert(handlers.keydown && handlers.keyup && handlers.blur);
console.log('Node integration passed: city, walk, enter, drive, exit, goal, collision and reset.');
