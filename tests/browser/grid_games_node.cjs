// Functional integration in a tiny DOM stub; this is not a browser test.
const fs = require('fs'), vm = require('vm'), assert = require('assert');
class Element {
  constructor() { this.textContent = ''; this.style = {}; this.children = []; this.listeners = {}; }
  appendChild(el) { this.children.push(el); }
  setAttribute() {}
  addEventListener(type, fn) { this.listeners[type] = fn; }
  contains() { return true; }
}
const elements = Object.fromEntries(['board','status','title','instructions','controls','select'].map(id=>[id,new Element()]));
const handlers = {};
const context = vm.createContext({console, document:{getElementById:id=>elements[id], createElement:()=>new Element()},
  window:{addEventListener:(type,fn)=>{handlers[type]=fn;}}});
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context, {timeout:3000});
const run = code => vm.runInContext(code,context,{timeout:3000});
if (process.argv[3] === '2048') {
  // Each directional transform must merge exactly once and update score.
  for (const [dir, initial, expected] of [
    ['left',  [[2,2,2,2],[0,0,0,0],[0,0,0,0],[0,0,0,0]], [4,4,0,0]],
    ['right', [[2,2,2,2],[0,0,0,0],[0,0,0,0],[0,0,0,0]], [0,0,4,4]],
    ['up',    [[2,0,0,0],[2,0,0,0],[2,0,0,0],[2,0,0,0]], [4,4,0,0]],
    ['down',  [[2,0,0,0],[2,0,0,0],[2,0,0,0],[2,0,0,0]], [0,0,4,4]]
  ]) {
    run(`resetGame(); board = ${JSON.stringify(initial)}; score=0; spawn = () => {}; move('${dir}')`);
    const actual = dir === 'left' || dir === 'right' ? run('JSON.stringify(board[0])') : run('JSON.stringify(board.map(row=>row[0]))');
    assert.deepEqual(JSON.parse(actual), expected); assert.equal(run('score'),8);
    run('action("undo")'); assert.deepEqual(JSON.parse(run('JSON.stringify(board)')),initial);
    run('action("redo")'); assert.equal(run('score'),8);
  }
  run('resetGame(); board = [[2,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]]; move("left")');
  assert.equal(run('history.canUndo()'),false,'no-op is not added to history');
  run('board = [[2,4,2,4],[4,2,4,2],[2,4,2,4],[4,2,4,2]]; render()');
  assert(elements.status.textContent.includes('No moves left'));
  run('board[0][0]=2048; render()'); assert(elements.status.textContent.includes('2048 reached'));
} else if (process.argv[3] === 'match3') {
  assert.equal(run('findMatchRuns(board).length'),0,'initial grid has no pre-existing match');
  assert.equal(run('hasPossibleMove()'),true,'initial grid has a legal swap');
  const before = run('JSON.stringify(board)');
  run('cursor={r:0,c:1}; action("select"); cursor={r:1,c:1}; action("select")');
  assert(run('score') >= 30, 'matching swap scores');
  assert.equal(run('findMatchRuns(board).length'),0,'cascades resolve');
  run('action("undo")'); assert.equal(run('JSON.stringify(board)'),before);
  run('action("redo")'); assert(run('score') >= 30);
  run('action("restart"); cursor={r:0,c:0}; action("select"); cursor={r:4,c:4}; action("select")');
  assert.equal(run('history.canUndo()'),false,'nonadjacent swap is rejected');
  // A pathological source always producing the same tile must not hang cascades.
  run('action("restart"); randomFloat = () => 0; cursor={r:0,c:1}; action("select"); cursor={r:1,c:1}; action("select")');
  assert.equal(run('findMatchRuns(board).length'),0,'cascade guard restores a stable board');
} else {
  assert.equal(run('allGoalsCovered(goals,crates)'),false);
  run('action("right")'); assert.equal(run('allGoalsCovered(goals,crates)'),true);
  assert(elements.status.textContent.includes('Puzzle complete'));
  run('action("undo")'); assert.equal(run('allGoalsCovered(goals,crates)'),false);
  run('action("redo")'); assert.equal(run('allGoalsCovered(goals,crates)'),true);
  run('action("restart"); action("up"); action("up")');
  assert.equal(run('player.r'),1,'walls prevent leaving grid'); assert.equal(run('moves'),1);
  const before = run('JSON.stringify(snapshot())');
  handlers.keydown({code:'ArrowDown',repeat:false,preventDefault(){}});
  assert.notEqual(run('JSON.stringify(snapshot())'),before,'keyboard dispatch moves');
}
assert(handlers.keydown && elements.controls.listeners.click);
console.log(process.argv[3] + ' grid-game Node stub passed');
