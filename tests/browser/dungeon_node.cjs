// Node stubs only: not a browser, canvas, visual or touchscreen test.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Target{constructor(){this.listeners={};this.style={};this.children=[];this.textContent='';}addEventListener(n,fn){(this.listeners[n] ||= new Set()).add(fn)}removeEventListener(n,fn){this.listeners[n]?.delete(fn)}emit(n,e={}){for(const fn of [...(this.listeners[n]||[])])fn(e)}appendChild(el){this.children.push(el)}setPointerCapture(){}setAttribute(){}remove(){}}
const win=new Target(),canvas=new Target(),restart=new Target(),status=new Target(),touch=new Target(),seed=new Target(),save=new Target(),load=new Target();seed.value='boxz';
let gradients=0,composites=0,texts=0,strokes=0;
const c2d=new Proxy({createRadialGradient(){gradients++;return {addColorStop(){}}},createLinearGradient(){gradients++;return {addColorStop(){}}},drawImage(){composites++;},fillText(){texts++;},stroke(){strokes++;}},
 {get:(o,k)=>o[k]||(()=>{}),set:(o,k,v)=>(o[k]=v,true)});canvas.width=640;canvas.height=480;canvas.getContext=()=>c2d;
const storage=new Map();win.localStorage={setItem:(k,v)=>storage.set(k,v),getItem:k=>storage.get(k)||null,removeItem:k=>storage.delete(k)};
const nodes={game:canvas,status,restart,touch,seed,save,load};
const context=vm.createContext({console,window:win,document:{getElementById:id=>nodes[id],createElement:tag=>tag==='canvas'?{width:0,height:0,getContext:()=>c2d}:new Target()},requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}});
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context,{timeout:3000});
const run=x=>vm.runInContext(x,context,{timeout:10000});const read=x=>vm.runInContext(x,context,{timeout:10000});
assert.equal(touch.children.length,1,'one D-pad container');assert.equal(touch.children[0].children.length,9,'D-pad has a three by three layout');assert.equal(read('level.stage'),1);
assert(gradients>0&&composites>0,'lighting layers are invoked');
assert.equal(read('floorScenes.currentName()'),'floor-1');
run('levels.goTo(1);loadLevel();let caveUpdates=0,caveDraws=0;fogBands.update=()=>caveUpdates++;fogBands.draw=()=>caveDraws++');
assert.equal(read('floorScenes.currentName()'),'floor-2');run('update(.01);render()');assert.equal(read('caveUpdates'),1);assert.equal(read('caveDraws'),1,'cave scene runs effects');
run('levels.goTo(0);loadLevel()');assert.equal(read('floorScenes.currentName()'),'floor-1');
assert.throws(()=>run('floorScenes.switchTo("missing")'),/not found/);assert.equal(read('floorScenes.currentName()'),'floor-1','bad scene does not disturb active scene');

assert(read('findBfsPath(grid,player,level.goal).length')>1,'exit is reachable');
assert.throws(()=>run('getActiveChunkKeys(0,0,Infinity)'),/Invalid/);assert.throws(()=>run('getActiveChunkKeys(0,0,17)'),/Invalid/);
assert(read(`(() => {for(let x=0;x<960;x+=31)for(let y=0;y<640;y+=37){
  const cam={x,y},view={x:x-320,y:y-240,width:640,height:480};
  for(let ax=0;ax<960;ax+=47)for(let ay=0;ay<640;ay+=51){
   const actor={x:ax,y:ay,width:32,height:32};
   if(cullVisibleEntities([actor],view,0).length&&!activeActors([actor],cam).length)return false;
  }}return true;})()`),'chunk prefilter preserves all visible boundary actors');

assert(read('fog[player.row][player.col]')===2,'player reveals tiles');
// Pointer cancellation, blur, and short taps are represented safely.
const dpadRight=touch.children[0].children[5];
dpadRight.emit('pointerdown',{pointerId:11,preventDefault(){}});win.emit('pointercancel',{pointerId:11});
assert(read('dpad.state().right'),'short tap is buffered until handled');run('dpad.endFrame()');assert(!read('dpad.state().right'),'cancel releases held direction');
dpadRight.emit('pointerdown',{pointerId:12,preventDefault(){}});win.emit('blur');assert(!read('dpad.state().right'),'blur clears pending and held directions');

// Main-view clicks use a different camera interface without revealing unexplored tiles.
canvas.getBoundingClientRect=()=>({left:0,top:0,width:640,height:480});
run('guard.alive=false;let mainNeighbor=getOpenNeighbors(grid,player.col,player.row)[0]');
let mainPoint=read('({x:320+(mainNeighbor.c-player.col)*TILE,y:240+(mainNeighbor.r-player.row)*TILE})');
canvas.emit('pointerdown',{clientX:mainPoint.x,clientY:mainPoint.y});assert(read('route.length')>1,'main view selects explored neighbor');
run('waypoint=null;route=[];fog[mainNeighbor.r][mainNeighbor.c]=0');
canvas.emit('pointerdown',{clientX:mainPoint.x,clientY:mainPoint.y});assert.equal(read('waypoint'),null,'main view refuses unexplored tile');
run('resetGame()');
// Minimap pointer conversion and route use only explored floor tiles.
run(`guard.alive=false;let mapNeighbor=getOpenNeighbors(grid,player.col,player.row)[0];
 let mx=MAP_X+((mapNeighbor.c+.5)*TILE-Math.round(mapCamera.x))*MAP_SCALE;
 let my=MAP_Y+((mapNeighbor.r+.5)*TILE-Math.round(mapCamera.y))*MAP_SCALE;
 waypointAt(mx,my)`);
assert(read('route.length')>1,'minimap chooses a reachable waypoint');
run('move(mapNeighbor.c-player.col,mapNeighbor.r-player.row)');assert.equal(read('waypoint'),null,'waypoint clears on arrival');
run('resetGame()');
run(`let hidden=getOpenNeighbors(grid,player.col,player.row)[0];fog[hidden.r][hidden.c]=0;
 waypointAt(MAP_X+((hidden.c+.5)*TILE-Math.round(mapCamera.x))*MAP_SCALE,MAP_Y+((hidden.r+.5)*TILE-Math.round(mapCamera.y))*MAP_SCALE)`);
assert.equal(read('waypoint'),null,'unexplored tiles cannot be selected');assert.equal(read('route.length'),0,'unexplored path is not exposed');
run('resetGame()');
assert.throws(()=>run('drawEditionTilemap(null,[[0]],0,{x:0,y:0,viewW:10,viewH:10},()=>{})'),/Invalid/);
let restored=0;context.testCtx={save(){},translate(){},restore(){restored++}};
assert.throws(()=>run('withCamera(testCtx,{x:0,y:0},()=>{throw Error("draw")})'),/draw/);assert.equal(restored,1,'camera restores context after an error');

assert.equal(read('findWeightedPath([[1,9,1],[1,1,1]],{col:0,row:0},{col:2,row:0}).cost'),5,'weighted route prefers lower total cost');
assert.equal(read('findWeightedPath([[Infinity]],{col:0,row:0},{col:0,row:0}).path.length'),0,'blocked endpoint rejected');
assert.equal(read('findWeightedPath([[1]],{col:-1,row:0},{col:0,row:0}).path.length'),0,'out-of-bounds endpoint rejected');
assert.throws(()=>run('findWeightedPath([[1,-1]],{col:0,row:0},{col:1,row:0})'),/non-negative/);
assert.throws(()=>run('findWeightedPath([[1],[1,2]],{col:0,row:0},{col:0,row:1})'),/rectangular/);
assert.equal(read('findBfsPath([[1,0]],{col:0,row:0},{col:1,row:0}).length'),0,'blocked starting cell is rejected');
assert.equal(read('bfsPath([], {c:0,r:0},{c:0,r:0}).length'),0,'empty grid rejected');
assert.equal(read('bfsPath([[1,0]],{c:0,r:0},{c:1,r:0}).length'),0,'blocked start rejected');
assert.equal(read('bfsPath([[0],[0,0]],{c:0,r:0},{c:0,r:1}).length'),0,'ragged grid rejected');
assert.equal(read('bfsPath([[0,1],[0,0]],{c:0,r:0},{c:1,r:1}).length'),3,'path around wall');
assert.equal(read('findBfsPath([[0]],{col:-1,row:0},{col:0,row:0}).length'),0,'out of range start is rejected');
assert.equal(read('buildFlowField([[0]],-1,0)[0][0].dx'),0,'invalid flow target returns neutral field');
assert.equal(read('hasLineOfSightGrid([[0]],0,0,3,0,32)'),false,'line of sight cannot leave grid');
assert.equal(read('hasLineOfSightGrid([[0]],0,0,0,0,0)'),false,'zero samples are rejected');
// Idle guards patrol only walkable neighboring tiles and have bounded vision.
run(`grid=Array.from({length:2},()=>Array(8).fill(0));player={col:7,row:1,hp:5};
guard={col:0,row:0,hp:2,alive:true,engaged:false,patrolStep:0};
memory=createTargetMemory(4);alert=createAlertMeter(80,40);guardTurn()`);
assert.equal(read('guard.col'),1,'idle guard patrols a neighboring open tile');
assert.equal(read('guard.row'),0);assert(!read('guard.engaged'),'distant player does not alert guard');
run('resetGame()');
// A guard with a remembered but occluded target actually uses weighted search.
run(`let weightedCalls=0; const originalWeighted=findWeightedPath;
findWeightedPath=(...args)=>{weightedCalls++;return originalWeighted(...args)};
grid=[[0,1,0],[0,0,0],[0,0,0]];player={col:2,row:0,hp:5};
guard={col:0,row:0,hp:2,alive:true,engaged:true};noise=()=>0;
memory=createTargetMemory(4);memory.see(2,0);alert=createAlertMeter(80,40);
guardTurn();`);
assert.equal(read('weightedCalls'),1,'guard searches using weighted route');
assert.equal(read('guard.row'),1,'guard follows route around obstruction');
run('resetGame()');
// Generate a variety of seeds and prove both floors have walkable routes and separate guards.
run(`for(let i=0;i<100;i++)for(let stage=1;stage<=2;stage++){
 let f=makeLevel('seed-'+i,stage),path=findBfsPath(f.grid,f.start,f.goal);
 if(path.length<2||countReachableTiles(f.grid,f.start.col,f.start.row)<2)throw Error('unreachable');
 if(f.spawn.col===f.start.col&&f.spawn.row===f.start.row)throw Error('guard on start');
 if(f.spawn.col===f.goal.col&&f.spawn.row===f.goal.row)throw Error('guard on exit');
 if(!findBfsPath(f.grid,f.start,f.spawn).length)throw Error('guard unreachable');
 if(f.gems.length>5)throw Error('too many gems');
 for(const g of f.gems){
  if(f.grid[g.row]?.[g.col]!==0||!findBfsPath(f.grid,f.start,g).length)throw Error('unreachable gem');
  if((g.col===f.start.col&&g.row===f.start.row)||(g.col===f.goal.col&&g.row===f.goal.row)||(g.col===f.spawn.col&&g.row===f.spawn.row))throw Error('gem conflicts with marker');
 }
}`);
run(`const originalBsp=generateBspDungeon;generateBspDungeon=()=>({rooms:[{x:1,y:1,w:5,h:5},{x:3,y:3,w:5,h:5}],corridors:[]})`);
assert.throws(()=>run('makeLevel("overlap",1)'),/room overlap/,'overlapping generated rooms rejected');
run('generateBspDungeon=originalBsp');
run('let gemPathCalls=0;const originalGemPath=bfsPath;bfsPath=(...a)=>{gemPathCalls++;return originalGemPath(...a)};makeLevel("gem-check",1)');assert(read('gemPathCalls')>0,'gem placement checks BFS reachability');
run('let caveCalls=0;const originalCave=smoothCaveGrid;smoothCaveGrid=(...a)=>{caveCalls++;return originalCave(...a)};makeLevel("cave-test",2)');assert.equal(read('caveCalls'),2,'second floor uses cave smoothing');
assert.equal(read('JSON.stringify(makeLevel("repeat",1))'),read('JSON.stringify(makeLevel("repeat",1))'),'seed and gems are deterministic');
// Collect an actual gem by moving onto it; the optional score resets correctly.
assert(read('gems.length')>0,'test seed has at least one gem');
run(`let chosen=gems[0];let neighbor=getOpenNeighbors(grid,chosen.col,chosen.row).find(p=>!(p.c===level.goal.col&&p.r===level.goal.row));
player.col=neighbor.c;player.row=neighbor.r;guard.alive=false;move(chosen.col-player.col,chosen.row-player.row)`);
assert.equal(read('gemsCollected'),1,'stepping onto a gem collects it');
run('let values=[1,2,3,4];let removed=removeWhere(values,n=>n%2===0)');assert.equal(read('removed'),2);assert.equal(read('JSON.stringify(values)'), '[1,3]', 'in-place filtering preserves surviving order');
run('resetGame()');assert.equal(read('gemsCollected'),0,'restart resets gem score');
const before=read('JSON.stringify(grid)');seed.value='different seed';restart.emit('click');assert.notEqual(read('JSON.stringify(grid)'),before,'changing seed changes dungeon');
// Keyboard input does not steal the seed field's R key.
seed.value='input test';seed.emit('focus');win.emit('keydown',{code:'KeyW',target:seed,repeat:false,preventDefault(){}});const oldPlayer=read('JSON.stringify(player)');run('update(.05)');assert.equal(read('JSON.stringify(player)'),oldPlayer,'typing in the seed field does not move the player');seed.emit('blur');win.emit('keydown',{code:'KeyR',target:seed,repeat:false,preventDefault(){throw Error('seed input intercepted')}});
assert.notEqual(read('JSON.stringify(grid)'),read('JSON.stringify(makeLevel("input test",1).grid)'));
// Follow actual BFS paths on both floors, suppressing guard interference for path testing.
run(`for(let stage=0;stage<2;stage++){
 guard.alive=false;
 const path=findBfsPath(grid,player,level.goal);
 for(let i=1;i<path.length;i++)move(path[i].col-player.col,path[i].row-player.row);
}`);
assert.equal(read('outcome'),'won');run('render()');assert(status.textContent.includes('escaped'));
save.emit('click');seed.value='other';restart.emit('click');load.emit('click');
assert.equal(read('level.stage'),2,'load restores saved floor');assert.equal(read('activeSeed'),'different seed','save uses seed that generated level');
assert.equal(read('player.col'),read('level.start.col'),'loading returns to the entrance');
run('let futureRejected=false;try{migrateSaveData({version:9},1)}catch(_){futureRejected=true}');assert(read('futureRejected'),'future save version rejected');
storage.set('boxz-dungeon-v1',JSON.stringify({version:99,seed:'a',stage:1}));load.emit('click');assert(read('notice').includes('No valid'));
storage.set('boxz-dungeon-v1','not json');load.emit('click');assert(read('notice').includes('No valid'));
restart.emit('click');
// A directly adjacent guard damages the hero when alerted; moving into it attacks.
run(`let p=findBfsPath(grid,player,level.goal);guard.col=p[1].col;guard.row=p[1].row;guard.hp=2;guard.alive=true;guard.engaged=true;memory.see(player.col,player.row);alert.update(true,2);`);
const hp=read('player.hp');run('guardTurn()');assert.equal(read('player.hp'),hp-1);
run(`let beamCalls=0;const originalBeam=drawVisionCone;drawVisionCone=(...args)=>{beamCalls++;return originalBeam(...args)};fog[guard.row][guard.col]=2;render()`);
assert(read('beamCalls')>0,'guard draws beam when player is seen');
const oldTexts=texts,oldStrokes=strokes;run('render()');assert(texts>oldTexts,'damage floating text rendered');assert(strokes>oldStrokes,'directional damage indicator rendered');
run('update(1)');const expiredTexts=texts,expiredStrokes=strokes;run('render()');assert.equal(texts,expiredTexts,'floating text expires');assert.equal(strokes,expiredStrokes,'damage indicator expires');
run('move(guard.col-player.col,guard.row-player.row)');assert.equal(read('guard.hp'),1);
run('move(guard.col-player.col,guard.row-player.row)');assert(!read('guard.alive'),'player defeats guard');
run('render()');assert(status.textContent.includes('Floor'));
console.log('Dungeon seed generation, connectivity, fog, guard, two-floor win and edge cases passed');
