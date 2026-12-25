// Functional integration in a tiny DOM stub; this is not a browser test.
const fs = require('fs'), vm = require('vm'), assert = require('assert');
class Element {
  constructor() { this.textContent = ''; this.style = {}; this.children = []; this.listeners = {}; }
  appendChild(el) { this.children.push(el); }
  setAttribute() {}
  addEventListener(type, fn) { this.listeners[type] = fn; }
  removeEventListener(type, fn) { if(this.listeners[type]===fn) delete this.listeners[type]; }
  setPointerCapture() {}
  releasePointerCapture() {}
  contains() { return true; }
}
const elements = Object.fromEntries(['board','status','title','instructions','controls','select','flag'].map(id=>[id,new Element()]));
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
} else if (process.argv[3] === 'minesweeper') {
  run('action("select")');assert.notEqual(run('outcome()'),'lose','first reveal is safe');assert.equal(run('mines.flat().filter(v=>v===-1).length'),10,'ten mines placed');
  run('action("undo")');assert.equal(run('mines'),null,'undo first reveal restores ungenerated board');
  run('action("redo")');assert.notEqual(run('mines'),null,'redo restores same minefield');
  run('resetGame(); action("flag")');assert(run('flags[0][0]'));run('action("undo")');assert(!run('flags[0][0]'));run('action("redo")');assert(run('flags[0][0]'));
  run('resetGame();mines=Array.from({length:8},(_,r)=>Array.from({length:8},(_,c)=>r*8+c<10?-1:0));action("select");render()');assert.equal(run('outcome()'),'lose');
  assert(elements.status.textContent.includes('Mine hit'));run('action("undo")');assert.equal(run('outcome()'),'playing');
  run('resetGame();mines=Array.from({length:8},(_,r)=>Array.from({length:8},(_,c)=>r*8+c<10?-1:0));revealed=Array.from({length:8},(_,r)=>Array.from({length:8},(_,c)=>r*8+c>=10));revealed[7][7]=false;cursor={r:7,c:7};action("select");render()');
  assert.equal(run('outcome()'),'win');assert(elements.status.textContent.includes('Cleared'));
  run('resetGame();mines=Array.from({length:8},(_,r)=>Array.from({length:8},(_,c)=>r*8+c<10?-1:0));revealed=Array.from({length:8},(_,r)=>Array.from({length:8},(_,c)=>r*8+c>=11));cursor={r:0,c:0};action("select")');assert.equal(run('outcome()'),'lose','mine is loss even when reveal count equals win threshold');
} else {
  assert.equal(run('allGoalsCovered(goals,crates)'),false);
  run('action("right")'); assert.equal(run('allGoalsCovered(goals,crates)'),true);
  assert(elements.status.textContent.includes('Puzzle complete'));
  run('action("undo")'); assert.equal(run('allGoalsCovered(goals,crates)'),false);
  run('action("redo")'); assert.equal(run('allGoalsCovered(goals,crates)'),true);
  run('action("undo");action("up")');assert.equal(run('history.canRedo()'),false,'new move clears redo');
  assert.throws(()=>run('createArchCommandHistory(0)'),/Invalid/);
  run('let h=createArchCommandHistory(2), n=0;for(let i=0;i<3;i++)h.execute({do(){n++},undo(){n--}})');
  assert.equal(run('h.undo()'),true);assert.equal(run('h.undo()'),true);assert.equal(run('h.undo()'),false);assert.equal(run('n'),1,'oldest command evicted');
  run('let broken=createArchCommandHistory();broken.execute({do(){},undo(){throw Error("failed undo")}})');
  assert.throws(()=>run('broken.undo()'),/failed undo/);assert.equal(run('broken.canUndo()'),true,'failed undo preserves history');

  run('action("restart"); action("up"); action("up")');
  assert.equal(run('player.r'),1,'walls prevent leaving grid'); assert.equal(run('moves'),1);
  const before = run('JSON.stringify(snapshot())');
  handlers.keydown({code:'ArrowDown',repeat:false,preventDefault(){}});
  assert.notEqual(run('JSON.stringify(snapshot())'),before,'keyboard dispatch moves');
}
// A board swipe drives the same game actions as buttons and keyboard.
run('resetGame()');
if (process.argv[3]==='2048') run('board=[[2,2,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]];score=0;spawn=()=>{}');
const boardEl=elements.board, pointer=(id,x,y)=>({pointerId:id,clientX:x,clientY:y,pointerType:'touch'});
boardEl.listeners.pointerdown(pointer(1,10,10));
boardEl.listeners.pointerup(pointer(2,90,10)); // Another finger cannot finish it.
boardEl.listeners.pointerup(pointer(1,90,10));
if(process.argv[3]==='2048') assert.equal(run('board[0][3]'),4,'right swipe merges');
else if(process.argv[3]==='match3'||process.argv[3]==='minesweeper') assert.equal(run('cursor.c'),1,'right swipe moves cursor');
else assert.equal(run('allGoalsCovered(goals,crates)'),true,'right swipe moves crate');
run('resetGame()');const beforeCancel=run(process.argv[3]==='2048'?'JSON.stringify(board)':(process.argv[3]==='match3'||process.argv[3]==='minesweeper')?'JSON.stringify(cursor)':'JSON.stringify(snapshot())');
boardEl.listeners.pointerdown(pointer(7,10,10));boardEl.listeners.pointercancel(pointer(7,10,10));boardEl.listeners.pointerup(pointer(7,90,10));
assert.equal(run(process.argv[3]==='2048'?'JSON.stringify(board)':(process.argv[3]==='match3'||process.argv[3]==='minesweeper')?'JSON.stringify(cursor)':'JSON.stringify(snapshot())'),beforeCancel,'cancelled swipe does nothing');
const temp=new Element();context.temp=temp;
run('var disposeSwipe=createSwipeDetector(temp,()=>{},20)');assert(temp.listeners.pointercancel);run('disposeSwipe()');assert.deepEqual(Object.keys(temp.listeners),[],'cleanup removes every handler');
assert(handlers.keydown && elements.controls.listeners.click);
console.log(process.argv[3] + ' grid-game Node stub passed');
