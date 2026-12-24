// Functional stubs only, not a browser or accessibility audit.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Element{constructor(){this.textContent='';this.listeners={}}addEventListener(n,f){this.listeners[n]=f}contains(){return true}}
const ids={status:new Element(),quest:new Element(),battle:new Element(),log:new Element()},section=new Element();
const context=vm.createContext({console,document:{getElementById:id=>ids[id],querySelector:()=>section}});
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context,{timeout:3000});
const read=s=>vm.runInContext(s,context,{timeout:3000});
const run=s=>vm.runInContext(s,context,{timeout:3000});
run('Math.random = () => 0.5');
assert.equal(read('inventory.count("ore")'),2);
run('act("craft")');assert.equal(read('inventory.count("ore")'),0);assert.equal(read('inventory.count("potion")'),2);
run('act("buy")');assert.equal(read('hero.gold'),8);assert.equal(read('inventory.count("potion")'),3);
run('act("buy")');assert.equal(read('hero.gold'),8,'cannot spend unavailable money');
run('act("sell")');assert.equal(read('hero.gold'),13);assert.equal(read('inventory.count("potion")'),2);
run('act("dialogue")');assert(ids.log.textContent.includes('Guide'));
run('act("encounter")');assert.equal(read('turns.current().id'),'hero');
const hp=read('hero.hp');run('act("focus")');assert(read('effects.has("focus")'));assert(read('hero.hp')<hp,'enemy responds to focus');
run('act("heavy")');assert(!read('cooldowns.ready("heavy")'),'heavy attack has cooldown');
const enemyHp=read('enemy.hp');run('act("heavy")');assert.equal(read('enemy.hp'),enemyHp,'cannot use heavy attack during cooldown');
// Play the quest normally; heal/craft/buy through game actions as needed.
run(`act('restart'); act('craft');
for(let n=0;n<3 && outcome==='playing';n++){
  if(hero.hp<80 && inventory.count('potion'))act('potion');
  act('encounter');
  for(let i=0;i<20 && enemy && outcome==='playing';i++){
    if(hero.hp<40 && inventory.count('potion'))act('potion'); else act('attack');
  }
  if(inventory.count('ore')>=2)act('craft');
  if(inventory.count('potion')===0 && hero.gold>=12)act('buy');
  if(hero.points>0)act('upgrade');
}`);
assert.equal(read('outcome'),'won','three fights complete the quest');
assert.equal(read('quests.get("monsters").progress'),3);assert(read('chain.isComplete()'));
assert(ids.log.textContent.includes('Quest complete'));
run('act("restart"); hero.hp=1; act("encounter"); act("focus")');assert.equal(read('outcome'),'lost');
run('act("restart")');assert.equal(read('hero.hp'),100);
// Quantity validation, zero-probability drops, all-dead turn order, and craft rollback.
run(`const tiny=createInventory(1); tiny.add('ore',2);`);
assert.equal(read('tiny.add("ore",-1)'),false);assert.equal(read('tiny.remove("ore",-1)'),false);
assert.equal(read('tiny.count("ore")'),2);
run(`const invalidShop={gold:10};`);
assert.equal(read('buyShopItem(invalidShop,tiny,"potion",-5,1)'),false);assert.equal(read('invalidShop.gold'),10);
assert.equal(read('rollLootTable([{id:"x",chance:0}],()=>0).length'),0,'zero chance never drops');
run(`let invalidXp=false;try{createXpSystem(0,1)}catch(_){invalidXp=true}`);assert(read('invalidXp'),'invalid XP parameters are rejected');
run(`const xpBounded=createXpSystem(1,1);let rejectedXp=false;try{xpBounded.addXp(10001)}catch(_){rejectedXp=true}`);
assert(read('rejectedXp'));assert.equal(read('xpBounded.level()'),1,'oversized award does not partially mutate state');
run(`const malformed=createCraftingSystem({x:{ingredients:[null],output:{id:'potion',qty:1}}});`);
assert.equal(read('malformed.canCraft("x",tiny)'),false,'malformed recipe rejected');
assert.equal(read('createTurnQueue([{id:"dead",alive:false}]).current()'),null,'all-dead queue has no actor');
run(`const full=createInventory(2);full.add('ore',3);full.add('key',1);
const cf=createCraftingSystem({x:{ingredients:[{id:'ore',qty:1},{id:'ore',qty:1}],output:{id:'potion',qty:1}}});`);
assert.equal(read('cf.craft("x",full)'),null,'output has no slot');
assert.equal(read('full.count("ore")'),3,'failed craft restores input');
run('full.remove("ore",2)');assert.equal(read('cf.canCraft("x",full)'),false,'duplicate ingredients must be totaled');
console.log('RPG turns, combat, inventory, shop, crafting, quest and edge cases passed');
