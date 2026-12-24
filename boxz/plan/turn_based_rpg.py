"""A small fixed-plan turn-based RPG using pinned reviewed text skills."""
from __future__ import annotations
import hashlib
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from ..coding.engine import validate
from ..skills.text_registry import TextRegistry
from .orchestrator import RunResult

REVIEWED = {
    'create_inventory': '745be6bae9e05169df183e3e1f22f7aca60b8273f3841706dd6d6fef0cc14e1c',
    'create_xp_leveling': '1d133ca64d24664e05fd318e86d4c2592efc44139abeb3fcec91bb448e17d8a2',
    'calculate_rpg_damage': '668e7c13ea45a1887c5d2dfb71ef78d7fce8647dd1c2653555ae2a786f285be1',
    'create_status_effects': '6bfa9886c0fbdfa23d78f8e65c41c5e88062dd114fa9cc32819bc0a6d89d393d',
    'create_equipment_stats': 'bc970d2f8e0b04517816d8a38125da3a9ea14856b5daaf5d47b1f3536aba1c3c',
    'create_dialogue_runner': '5299fec18e3ad66e66f9e26062389f6275f5dc2d11771e8aba79597dce7ef1d4',
    'create_quest_tracker': '827b0aad68e387ecc3645ab14e902c63b90971abcf6fd4f2e3f4b16443866124',
    'create_shop_transaction': 'bb9b267ab1b6d78272ec792fb2af280568f09d0ebc9c5a195794665c3d1510c2',
    'create_turn_queue': '8e5e65b04fac627bbdc206ceb887a630ea985fc9ef0349097eda1f6e269ebcbd',
    'create_loot_table': '369f1f8ab41f9d7a3ab17884ffea5aef439e590ea0c3f53bcbc726192a7f47a3',
    'create_crafting_station': 'ca472138c955c5c452078641f9dab4b7494622db28bdddf63c8c7382ca5cba22',
    'create_upgrade_tree': '101976f976bd5500cb2e3e7a23ecb0c1496da448755465d97c2d890ebe46c4a2',
    'create_entity_factory': '9282baecce2b883fee2e15ca038ca807b18f8b990e28816f7618f7237dc2b26f',
    'create_quest_chain': '73ad46ddf087992480a555bb04e670ab5f199b0b18fe13320b94407f92335541',
    'create_world_clock': '73f720f04813649533907b79057c54506bff548ef86236dd6279ebc78962f052',
    'create_cooldown_map': '0fdf25aeb79137835a422c5f178309cce7a01d8d922635755cce39cb529d4862',
    'create_tag_set': 'de731c69a4920ad87654e51a09e4044b8682f6ce53ecc9670f7c77e30a6db497',
}


def matches(message: str) -> bool:
    text = re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$', '', message, flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
                             r'(?:(?:me|us)\s+)?(?:(?:a|an)\s+)?(?:simple\s+|basic\s+)?'
                             r'turn[ -]based\s+(?:rpg|role[ -]playing\s+game)(?:\s+game)?[.!?]*\s*', text, re.I))


def is_request(message: str) -> bool:
    return bool(re.search(r'\b(?:make|build|create)\b', message, re.I) and
                re.search(r'\bturn[ -]based\s+(?:rpg|role[ -]playing\s+game)\b', message, re.I))


def reviewed_code(registry: TextRegistry | None = None) -> tuple[list[str], str]:
    registry = registry or TextRegistry.load()
    resolved = registry.resolve_dependencies(REVIEWED)
    if not resolved['ok'] or resolved['order'] != list(REVIEWED):
        raise ValueError('RPG dependencies changed or are unresolved; review required')
    parts = []
    for sid, expected in REVIEWED.items():
        skill = registry.get_skill(sid)
        code = skill.fields.get('IMPLEMENTATION', '')
        if (not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or
                hashlib.sha256(code.encode()).hexdigest() != expected):
            raise ValueError(f'{sid} changed; review required')
        parts.append('// Original text skill: ' + sid + '\n' + code)
    return list(REVIEWED), '\n\n'.join(parts)


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Turn-Based RPG</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Quest of Three</h1><p>Defeat three monsters. Between fights, buy or craft potions and spend upgrade points.</p><p id="status" aria-live="polite"></p><p id="quest"></p><p id="battle"></p><p id="log" role="status"></p><section aria-label="Actions"><button data-action="encounter">Next encounter</button><button data-action="attack">Attack</button><button data-action="heavy">Heavy attack</button><button data-action="focus">Focus</button><button data-action="potion">Use potion</button><button data-action="buy">Buy potion ($12)</button><button data-action="sell">Sell potion ($5)</button><button data-action="craft">Craft potion (2 ore)</button><button data-action="upgrade">Upgrade attack (1 point)</button><button data-action="dialogue">Talk to guide</button><button data-action="restart">Restart</button></section></main><script src="game.js"></script></body></html>'''
CSS = '''*{box-sizing:border-box}body{margin:0;background:#101827;color:#e2e8f0;font:16px system-ui,sans-serif}main{max-width:780px;margin:2rem auto;padding:1.5rem;background:#1e293b;border:1px solid #475569;border-radius:12px}h1{color:#facc15}p{line-height:1.5}button{font:inherit;padding:.65rem;margin:.3rem;border:0;border-radius:6px;cursor:pointer;background:#e2e8f0;color:#0f172a}button:hover{background:#facc15}#log{color:#fde68a;min-height:1.5em}'''
GLUE = r'''
const status=document.getElementById('status'),questEl=document.getElementById('quest'),battleEl=document.getElementById('battle'),logEl=document.getElementById('log');
const buttons=document.querySelector('section');
let hero,enemy,inventory,xp,effects,quests,chain,dialogue,shop,crafter,upgrades,factory,clock,cooldowns,turns,outcome,message;
function resetGame(){
  hero={id:'hero',speed:10,alive:true,hp:100,maxHp:100,gold:20,points:0};enemy=null;outcome='playing';message='Welcome! Talk to the guide or start an encounter.';
  inventory=createInventory(12);inventory.add('potion',1);inventory.add('ore',2);
  xp=createXpSystem(40,1.35);effects=createStatusEffects();quests=createQuestTracker();quests.start('monsters',3);
  chain=createQuestChain([{id:'first',label:'First victory',goal:1},{id:'rest',label:'Defeat two more',goal:2}]);
  dialogue=createDialogueRunner({start:{speaker:'Guide',text:'Defeat three monsters. Craft and buy potions between fights.',choices:[{label:'Thanks',next:'end'}]},
    end:{speaker:'Guide',text:'Good luck!',choices:[]}},'start');
  crafter=createCraftingSystem({potion:{ingredients:[{id:'ore',qty:2}],output:{id:'potion',qty:1}}});
  upgrades=createUpgradeTree({strength:{cost:1,requires:[]},strength2:{cost:1,requires:['strength']}});
  factory=createEntityFactory();factory.define('monster',o=>({id:'monster',speed:4,alive:true,hp:36+o.rank*6,maxHp:36+o.rank*6,atk:8+o.rank*2,def:2}));
  clock=createWorldClock(30);cooldowns=createCooldownMap();turns=null;
}
function startEncounter(){
  if(outcome!=='playing'||enemy)return;
  const rank=quests.get('monsters').progress+1;
  enemy=factory.create('monster',{rank});enemy.tags=createTagSet(rank===3?['boss']:[]);
  turns=createTurnQueue([hero,enemy]);message=enemy.tags.has('boss')?'The final monster appears!':'A monster appears!';
}
function enemyTurn(){
  if(!enemy||!enemy.alive||outcome!=='playing')return;
  const next=turns.next();
  if(next && next.id==='monster'){
    const stats=computeTotalStats({atk:14+xp.level()*2,def:4,maxHp:100},{armor:{def:2}});
    const hit=calculateRpgDamage(enemy.atk,stats.def,0);
    hero.hp=Math.max(0,hero.hp-hit.damage);message+=` Monster hits for ${hit.damage}.`;
    if(hero.hp===0){hero.alive=false;outcome='lost';message+=' You were defeated.';}
    turns.next();
  }
  effects.update(1);cooldowns.update(1);clock.update(1);
}
function defeatEnemy(){
  enemy.alive=false;hero.gold+=12;hero.points++;
  const drops=rollLootTable([{id:'ore',chance:1,min:1,max:1}]);
  for(const item of drops)inventory.add(item.id,item.qty);
  const gained=xp.addXp(40);quests.advance('monsters');chain.advance();
  message+=` Victory! +12 gold, +40 XP, +1 ore${gained?', level up!':'.'}`;
  enemy=null;turns=null;
  if(quests.isDone('monsters')&&chain.isComplete()){outcome='won';message+=' Quest complete!';}
}
function attack(heavy=false){
  if(outcome!=='playing'||!enemy||turns.current()?.id!=='hero')return;
  if(heavy&&!cooldowns.ready('heavy')){message='Heavy attack is cooling down.';return;}
  const stats=computeTotalStats({atk:14+xp.level()*2,def:4,maxHp:100},
    {weapon:{atk:upgrades.unlocked().length*5},focus:{atk:effects.has('focus')?5:0}});
  const hit=calculateRpgDamage(stats.atk*(heavy?1.5:1),enemy.def,.1,1.5);
  enemy.hp=Math.max(0,enemy.hp-hit.damage);message=`You deal ${hit.damage}${hit.crit?' critical':''} damage.`;
  if(heavy)cooldowns.start('heavy',3);
  if(enemy.hp===0)defeatEnemy();else enemyTurn();
}
function act(name){
  if(name==='restart'){resetGame();render();return;}
  if(outcome!=='playing')return;
  switch(name){
    case 'encounter':startEncounter();break;
    case 'attack':attack();break;
    case 'heavy':attack(true);break;
    case 'focus':if(enemy&&turns.current()?.id==='hero'){effects.apply('focus',3);message='Focused: attack increased temporarily.';enemyTurn();}break;
    case 'potion':if(hero.hp<hero.maxHp&&inventory.remove('potion',1)){hero.hp=Math.min(hero.maxHp,hero.hp+35);message='Used a potion.';if(enemy)enemyTurn();}else message='No potion needed or available.';break;
    case 'buy':message=buyShopItem(hero,inventory,'potion',12,1)?'Bought a potion.':'Cannot buy potion.';break;
    case 'sell':message=sellShopItem(hero,inventory,'potion',5,1)?'Sold a potion.':'No potion to sell.';break;
    case 'craft':message=crafter.craft('potion',inventory)?'Crafted a potion.':'Need two ore and inventory space.';break;
    case 'upgrade':{const id=upgrades.unlocked().includes('strength')?'strength2':'strength';message=upgrades.unlock(id,hero)?'Attack upgraded.':'Not enough points or upgrades complete.';break;}
    case 'dialogue':{const node=dialogue.current();message=node?`${node.speaker}: ${node.text}`:'The guide has no more advice.';dialogue.choose(0);break;}
  }
  render();
}
function render(){
  status.textContent=`HP ${hero.hp}/${hero.maxHp} · Level ${xp.level()} (${xp.xp()}/${xp.xpToNext()} XP) · Gold ${hero.gold} · Points ${hero.points} · Potions ${inventory.count('potion')} · Ore ${inventory.count('ore')} · Turns ${clock.elapsed()}`;
  const q=quests.get('monsters');questEl.textContent=`Quest: ${q.progress}/${q.goal} monsters · ${chain.progressPct()}% steps complete.`;
  battleEl.textContent=enemy?`${enemy.tags.has('boss')?'Final monster':'Monster'}: ${enemy.hp}/${enemy.maxHp} HP${cooldowns.ready('heavy')?'':' · Heavy attack cooling down'}`:'No active encounter.';
  logEl.textContent=message;
}
buttons.addEventListener('click',e=>{const btn=e.target.closest('button[data-action]');if(btn&&buttons.contains(btn))act(btn.dataset.action);});
resetGame();render();
'''


def build(workspace: Path) -> RunResult:
    result = RunResult(ok=False, stage='validate', trace=['reviewed_turn_based_rpg_adapter'])
    try:
        order, code = reviewed_code()
        js = code + '\n' + GLUE
        syntax = validate(js, 'javascript')
        if syntax.status != 'passed':
            raise ValueError('JavaScript syntax could not be verified: ' + str(syntax))
        workspace.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix='turn-based-rpg-', dir=str(workspace)))
        for name, body in {'index.html': HTML, 'style.css': CSS, 'game.js': js}.items():
            (path / name).write_text(body, encoding='utf-8')
        result.project = SimpleNamespace(order=order)
        result.path, result.ok, result.stage = path, True, 'assembled'
        result.trace.extend(['resolved reviewed dependencies', 'javascript syntax passed',
                             'behaviour not verified for this build', 'real browser not tested'])
        result.message = ('Built a small turn-based RPG from reviewed text skills and adapter code. '
                          'Fight three monsters, use items, craft, shop and upgrade. '
                          'JavaScript syntax passed; this build was not behaviour-tested or tested in a real browser.')
    except (ValueError, OSError, UnicodeError) as exc:
        result.problems.append(str(exc))
        result.message = 'Could not assemble the turn-based RPG: ' + str(exc)
    return result
