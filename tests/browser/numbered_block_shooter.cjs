const {chromium}=require(process.env.BOXZ_PLAYWRIGHT_CORE);
const assert=require('assert');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.BOXZ_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']});
 try {
  const page=await browser.newPage();let errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(process.argv[2]);await page.waitForSelector('canvas');
  assert((await page.locator('#status').textContent()).includes('Damage: 1'));
  // Exercise the same live game model as the UI, in a real browser, with
  // controlled state and time so hit/upgrade tests are deterministic.
  const result=await page.evaluate(()=>{
    const m=createNumberedBlockGame(),s=m.state;s.spawnTimer=100;
    s.blocks=[{x:218,y:500,w:44,h:36,hp:2}];
    m.fire();const cannotFireDuringReload=!m.fire();for(let i=0;i<10;i++)m.update(.05);
    const first=s.blocks[0]?.hp;
    for(let i=0;i<10;i++)m.update(.05);
    m.fire();for(let i=0;i<10;i++)m.update(.05);
    const afterKill={blocks:s.blocks.length,points:s.points,destroyed:s.destroyed};
    const damageUpgrade=m.upgrade('damage');const rejected=!m.upgrade('speed');
    s.points=2;const speedUpgrade=m.upgrade('speed'),reloadUpgrade=m.upgrade('reload');
    s.cooldown=0;m.fire();const bullet=s.bullets[s.bullets.length-1];
    const values={damage:s.damage,speed:s.bulletSpeed,reload:s.reload,bulletDamage:bullet.damage,bulletSpeed:bullet.speed};
    s.blocks=[{x:0,y:579,w:44,h:36,hp:1}];m.update(.05);
    const lost=!s.running;const cannotUpgrade=!m.upgrade('damage');
    return {first,afterKill,damageUpgrade,rejected,speedUpgrade,reloadUpgrade,values,lost,cannotUpgrade,cannotFireDuringReload};
  });
  assert.strictEqual(result.first,1);assert.deepStrictEqual(result.afterKill,{blocks:0,points:1,destroyed:1});
  assert(result.damageUpgrade&&result.rejected&&result.speedUpgrade&&result.reloadUpgrade);
  assert.deepStrictEqual(result.values,{damage:2,speed:360,reload:0.45,bulletDamage:2,bulletSpeed:360});
  assert(result.lost&&result.cannotUpgrade&&result.cannotFireDuringReload);
  await page.evaluate(()=>{game.state.points=1;game.state.spawnTimer=100});await page.locator('#damage').click();
  assert((await page.locator('#status').textContent()).includes('Damage: 2'));
  await page.locator('#restart').click();assert((await page.locator('#status').textContent()).includes('Damage: 1'));
  const before=await page.evaluate(()=>game.state.playerX);await page.keyboard.down('ArrowLeft');await page.waitForTimeout(150);await page.keyboard.up('ArrowLeft');
  assert((await page.evaluate(()=>game.state.playerX))<before);
  await page.keyboard.down('Space');await page.waitForTimeout(100);await page.keyboard.up('Space');
  assert((await page.evaluate(()=>game.state.bullets.length))>0);
  assert.deepStrictEqual(errors,[]);
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
