// Real headless Chromium smoke tests; not exhaustive device or visual QA.
const assert = require('node:assert/strict');
const { chromium } = require(process.env.BOXZ_PLAYWRIGHT_CORE);
const urls = JSON.parse(process.argv[2]);
(async () => {
  const browser = await chromium.launch({executablePath:process.env.BOXZ_CHROMIUM,
    headless:true, args:['--no-sandbox','--disable-dev-shm-usage']});
  const errors=[];
  const context=await browser.newContext({viewport:{width:1024,height:768}});
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  try {
    await page.goto(urls.minesweeper);await page.waitForSelector('#board .cell');
    assert.equal(await page.locator('#board .cell').count(),64);
    await page.keyboard.press('Enter');
    assert.notEqual(await page.evaluate('outcome()'),'lose','first reveal must be safe');
    assert.equal(await page.evaluate('mines.flat().filter(x=>x===-1).length'),10);
    await page.keyboard.press('z');assert.equal(await page.evaluate('mines'),null,'undo restores pre-reveal state');
    await page.keyboard.press('y');assert.notEqual(await page.evaluate('mines'),null,'redo restores minefield');
    await page.click('[data-action="restart"]');
    const bounds=await page.locator('#board').boundingBox();
    await page.mouse.move(bounds.x+30,bounds.y+30);await page.mouse.down();
    await page.mouse.move(bounds.x+90,bounds.y+30);await page.mouse.up();
    assert.equal(await page.evaluate('cursor.c'),1,'real pointer drag moves grid cursor');
    await page.focus('[data-action="restart"]');await page.keyboard.press('Space');
    assert.equal(await page.evaluate('cursor.c'),0,'Space activates focused restart button');
    await page.focus('[data-action="flag"]');await page.keyboard.press('Enter');
    assert.equal(await page.evaluate('flags[0][0]'),true,'Enter activates focused flag button');
    await page.goto(urls.sokoban);await page.waitForSelector('#board .cell');
    await page.keyboard.press('ArrowRight');assert(await page.evaluate('allGoalsCovered(goals,crates)'),'Sokoban push solves puzzle');
    await page.keyboard.press('z');assert(!(await page.evaluate('allGoalsCovered(goals,crates)')),'Sokoban undo restores crate');
    await page.keyboard.press('y');assert(await page.evaluate('allGoalsCovered(goals,crates)'),'Sokoban redo restores push');
    await page.keyboard.press('z');await page.keyboard.press('ArrowUp');assert(!(await page.evaluate('history.canRedo()')),'new move clears redo');
    for(const suffix of ['', '_single']){
      await page.goto(urls['2048'+suffix]);await page.waitForSelector('#board .cell');
      await page.evaluate('board=[[2,2,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]];score=0;spawn=()=>{}');
      await page.keyboard.press('ArrowLeft');assert.equal(await page.evaluate('score'),4,`2048 merge works ${suffix}`);
      await page.keyboard.press('z');assert.equal(await page.evaluate('score'),0,`2048 undo works ${suffix}`);
      await page.goto(urls['match3'+suffix]);await page.waitForSelector('#board .cell');
      await page.keyboard.press('ArrowRight');await page.keyboard.press('Enter');await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
      assert((await page.evaluate('score'))>=30,`match3 swap scores ${suffix}`);
      await page.keyboard.press('z');assert.equal(await page.evaluate('score'),0,`match3 undo works ${suffix}`);
    }
    await page.goto(urls.blocks);await page.waitForSelector('canvas');
    assert(await page.evaluate(`(() => {const cached=gridCache;if(!(cached instanceof HTMLCanvasElement))return false;gridCache=null;render();gridCache=cached;return true;})()`),'grid cache and direct-draw fallback both work');
    await page.selectOption('#speed','0.5');assert.equal(await page.evaluate('timeScaler.apply(1)'),.5,'slower option changes simulation time');
    const pieceX=await page.evaluate('px');await page.focus('#speed');await page.keyboard.press('ArrowLeft');
    assert.equal(await page.evaluate('px'),pieceX,'focused speed selector does not move the piece');
    await page.selectOption('#speed','1');

    await page.focus('[data-action="pause"]');await page.keyboard.press('Space');
    assert.equal(await page.evaluate('machine.current()'),'paused','Space activates falling-block pause');
    await page.keyboard.press('Enter');assert.equal(await page.evaluate('machine.current()'),'playing_resume','Enter resumes via button');
    const queuedEffects=await page.evaluate(`(() => {act('pause');bus.emit('linesCleared',1);const before={score,pending:effectsQueue.pending(),puffs:puffs.length};
      machine.update(.1);const paused=effectsQueue.pending();act('pause');machine.update(0);
      return {before,paused,after:effectsQueue.pending(),puffs:puffs.length};})()`);
    assert.equal(queuedEffects.before.score,100,'score updates immediately');
    assert.equal(await page.evaluate('clearNotice'),'1 line cleared!','line-clear feedback is shown');
    assert.equal(await page.evaluate('(noticeAge=.175,clearCueWidth())'),150,'line-clear visual eases to half width');
    assert.equal(queuedEffects.before.pending,1);assert.equal(queuedEffects.paused,1,'pause retains work');
    assert.equal(queuedEffects.after,0);assert(queuedEffects.puffs>0,'resume renders queued effects');
    await page.evaluate('board[0]=Array(10).fill(1);newPiece()');
    const blockDialog=page.locator('dialog');assert(await blockDialog.isVisible(),'game-over dialog opens');
    assert.equal(await blockDialog.getAttribute('aria-label'),'Game over — score 100');
    assert.equal(await page.evaluate('document.activeElement.textContent'),'Restart','dialog focuses its restart button');
    await page.keyboard.press('Enter');assert.equal(await page.evaluate('machine.current()'),'playing','dialog restart works with keyboard');
    assert.equal(await blockDialog.isVisible(),false,'dialog closes on restart');
    await page.evaluate(`fixedRunner.step=()=>{throw Error('simulated loop fault')};safeFrame(performance.now())`);
    assert(await page.evaluate('fatal'),'loop fault stops the game');
    await page.waitForTimeout(100);
    assert((await page.locator('#status').innerText()).includes('Reload the page'),'recovery message remains visible');
    await page.emulateMedia({reducedMotion:'reduce'});await page.reload();
    assert.equal(await page.evaluate('reducedMotion'),true);
    assert.equal(await page.evaluate(`(()=>{clearNotice='Line cleared';noticeAge=0;return clearCueWidth()})()`),300,'reduced motion displays static full cue');
    await page.emulateMedia({reducedMotion:'no-preference'});





    await page.goto(urls.tower);await page.waitForSelector('canvas');
    await page.focus('#game');await page.keyboard.press('Enter');
    assert.equal(await page.evaluate('towers.length'),1,'keyboard builds a tower');
    await page.focus('#upgrade');await page.keyboard.press('Enter');
    assert.equal(await page.evaluate('selected.level'),2,'Enter activates focused upgrade button');
    await page.waitForFunction('waves.wave()===1 && enemies.length>0',{timeout:3000});
    await page.click('#restart');assert.equal(await page.evaluate('towers.length'),0);

    await page.goto(urls.brick);await page.waitForSelector('canvas');
    await page.click('[data-action="launch"]');await page.waitForFunction('ballAnim.frameIndex()>0',{timeout:2000});await page.click('[data-action="pause"]');
    const stopped=await page.evaluate('JSON.stringify(ball)');await page.waitForTimeout(150);
    assert.equal(await page.evaluate('JSON.stringify(ball)'),stopped,'paused game stops ball');
    await page.click('[data-action="pause"]');
    await page.evaluate(`bricks=[{x:100,y:100,width:68,height:20,alive:true,color:'red'},
      {x:500,y:100,width:68,height:20,alive:true,color:'red'}];rebuildGrid();
      ball={x:130,y:155,vx:0,vy:-1200,spin:0};launched=true`);
    await page.waitForFunction('gameState.get().score === 100',{timeout:3000});
    assert.equal(await page.evaluate("JSON.parse(localStorage.getItem('boxz-brick-breaker-v1')).best"),100);
    await page.click('[data-action="restart"]');
    assert.equal(await page.evaluate('gameState.get().best'),100,'saved best survives restart');
    assert.notEqual(await page.locator('[data-action="launch"]').evaluate(e=>getComputedStyle(e).backgroundImage),'none');
    await page.emulateMedia({reducedMotion:'reduce'});await page.reload();
    assert.equal(await page.evaluate('reducedMotion'),true,'reduced-motion preference is detected');
    await page.evaluate(`bricks=[{x:100,y:100,width:68,height:20,alive:true,color:'red'},
      {x:500,y:100,width:68,height:20,alive:true,color:'red'}];rebuildGrid();
      ball={x:130,y:155,vx:0,vy:-1200,spin:0};launched=true`);
    await page.waitForFunction('gameState.get().score === 100',{timeout:3000});
    assert.equal(await page.evaluate('hitstop.active()'),false,'reduced motion disables impact freeze');
    await page.emulateMedia({reducedMotion:'no-preference'});


    await page.goto(urls.racing);await page.waitForSelector('canvas');
    await page.waitForFunction('checkpointImage instanceof HTMLImageElement && checkpointImage.complete',null,{timeout:3000});
    assert(await page.evaluate('checkpointImage.naturalWidth>0'),'embedded checkpoint image loads');
    const flipped=await page.evaluate(`(() => {const saved=player.x,original=ctx.scale,cp=checkpoints[playerLap.state().nextCp];let flips=0;
      ctx.scale=function(x,y){if(x===-1)flips++;return original.call(this,x,y)};
      try{player.x=cp.x+50;render();const left=flips;player.x=cp.x-50;render();return [left,flips-left];}
      finally{ctx.scale=original;player.x=saved;}})()`);
    assert.deepEqual(flipped,[1,0],'checkpoint flag faces the approaching side');

    assert(await page.evaluate(`(async () => {try {await loadImage('data:image/png;base64,not-an-image',1000);return false;} catch (_) {return true;}})()`),'bad image is rejected');
    assert(await page.evaluate(`(async () => {const Original=window.Image;window.Image=class {set src(value) {}};
      try {await loadImage('unused',20);return false;} catch (_) {return true;} finally {window.Image=Original;}})()`),'image loading times out');
    assert(await page.evaluate(`(() => {checkpointImage=null;render();return true;})()`),'vector checkpoint survives image failure');

    const initialX=await page.evaluate('player.x');await page.keyboard.down('w');
    await page.waitForTimeout(350);await page.keyboard.up('w');
    assert((await page.evaluate('player.x'))>initialX,'keyboard accelerates car');
    await page.evaluate('player.angle=0;player.vx=0;player.vy=100');
    await page.waitForFunction('skids.toArray().length>0',{timeout:3000});

    await page.goto(urls.dungeon);await page.waitForSelector('canvas');
    assert(await page.evaluate('findBfsPath(grid,player,level.goal).length>0'),'dungeon exit reachable');
    const active=await page.evaluate(`(() => {const cam={x:(player.col+.5)*TILE,y:(player.row+.5)*TILE};
      const actors=[{x:cam.x,y:cam.y,width:TILE,height:TILE},{x:cam.x+2000,y:cam.y,width:TILE,height:TILE}];
      return activeActors(actors,cam).length;})()`);
    assert.equal(active,1,'actor chunk prefilter keeps nearby and excludes distant actors');

    const floorEffects=await page.evaluate(`(() => {levels.goTo(1);loadLevel();let updates=0,draws=0;
      fogBands.update=()=>updates++;fogBands.draw=()=>draws++;update(.01);render();const cave=floorScenes.currentName();
      levels.goTo(0);loadLevel();return {cave,updates,draws,hall:floorScenes.currentName()};})()`);
    assert.deepEqual(floorEffects,{cave:'floor-2',updates:1,draws:1,hall:'floor-1'},'floor scenes switch weather correctly');

    assert(await page.evaluate('level.gems.every(g=>findBfsPath(grid,level.start,g).length>0)'),'gems reachable');
    assert(await page.evaluate('level.gems.every(g=>bfsPath(grid,{c:level.start.col,r:level.start.row},{c:g.col,r:g.row}).length>0)'),'edition BFS finds each gem');
    const mainPoint=await page.evaluate(`(() => {guard.alive=false;const n=getOpenNeighbors(grid,player.col,player.row)[0];
      return {x:320+(n.c-player.col)*TILE,y:240+(n.r-player.row)*TILE};})()`);
    const mainBox=await page.locator('#game').boundingBox();
    await page.mouse.click(mainBox.x+mainPoint.x*mainBox.width/640,mainBox.y+mainPoint.y*mainBox.height/480);
    assert((await page.evaluate('route.length'))>1,'main view pointer selects explored route');
    const mapPoint=await page.evaluate(`(() => {guard.alive=false;const n=getOpenNeighbors(grid,player.col,player.row)[0];
      return {x:MAP_X+((n.c+.5)*TILE-Math.round(mapCamera.x))*MAP_SCALE,
        y:MAP_Y+((n.r+.5)*TILE-Math.round(mapCamera.y))*MAP_SCALE};})()`);
    const dungeonBox=await page.locator('#game').boundingBox();
    await page.mouse.click(dungeonBox.x+mapPoint.x*dungeonBox.width/640,dungeonBox.y+mapPoint.y*dungeonBox.height/480);
    assert((await page.evaluate('route.length'))>1,'minimap pointer selects an explored route');

    await page.click('#save');await page.waitForFunction("notice.includes('saved')");
    await page.fill('#seed','browser-test-seed');await page.click('#restart');
    assert.equal(await page.evaluate('activeSeed'),'browser-test-seed');
    await page.click('#load');assert.equal(await page.evaluate('activeSeed'),'boxz');

    await page.goto(urls.shooter);await page.waitForSelector('canvas');
    await page.click('#self-check');assert((await page.locator('#self-check-status').innerText()).includes('4/4 quick checks passed'),'quick checks run on request');
    await page.evaluate('window.savedRectCheck=isPointInRect;isPointInRect=()=>false');await page.click('#self-check');
    assert((await page.locator('#self-check-status').innerText()).includes('3/4 quick checks passed'),'quick-check failure is visible');
    await page.evaluate('isPointInRect=window.savedRectCheck');

    await page.waitForFunction('healthKitImage instanceof HTMLImageElement && healthKitImage.complete',null,{timeout:3000});
    assert(await page.evaluate('healthKitImage.naturalWidth>0'),'embedded health kit art loads');
    assert(await page.evaluate(`(async()=>{try{await loadImageAsync('data:image/png;base64,invalid',1000);return false;}catch(_){return true;}})()`),'invalid image rejects');
    assert(await page.evaluate(`(async()=>{const Old=window.Image;window.Image=class{set src(value){}};
      try{await loadImageAsync('unused',20);return false;}catch(_){return true;}finally{window.Image=Old;}})()`),'image timeout rejects');
    assert(await page.evaluate(`(()=>{const old=healthKitImage;healthKitImage=null;dropHealth(50,50);render();
      const ok=collectibles.query('healthKit').length===1;resetGame();healthKitImage=old;return ok;})()`),'vector fallback preserves kits');

    await page.click('#mode');assert.equal(await page.locator('#mode').getAttribute('aria-pressed'),'true');
    assert.equal(await page.evaluate('mode'),'classic','mode change waits for restart');
    await page.click('#restart');assert.equal(await page.evaluate('mode'),'survival');
    await page.waitForFunction('director.wave()>0 && enemies.length>0',null,{timeout:3000});
    assert((await page.locator('#status').innerText()).includes('Survival · Encounter'),'survival status is visible');
    assert(await page.evaluate('enemies.length+spawnPending.length<=24'),'encounters respect enemy cap');
    await page.click('#mode');await page.click('#restart');assert.equal(await page.evaluate('mode'),'classic','classic mode restored');
    const shooterBox=await page.locator('#game').boundingBox();
    const pauseX=shooterBox.x+662*shooterBox.width/720,pauseY=shooterBox.y+26*shooterBox.height/420;
    await page.mouse.click(pauseX,pauseY);assert.equal(await page.evaluate('paused'),true,'canvas button pauses');
    assert.equal(await page.locator('#pause').getAttribute('aria-pressed'),'true','native pause reflects canvas control');
    await page.mouse.click(pauseX,pauseY);assert.equal(await page.evaluate('paused'),false,'canvas button resumes');


    await page.waitForFunction('waves.wave()===1',{timeout:4000});
    assert(await page.evaluate('enemies.length+spawnPending.length>0'),'wave contains enemies');
    const playerX=await page.evaluate('player.x');await page.keyboard.down('d');
    await page.waitForTimeout(200);await page.keyboard.up('d');
    assert.notEqual(await page.evaluate('player.x'),playerX,'keyboard moves shooter');
    await page.click('#perf-toggle');await page.waitForFunction("document.getElementById('perf').textContent.includes('FPS')",{timeout:3000});
    assert.equal(await page.locator('#perf-toggle').getAttribute('aria-pressed'),'true','performance diagnostics are optional');
    assert.equal(await page.locator('#health').getAttribute('aria-valuenow'),'5');
    await page.evaluate('hitPlayer();render()');
    assert.equal(await page.locator('#health').getAttribute('aria-valuenow'),'4','accessible health updates on damage');
    await page.click('#restart');
    await page.click('#pause');const pausedAt=await page.evaluate('elapsed');await page.waitForTimeout(150);
    assert.equal(await page.evaluate('elapsed'),pausedAt,'shooter pause freezes simulation');
    assert.equal(await page.locator('#pause').getAttribute('aria-pressed'),'true');
    await page.click('#pause');assert.equal(await page.locator('#pause').getAttribute('aria-pressed'),'false');

    const incomingStatus=await page.evaluate("hostile=[{x:player.x+30,y:player.y,vx:0,vy:0,radius:3,life:1}];render();status.textContent");
    assert(incomingStatus.includes('Incoming projectile!'),'shooter warns about nearby projectile');
    const substepHit=await page.evaluate(`(() => {
      loop.stop();resetGame();waves={wave:()=>1,update:()=>false};
      enemies=[{x:110,y:100,vx:0,vy:0,maxSpeed:1,radius:2,hp:50,boss:false}];
      bullets.push(bulletPool.acquire({x:100,y:100,vx:380,vy:0,life:1,radius:1,damage:14}));
      update(.05);return enemies[0].hp;
    })()`);
    assert.equal(substepHit,36,'shooter projectile hits a target between frame endpoints');
    const effects=await page.evaluate(`(() => {let calls=0;particles.emit=()=>calls++;const pending=effectsQueue.pending();
      togglePause();scenes.update(.05);const paused=effectsQueue.pending();togglePause();update(.01);
      return {pending,paused,after:effectsQueue.pending(),calls};})()`);
    assert.deepEqual(effects,{pending:1,paused:1,after:0,calls:1},'impact queue pauses and then emits');
    await page.evaluate(`resetGame();waves={wave:()=>1,update:()=>false};player.x=360;player.y=210;
      spawnWaveEnemy({wave:1,index:0,count:2});spawnWaveEnemy({wave:1,index:1,count:2});`);
    await page.click('#target-lock');assert.equal(await page.locator('#target-lock').getAttribute('aria-pressed'),'true');
    const targetLock=await page.evaluate(`(() => {update(.01);const id=lockedId;player.x=100;update(.01);const stable=lockedId===id;
      render();const label=status.textContent.includes('Locked:');enemyRegistry.get(id).hp=0;update(.01);const removed=enemyRegistry.get(id)===null;
      update(.01);return {stable,label,removed,reacquired:lockedId!==null&&lockedId!==id};})()`);
    assert.deepEqual(targetLock,{stable:true,label:true,removed:true,reacquired:true},'target lock persists and reacquires after defeat');
    await page.click('#target-lock');assert.equal(await page.locator('#target-lock').getAttribute('aria-pressed'),'false');
    const kitResult=await page.evaluate(`(() => {resetGame();waves={wave:()=>1,update:()=>false};player.lives=3;
      dropHealth(player.x,player.y);const before=collectibles.query('position','healthKit').length;
      updateHealthKits(.01);render();return {before,after:collectibles.query().length,lives:player.lives,aria:healthEl.getAttribute('aria-valuenow')};})()`);
    assert.deepEqual(kitResult,{before:1,after:0,lives:4,aria:'4'},'health kits restore accessible life count');



    const spread=await page.evaluate(`(() => {resetGame();waves={wave:()=>1,update:()=>false};
      enemies=[{x:100,y:100,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false},
      {x:100,y:100,vx:0,vy:0,maxSpeed:1,radius:10,hp:20,boss:false}];update(.01);
      return Math.hypot(enemies[0].x-enemies[1].x,enemies[0].y-enemies[1].y);})()`);
    assert(spread>=19.999,'coincident enemies separate in browser');
    const ai=await page.evaluate(`(() => {resetGame();waves={wave:()=>1,update:()=>false};player.x=600;player.y=300;
      enemies=[{x:100,y:100,vx:0,vy:0,maxSpeed:50,radius:10,hp:100,type:'scout',waypoints:[{x:150,y:100}],wpIdx:0},
        {x:100,y:200,vx:0,vy:0,maxSpeed:50,radius:10,hp:100,type:'roamer',wanderAngle:0,wanderTimer:1}];
      update(.05);return enemies.map(e=>e.x);})()`);
    assert(ai.every(x=>x>100),'scout patrol and roamer wander in browser');
    const barrierClear=await page.evaluate(`(() => {const b=barriers[0];
      const p={x:b.x+b.width/2,y:b.y+b.height/2,radius:10,vx:1,vy:0};
      actorAgainstBarriers(p);return !projectileHitsBarrier(p);})()`);
    assert(barrierClear,'actors are pushed out of solid barriers in browser');




    await page.goto(urls.runner);await page.waitForSelector('canvas');
    const obstacleChoice=await page.evaluate(`(() => {
      const low=chooseObstacle(()=>0),wide=chooseObstacle(()=>.99);
      let zero,empty,invalid;
      zero=pickWeighted([{item:'skip',weight:0},{item:'ok',weight:2}],()=>0);
      try{pickWeighted([{item:'x',weight:0}],()=>0);}catch(_){empty=true;}
      try{pickWeighted([{item:'x',weight:1}],()=>1);}catch(_){invalid=true;}
      const orig=Math.random;try{loop.stop();reset();machine.set('playing');Math.random=()=>.99;spawnTimer.reset(.001);update(.01);
        return {low,wide,zero,empty,invalid,spawn:{...obstacles[0]}};
      }finally{Math.random=orig;reset();loop.start();}
    })()`);
    assert.equal(obstacleChoice.low.type,'standard');assert.equal(obstacleChoice.wide.type,'wide');
    assert.equal(obstacleChoice.zero,'ok');assert(obstacleChoice.empty&&obstacleChoice.invalid,'invalid weighted input is rejected');
    assert.equal(obstacleChoice.spawn.type,'wide');assert.equal(obstacleChoice.spawn.width,42,'weighted selection controls spawned obstacle');
    assert(obstacleChoice.spawn.height<=34,'wide obstacle remains low');
    const warning=await page.evaluate(`(() => {loop.stop();reset();machine.set('playing');
      const obstacle={x:player.x+player.width+90,y:ground-30,width:26,height:30,alive:true};obstacles.push(obstacle);
      const mid=warningOpacity();let drawn=false;const original=drawTextOutlined;drawTextOutlined=(c,t,...rest)=>{if(t==='OBSTACLE')drawn=true;return original(c,t,...rest)};
      try{render();obstacle.x=player.x+player.width+200;const far=warningOpacity();return {mid,far,drawn};}
      finally{drawTextOutlined=original;reset();loop.start();}})()`);
    assert.equal(warning.mid,.75,'warning eases as danger approaches');assert.equal(warning.far,0);assert(warning.drawn,'warning is rendered');


    assert.equal(await page.evaluate('machine.current()'),'ready');
    assert.notEqual(await page.evaluate('getComputedStyle(document.body).overflow'),'hidden','normal page scrolling remains enabled');
    await page.selectOption('#difficulty','hard');await page.focus('#difficulty');await page.keyboard.press('w');
    assert.equal(await page.evaluate('machine.current()'),'ready','typing in difficulty selector does not start game');
    await page.selectOption('#difficulty','hard');await page.click('#restart');
    assert.equal(await page.evaluate('config.initialSpeed'),250,'difficulty is applied on restart');
    await page.selectOption('#difficulty','normal');await page.click('#restart');
    assert.equal(await page.evaluate('config.initialSpeed'),220);

    if(await page.locator('#fullscreen').isEnabled()){
      await page.click('#fullscreen');await page.waitForFunction("document.fullscreenElement===document.getElementById('game-shell') && document.getElementById('fullscreen').getAttribute('aria-pressed')==='true'",null,{timeout:3000});
      assert.equal(await page.locator('#fullscreen').getAttribute('aria-pressed'),'true');
      assert.equal(await page.locator('.hud-layer').evaluate(e=>getComputedStyle(e).position),'fixed','fullscreen HUD uses safe area overlay');
      await page.click('#fullscreen');await page.waitForFunction("!document.fullscreenElement && document.getElementById('fullscreen').getAttribute('aria-pressed')==='false'",null,{timeout:3000});
      assert.equal(await page.locator('#fullscreen').getAttribute('aria-pressed'),'false');
    }
    assert(await page.locator('#jump').evaluate(e=>e.classList.contains('anim-pulse')),'ready cue shown');
    assert(await page.evaluate(`(() => {
      try { createFixedTimestep(0); return false; } catch (e) {}
      const fixed=createFixedTimestep(.01,2);let calls=0;
      fixed.step(NaN,()=>calls++);fixed.step(1,()=>calls++);
      return calls===2 && fixed.alpha()>=0 && fixed.alpha()<=1;
    })()`),'fixed step validates settings and bounds backlog');
    await page.evaluate('document.activeElement.blur()');
    await page.keyboard.press('Space');
    await page.waitForFunction("machine.current()==='playing' && player.y < ground-36",null,{timeout:3000});
    assert.equal(await page.locator('#jump').evaluate(e=>e.classList.contains('anim-pulse')),false,'ready cue stops when playing');
    await page.waitForFunction('obstacles.length>0',{timeout:4000});
    const passedOnce=await page.evaluate(`(() => {
      loop.stop();reset();machine.set('playing');
      const id=ids.next();obstacles.push(obstaclePool.get({id,x:player.x-30,y:ground-30,width:26,height:30,alive:true}));
      update(.01);const first=score.get().score;update(.01);
      return {first,delta:score.get().score-first,tracked:passedObstacles.has(id)};
    })()`);
    assert(passedOnce.first>=10 && passedOnce.delta<1 && passedOnce.tracked,'obstacle bonus is awarded only once');
    await page.evaluate('reset();loop.start();jump()');
    await page.waitForFunction('obstacles.length>0',{timeout:4000});
    assert(await page.evaluate('runnerAnim.frame().col>=0 && runnerAnim.frame().col<4'),'runner animation advances within its clip');
    const magnet=await page.evaluate(`(() => {loop.stop();reset();machine.set('playing');
      const center={x:player.x+player.width/2,y:player.y+player.height/2};speed=0;
      const c=makeCoin(center.x+60,center.y);coinEntities.add(c);const before=c.x-center.x;
      coinEntities.update(.1);return {before,after:c.x-center.x};})()`);
    assert(magnet.after<magnet.before,'nearby coin moves toward player');
    const coinCleanup=await page.evaluate(`(() => {reset();machine.set('playing');speed=0;
      const c=makeCoin(-20,100);coinEntities.add(c);coinEntities.update(.01);
      return coins.length;})()`);
    assert.equal(coinCleanup,0,'offscreen coin entities are removed');
    await page.evaluate('reset();loop.start();jump()');
    const beforeCoin=await page.evaluate('score.get().score');
    await page.evaluate('window.shakeCalls=0;const oldShakeAdd=rewardShake.add;rewardShake.add=(...a)=>{shakeCalls++;oldShakeAdd(...a)};coinEntities.add(makeCoin(player.x+14,player.y+18))');
    await page.waitForFunction('score.get().score >= '+(beforeCoin+25),{timeout:3000});
    assert.equal(await page.evaluate('shakeCalls'),1,'coin triggers reward shake');
    await page.evaluate("obstacles.push(obstaclePool.get({id:ids.next(),x:player.x,y:player.y,width:28,height:36,alive:true}))");
    await page.waitForFunction("machine.current()==='over'",{timeout:3000});
    assert((await page.locator('#hud').innerText()).includes('Score'),'DOM score badge is present');
    assert(await page.locator('#status').evaluate(e=>e.classList.contains('anim-pop-in')),'game-over cue animates');
    assert(await page.locator('#game').evaluate(e=>e.classList.contains('anim-shake')),'collision cue animates');
    const runnerBest=await page.evaluate('best');assert(runnerBest>0);
    await page.reload();assert.equal(await page.evaluate('best'),runnerBest,'runner high score survives reload');
    await page.click('#jump');await page.waitForFunction("machine.current()==='playing'");
    await page.click('#restart');assert.equal(await page.evaluate('machine.current()'),'ready');
    await page.focus('#jump');await page.keyboard.press('Space');
    await page.waitForFunction("machine.current()==='playing'",{timeout:2000});
    await page.focus('#restart');await page.keyboard.press('Space');
    assert.equal(await page.evaluate('machine.current()'),'ready','focused button Space keeps native activation');
    await page.emulateMedia({reducedMotion:'reduce'});await page.reload();
    assert.equal(await page.evaluate('reducedMotion'),true);
    assert.equal(await page.evaluate(`(() => {loop.stop();reset();machine.set('playing');obstacles.push({x:player.x+player.width+90,y:ground-30,width:26,height:30,alive:true});
      const result=warningOpacity();reset();loop.start();return result;})()`),1,'reduced motion removes warning fade');

    assert.equal(await page.evaluate(`(() => {let calls=0;rewardShake.add=()=>calls++;events.emit('coin',{x:1,y:1});return calls;})()`),0,'reduced motion disables reward shake');
    assert.equal(await page.evaluate(`(() => {let radius=0;const original=drawCircle;
      drawCircle=(c,x,y,r)=>{radius=r};makeCoin(50,50).draw(ctx);drawCircle=original;return radius;})()`),10,'reduced motion keeps coin at full size');
    await page.evaluate("machine.set('playing');obstacles.push(obstaclePool.get({id:ids.next(),x:player.x,y:player.y,width:28,height:36,alive:true}))");
    await page.waitForFunction("machine.current()==='over'",{timeout:2000});
    assert.equal(await page.locator('#status').evaluate(e=>e.classList.contains('anim-pop-in')),false,'reduced motion disables game-over animation');
    assert.equal(await page.locator('#game').evaluate(e=>e.classList.contains('anim-shake')),false,'reduced motion disables collision cue');
    await page.emulateMedia({reducedMotion:'no-preference'});

    await page.goto(urls.runner_single);await page.waitForSelector('#jump');
    await page.click('#jump');await page.waitForFunction("machine.current()==='playing'");
    assert((await page.evaluate('document.styleSheets.length'))>0,'runner single-file styles are embedded');
    await page.goto(urls.dungeon_single);await page.waitForSelector('canvas');
    assert(await page.evaluate('findBfsPath(grid,player,level.goal).length>0'),'single-file dungeon remains playable');
    await page.goto(urls.shooter_single);await page.waitForSelector('#self-check');await page.click('#self-check');
    assert((await page.locator('#self-check-status').innerText()).includes('4/4 quick checks passed'),'single-file shooter checks work');
    await page.waitForFunction('healthKitImage && healthKitImage.complete',null,{timeout:3000});
    await page.goto(urls.racing_single);await page.waitForSelector('#game');
    await page.waitForFunction('checkpointImage && checkpointImage.complete',null,{timeout:3000});
    assert.equal(await page.evaluate('outcome'),'playing','single-file racing starts');
    await page.goto(urls.blocks_single);await page.waitForSelector('canvas');
    await page.focus('[data-action="pause"]');await page.keyboard.press('Space');
    assert.equal(await page.evaluate('machine.current()'),'paused','single-file falling blocks controls work');
    await page.goto(urls.tower_single);await page.waitForSelector('#game');
    await page.focus('#game');await page.keyboard.press('Enter');assert.equal(await page.evaluate('towers.length'),1,'single-file tower builds');
    await page.goto(urls.brick_single);await page.waitForSelector('#game');
    await page.click('[data-action="launch"]');assert.equal(await page.evaluate('launched'),true,'single-file brick launches');
    await page.goto(urls.minesweeper_single);await page.waitForSelector('#board .cell');
    await page.keyboard.press('Enter');assert.notEqual(await page.evaluate('outcome()'),'lose','single-file mines first reveal safe');
    await page.goto(urls.sokoban_single);await page.waitForSelector('#board .cell');
    await page.keyboard.press('ArrowRight');assert(await page.evaluate('allGoalsCovered(goals,crates)'),'single-file Sokoban moves');


    const soundContext=await browser.newContext();
    try {
      const soundPage=await soundContext.newPage();soundPage.on('pageerror',e=>errors.push(e.message));
      await soundPage.addInitScript(() => {
        window.audioCreated=0;window.oscStarts=0;window.hapticCalls=[];
        Object.defineProperty(navigator,'vibrate',{configurable:true,value:ms=>{window.hapticCalls.push(ms);return true;}});
        const param={setValueAtTime(){},exponentialRampToValueAtTime(){}};
        window.AudioContext=class {constructor(){window.audioCreated++;this.state='running';this.currentTime=0;this.destination={};}
          createOscillator(){return {frequency:param,connect(){},start(){window.oscStarts++;},stop(){}};}
          createGain(){return {gain:param,connect(){}};}
          resume(){this.state='running';return Promise.resolve();}
        };
      });
      await soundPage.goto(urls.runner);await soundPage.waitForSelector('#sound');
      assert.equal(await soundPage.evaluate('audioCreated'),0,'no audio context before consent');
      const actionApi=await soundPage.evaluate(`(() => {let calls=0;const host=document.createElement('div');document.body.appendChild(host);
        const button=createTouchActionButton(host,'Probe',{inline:true,onPress:()=>calls++});
        button.element.dispatchEvent(new PointerEvent('pointerdown',{pointerId:70,button:0}));
        const held=button.isDown();window.dispatchEvent(new PointerEvent('pointercancel',{pointerId:70}));
        const released=!button.isDown(),buffered=button.justPressed();button.endFrame();
        button.element.click();const keyboardClick=calls===2;button.destroy();
        button.element.click();host.remove();return {held,released,buffered,keyboardClick,calls};})()`);
      assert.deepEqual(actionApi,{held:true,released:true,buffered:true,keyboardClick:true,calls:2},'action button handles cancel, assistive click and cleanup');

      assert.equal(await soundPage.evaluate('hapticCalls.length'),0,'haptics are off by default');
      await soundPage.click('#haptics');assert.equal(await soundPage.locator('#haptics').getAttribute('aria-pressed'),'true');
      assert.equal(await soundPage.evaluate('hapticTap(100)'),false,'excessive vibration rejected');
      await soundPage.click('#sound');assert.equal(await soundPage.evaluate('audioCreated'),1);
      assert.equal(await soundPage.locator('#sound').getAttribute('aria-pressed'),'true');
      assert.equal(await soundPage.evaluate('synth.play({vol:10})'),false,'invalid volume rejected');
      await soundPage.click('#jump');await soundPage.waitForFunction('oscStarts>0',{timeout:2000});
      assert.deepEqual(await soundPage.evaluate('hapticCalls'),[12],'opt-in jump produces one bounded tap');
      await soundPage.click('#haptics');
      await soundPage.click('#sound');const sounds=await soundPage.evaluate('oscStarts');
      await soundPage.evaluate('reset();jump()');await soundPage.waitForTimeout(100);
      assert.equal(await soundPage.evaluate('oscStarts'),sounds,'sound off prevents new tones');
      assert.equal(await soundPage.evaluate('hapticCalls.length'),1,'disabled haptics produce no more taps');
    } finally {await soundContext.close();}

    const hiDpi=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:3});
    try {
      const retina=await hiDpi.newPage();await retina.goto(urls.racing);await retina.waitForSelector('#game');
      const dims=await retina.evaluate(`(() => {const r=canvas.getBoundingClientRect();return {w:canvas.width,h:canvas.height,cssW:r.width,cssH:r.height,scale:ctx.getTransform().a};})()`);
      assert.equal(dims.w,1440,'DPR capped at two');assert.equal(dims.h,960);assert.equal(dims.scale,2,'drawing remains in world coordinates');
      assert(dims.cssW<390 && Math.abs(dims.cssW/dims.cssH-1.5)<.03,'canvas remains responsive with correct aspect');
      await retina.setViewportSize({width:650,height:700});
      assert.equal(await retina.evaluate('canvas.width'),1440,'resize preserves high-DPI backing');
      await retina.focus('body');await retina.keyboard.down('w');await retina.waitForTimeout(300);await retina.keyboard.up('w');
      assert(await retina.evaluate('player.x>110'),'high-DPI rendering preserves game movement');
    } finally {await hiDpi.close();}
    const mobile=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:1});
    try {
      const phone=await mobile.newPage();phone.on('pageerror',e=>errors.push(e.message));
      await phone.goto(urls.minesweeper);await phone.waitForSelector('#board .cell');
      const box=await phone.locator('#board').boundingBox();const cdp=await mobile.newCDPSession(phone);
      await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:box.x+40,y:box.y+40,id:1}]});
      await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:box.x+105,y:box.y+40,id:1}]});
      await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      await phone.waitForFunction('cursor.c===1',{timeout:2000});
      assert.equal(await phone.evaluate('cursor.c'),1,'emulated touchscreen swipe moves cursor');
      await phone.goto(urls.shooter);await phone.waitForSelector('[data-control="virtual-joystick"]',{state:'visible'});
      const shooterCanvas=await phone.locator('#game').boundingBox();
      const pauseTouchX=shooterCanvas.x+662*shooterCanvas.width/720,pauseTouchY=shooterCanvas.y+26*shooterCanvas.height/420;
      await phone.touchscreen.tap(pauseTouchX,pauseTouchY);assert.equal(await phone.evaluate('paused'),true,'emulated touch pauses using canvas');
      await phone.touchscreen.tap(pauseTouchX,pauseTouchY);assert.equal(await phone.evaluate('paused'),false,'emulated touch resumes using canvas');

      const stick=await phone.locator('[data-control="virtual-joystick"]').boundingBox();
      const sx=stick.x+stick.width/2,sy=stick.y+stick.height/2,startX=await phone.evaluate('player.x');
      await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:sx,y:sy,id:2}]});
      await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:sx+35,y:sy,id:2}]});
      await phone.waitForTimeout(200);
      assert((await phone.evaluate('player.x'))>startX,'emulated touch joystick moves player');
      await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      await phone.waitForFunction('joystick.getVector().x===0 && joystick.getVector().y===0',{timeout:2000});
      await phone.goto(urls.dungeon);await phone.waitForSelector('[data-control^="dpad-"]',{state:'visible'});
      const dungeonMove=await phone.evaluate(`(() => {guard.alive=false;const n=getOpenNeighbors(grid,player.col,player.row)[0];
        const dx=n.c-player.col,dy=n.r-player.row;return {c:n.c,r:n.r,dir:dx<0?'left':dx>0?'right':dy<0?'up':'down'};})()`);
      await phone.tap(`[data-control="dpad-${dungeonMove.dir}"]`);
      await phone.waitForFunction(`player.col===${dungeonMove.c} && player.row===${dungeonMove.r}`,null,{timeout:2000});
      assert.equal(await phone.evaluate('dpad.state().up||dpad.state().down||dpad.state().left||dpad.state().right'),false,'tap releases D-pad direction');
      await phone.goto(urls.brick);await phone.waitForSelector('#game');
      const paddleBox=await phone.locator('#game').boundingBox();
      const px=paddleBox.x+paddleBox.width*.4,py=paddleBox.y+paddleBox.height*.7;
      await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:px,y:py,id:3}]});
      const oldPaddle=await phone.evaluate('paddle.x');
      await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:px+60,y:py,id:3}]});
      await phone.waitForFunction('paddle.x>'+oldPaddle,{timeout:2000});
      await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      await phone.waitForFunction('pointerTracker.count()===0',{timeout:2000});
      await phone.goto(urls.runner);await phone.waitForSelector('#jump');
      await phone.evaluate('window.jumpCalls=0;window.originalJump=jump;jump=()=>{jumpCalls++;originalJump()}');
      const jumpBox=await phone.locator('#jump').boundingBox(),jx=jumpBox.x+jumpBox.width/2,jy=jumpBox.y+jumpBox.height/2;
      await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:jx,y:jy,id:4}]});
      assert.equal(await phone.evaluate('jumpAction.isDown()'),true,'touch action tracks press');
      await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      await phone.waitForFunction("machine.current()==='playing' && player.y < ground-36",null,{timeout:2000});
      assert.equal(await phone.evaluate('jumpAction.isDown()'),false,'touch action releases');
      assert.equal(await phone.evaluate('jumpCalls'),1,'touch activation does not fire twice');
      await phone.tap('#restart');assert.equal(await phone.evaluate('machine.current()'),'ready','runner touch restart works');

    } finally {await mobile.close();}
    assert.deepEqual(errors,[],'no uncaught page errors');
    console.log('Real headless Chromium: grid games, pointer drag, emulated touch, brick breaker, racing, dungeon, shooter, runner, falling blocks, tower defense, and single-file bundles passed');
  } finally {await context.close();await browser.close();}
})().catch(e=>{console.error(e.stack||e);process.exitCode=1});
