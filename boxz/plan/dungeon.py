"""Seeded two-floor dungeon plan composed only from pinned text skills."""
from __future__ import annotations
import hashlib
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from ..coding.engine import validate
from ..skills.text_registry import LIBRARIES_DIR, TextRegistry
from .orchestrator import RunResult

REVIEWED = {
    'create_scene_manager': '6d6d09e248544b562b9dceb81dd91f81dcbda56967f84fd399bda24ec5c7fad8',
    'step_cellular_automata': 'a744e51f301220010b4a9702e2afa187ae1c7484e61fc93476db28a5390ce501',
    'place_poisson_points': 'adc6382c219fd8ebff75d02341a328450e3451a138996cc5ac3dfcac7f8e240f',
    'blend_height_moisture_biome': 'f0b558f5eab731370d0b74f1ddbf593ad80fb7a49045eceee70f2fa072b20afe',
    'check_room_overlap': '5653703a669acdd54891722c48def7c8b17bb2c4c7868518af6f60dd3a5114a9',
    'assert_game_invariant': 'e5f813da54b5b203fddafb41bcb449a19402f285851d2fa08ae408629b427916',
    'generate_bsp_rooms': 'fb4b0b63208f95d7937cb06b5206583060faa523887ba6259e3578dc08658cf9',
    'carve_room_on_grid': '08d89ae676803895a35ff792fb1c17ee8d0d5b7ca3457153812e3ca98204904d',
    'carve_corridor_l': 'fecbd75c8f7a8fd3c31592cf7c8c21414864a75297eb8943dcbb72a688660aa9',
    'create_seed_generator': 'f67e5accd121476dc47381101f5c07e2f29a70febf698eb838ebc67b006184b2',
    'flood_count_region': 'c95bc232a74142d9fab0a0142a57ffa0466d5e15805e072f8a8720c6595f99f5',
    'dijkstra_weighted_grid': '518f867d3891baae1c980f36bfc1d0718931a773693b43041dea3f6c35d32f8b',
    'bfs_shortest_grid_path': '7da464b18e41e55ea174f430717f5d2c93eb63c023f493b14c0361d9821c1803',
    'build_flow_field': '654c366847d31ecc9d4a321b27d443dfc35816a1ff44bf020357cfb3af38ad0a',
    'check_line_of_sight_grid': 'dc35e170b1e29323366a9d2075dec47b214fb0f1ae7107fde3ef554681da0210',
    'create_target_memory': '56e71e1eed490f2412b4736e3e1d21b2c0c89def27a9315306e27488a1cf4f1b',
    'create_alert_level_tracker': 'a7312dc8a931c7cfda567efe86e501010ecf66ecd3cec8738315e20adc91da53',
    'update_fog_of_war': '8fea477921ed4fb2371cb4f12bc26ffb86781687f5d2a3954f1120c46aa4c8e9',
    'find_walkable_spawn_tile': 'd8a2e8d690900ba61c13bb37c95be0e76c662aae9a4e00da691cc64db4d95a8f',
    'serialize_grid_map': '774cd63b255c271418d8210ee5a13408b484b39e133d8a19730aa640efead606',
    'compute_4bit_autotile_mask': '3bd0b40d4966258409239ed41819976150ec7b7597fe0986496162fd921c07ab',
    'value_noise_2d': '50c009b2fa4a5d175f8019ed87a8862dee7a465561b014805a91751475381488',
    'create_level_registry': '7a9f8625a5cc5cca04adfffcaf6fe2d6120ef6d6281492a3146be4a64f430d95',
    'validate_level_schema': '05ac7895647be5f7b0e77c03ee97ca62a7f0ed6ed1a54e2559e135897794e326',
    'compute_difficulty_scalar': '6c7b0dde2bad1009efde03f504aa28ec1533cb399f97931f346e0ed3613b6715',
    'draw_tilemap_visible': 'db52a3292a92109509489feabb225e6cefcb4081432f667bbe14bf7495aa7df4',
    'screen_to_world': '1f99e51171e1244dacea4f907b85e1554e66218ed72dcd9fd136a84126dc255a',
    'apply_camera_transform': '3ff27c0ec4f80336004e25b2112251cf27b8584de39be2134ce7e8762fb29949',
    'get_active_chunk_keys': 'a0f0d8605e719f911e657eb2fb85897b8577f5224e9468c9804dc99a47bd3e40',
    'compute_chunk_coords': 'ce0fb3efe7a1c1dc5f86bb03cfb26ed43847b9ea0774ddeac0ff32b28f400cdf',
    'cull_visible_entities': '84c395d77088d5a73b75b24aa60e103e71c9889aad76f8369741d7f9f5654ac2',
    'create_input_mapper': '678d0ffc70263c4ad4fe1fff5eb29b889bdd15c4b0dc9b8455ef37f73564e757',
    'create_fixed_timestep_loop': '2742998d6dfbebcc3fa5fc00f9113f5846ad6e487d15755763ab9963faae2df3',
    'save_load_storage': '7abd73e0828cbb7347a859d55b8d7d22fbe9341abc40d7330af15bd7c759b445',
    'migrate_save_data': '7177fb64e5f54a619d488eee361e71efa192dd91749ac383ffe77de65f19d213',
    'create_darkness_layer': '9c298d989aeb7fa0b24ba60f095a82dea8941a2214262e84b7bc3a220ae82908',
    'draw_flashlight_cone': '41ef602ff8cf944a77ec454b91e4fb543f6df14d96f70843d81974c883ecd462',
    'draw_ambient_radial_glow': '34051b617cc4adc9ff030a5501e5c1ff3836744ed6aa1ab29489773265c2ec18',
    'create_ambient_pulse_light': 'bc81dec81b5ad8f816f3d352c78264f4d76b459987bdd6d86e68033e54da8ad9',
    'draw_screen_vignette': '5dcee95349225adebc813bab8e60958809bab401135018d550bc4c09ed178e3d',
    'create_fog_drift_layer': '8532ff117178fe28cecf82d7febb1a26d0d62bb540ecd8c7ff2a27487321832b',
    'create_weather_system': '3431c5a7c3990bce499871b5256e5fd285f8b2fb602ae89b64ae5cd9b2e5be20',
    'draw_floating_text': '0e23ab4cc2b300ea345b2bc53d3655a35a686edd6cae971ae2cee19e240eb365',
    'draw_damage_directional_arc': '094bfb14f70ca94a0fa62ac85d11963cf86c8e8d181745e3b25e46e05b35c0da',
    'draw_line_of_sight_cone': '1c5874a1f3bda17f34a492d7b0b0cf6ce0232dc9ba4f474ed714afcc38736fb8',
    'draw_light_shafts': '5756c96897141126af4eb3058befad27435cb601337763c2cd4eeaa714659e72',
}


NEW_REVIEWED = {'AI and Game Logic Skill Library.txt': {
    'ai_bfs_grid_path': '95b633a7664d0d3420b3520922bb841f7fee3c9c73af8eed733eb0b2bc788ff7',
    'ai_in_range': 'ddbbafe4e08ec23a433ac05c10d5f93fd269b15a0ea7d368fa57f6ec3716c561',
    'create_grid_neighbors': '7acdd6247480404368da2a974e94e0c9f9fbcf4d843f844bbddd6ed93bc848c6',
}, 'Mobile Controls and Touch Skill Library.txt': {
    'create_dpad_controls': '9574d38462d13bdf45d176818efb660aa67c13e23c205bcb92f279762e262955',
}, 'JS Fundamentals and Math Skill Library.txt': {
    'remove_from_array': 'c40143bd0d68d5876832c83033aba01d3d3bd6466673320153f93d0cea9775f0',
}, 'Game Loops and Rendering Skill Library.txt': {
    'create_camera_2d': 'd3cebc95319e88b0c330b9c5d1ac631176dd96a3b6f36f3cce280fc5ef17f896',
    'apply_camera_transform': '8f769079ea9fafe8c7daae4a0aa0748a7482e77ffe7ecee34a25269131c1c48a',
    'draw_sorted_layers': '2e65f0715db06bf36f4c0cae3e135a883b93f7ff0b7689c82b80dac4e1aacf70',
    'draw_tilemap_culled': '23923ddfe0df8d1fc5633ffe8e84c066d6bc98fd210a5156ca9de99750c5bf18',
    'screen_to_world': '43f95471ea34a8dbca8f501af3189e71fe912c85af6fcb6ba0e266a6d2c4048a',
}}

def reviewed_new_code(registry=None, registries=None):
    parts = []
    for filename, pins in NEW_REVIEWED.items():
        source = (registries[filename] if registries is not None else
                  registry if registry is not None and filename == 'AI and Game Logic Skill Library.txt' else
                  TextRegistry.load([LIBRARIES_DIR / filename]))
        resolved = source.resolve_dependencies(pins)
        if not resolved['ok'] or resolved['order'] != list(pins):
            raise ValueError('Dungeon dependencies changed or are unresolved; review required')
        for sid, expected in pins.items():
            skill = source.get_skill(sid); code = skill.fields.get('IMPLEMENTATION', '')
            if not skill.fields.get('LANGUAGE', '').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest() != expected:
                raise ValueError(f'{sid} changed; review required')
            # The older renderer has the same function name and another interface.
            # Isolate the edition renderer so neither definition replaces the other.
            if sid == 'draw_tilemap_culled':
                code = 'const drawEditionTilemap = (() => {\n' + code + '\nreturn drawVisibleTilemap;\n})();'
            parts.append('// Reviewed source: ' + filename + ' / ' + sid + '\n' + code)
    return '\n\n'.join(parts)


def matches(message: str) -> bool:
    text=re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$', '', message, flags=re.I)
    return bool(re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
        r'(?:(?:me|us)\s+)?(?:(?:a|an)\s+)?(?:simple\s+|basic\s+)?'
        r'(?:procedural\s+)?dungeon(?:\s+(?:game|crawler))?[.!?]*\s*',text,re.I))


def is_request(message: str) -> bool:
    return bool(re.search(r'\b(?:make|build|create)\b',message,re.I) and re.search(r'\bdungeon(?:\s+(?:game|crawler))?\b',message,re.I))


def reviewed_code(registry: TextRegistry | None = None) -> tuple[list[str],str]:
    registry=registry or TextRegistry.load();resolved=registry.resolve_dependencies(REVIEWED)
    if not resolved['ok'] or resolved['order']!=list(REVIEWED):raise ValueError('Dungeon dependencies changed or are unresolved; review required')
    parts=[]
    for sid,expected in REVIEWED.items():
        skill=registry.get_skill(sid);code=skill.fields.get('IMPLEMENTATION','')
        if not skill.fields.get('LANGUAGE','').lower().startswith('javascript') or hashlib.sha256(code.encode()).hexdigest()!=expected:raise ValueError(f'{sid} changed; review required')
        if sid == 'screen_to_world':
            code = 'const screenToMainWorld = (() => {\n' + code + '\nreturn screenToWorld;\n})();'
        parts.append('// Original text skill: '+sid+'\n'+code)
    return list(REVIEWED),'\n\n'.join(parts)+'\n\n'+reviewed_new_code()

HTML='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Dungeon</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Seeded Dungeon</h1><p>Explore two generated floors, collect optional gems and reach the gold exit on each floor; walk into a red guard to attack. WASD or arrows move. Click the dungeon or minimap to mark a route through explored tiles. Choose a seed and restart to generate a different dungeon.</p><label>Seed <input id="seed" value="boxz" maxlength="60"></label> <button id="restart">Restart</button> <button id="save">Save floor</button> <button id="load">Load floor</button><p>Saves use browser storage and restart the saved floor from its entrance.</p><p id="status" aria-live="polite"></p><canvas id="game" width="640" height="480" aria-label="Dungeon map"></canvas><p>On touchscreens, use the directional buttons at the bottom.</p><div id="touch"></div></main><script src="game.js"></script></body></html>'''
CSS='''*{box-sizing:border-box}body{margin:0;background:#0f172a;color:#f1f5f9;font:16px system-ui,sans-serif}main{max-width:700px;margin:auto;padding:1rem 1rem 150px}canvas{display:block;max-width:100%;height:auto;background:#101827;border:2px solid #64748b}button,input{font:inherit;padding:.5rem}#status{min-height:1.5em}@media (hover:hover) and (pointer:fine){#touch{display:none}}'''
GLUE=r'''
const canvas=document.getElementById('game'),ctx=canvas.getContext('2d'),status=document.getElementById('status'),seedEl=document.getElementById('seed');
const bindings={left:['KeyA','ArrowLeft'],right:['KeyD','ArrowRight'],up:['KeyW','ArrowUp'],down:['KeyS','ArrowDown']};
let input=createInputMapper(bindings), seedFocused=false;
seedEl.addEventListener('focus',()=>{seedFocused=true;input.destroy();});
seedEl.addEventListener('blur',()=>{if(seedFocused){seedFocused=false;input=createInputMapper(bindings);}});
const touchParent=document.getElementById('touch');
const dpad=createTouchDpad(touchParent);
const COLS=30,ROWS=20,TILE=32;
let levels,level,grid,fog,player,guard,noise,memory,alert,outcome,moveCooldown,activeSeed,notice='';
let darkness,fogBands,embers,sceneTime,facingAngle,combatText,hitIndicator,gems,gemsCollected,mapCamera,waypoint,route;
const MAP_W=256,MAP_H=160,MAP_SCALE=.5,MAP_X=canvas.width-MAP_W*MAP_SCALE-10,MAP_Y=10;
const saveSlot=createSaveSlot('boxz-dungeon-v1',{});
const floorScenes=createSceneManager();
floorScenes.register('floor-1',{});
floorScenes.register('floor-2',{
 update(dt){fogBands.update(dt);embers.update(dt);},
 render(c){fogBands.draw(c,canvas.width,canvas.height,'rgba(226,232,240,.04)');embers.draw(c);}
});
function makeLevel(seed,stage){
 const rng=createSeededRng(seed+':'+stage),spec=generateBspDungeon(COLS,ROWS,6,rng);
 // Reject an invalid authored or generated room layout before carving tiles.
 for(let i=0;i<spec.rooms.length;i++)for(let j=i+1;j<spec.rooms.length;j++){
  const a=spec.rooms[i],b=spec.rooms[j];
  const overlap=doRoomsOverlap({x:a.x,y:a.y,width:a.w,height:a.h},{x:b.x,y:b.y,width:b.w,height:b.h},0);
  if(!assertInvariant(!overlap,'Generated rooms must not overlap'))throw new Error('Invalid dungeon room overlap');
 }
 let map=Array.from({length:ROWS},()=>Array(COLS).fill(1));
 for(const room of spec.rooms)carveGridRect(map,room.x,room.y,room.w,room.h,0);
 for(const c of spec.corridors)carveCorridorL(map,c.x1,c.y1,c.x2,c.y2,0,true);
 if(stage===2){
  // Cave-shaped pockets grow out from existing floor, never overwriting walls at the edge.
  const caveRng=createSeededRng(seed+':cave:'+stage);
  let cave=Array.from({length:ROWS},()=>Array.from({length:COLS},()=>caveRng()<.48?1:0));
  cave=smoothCaveGrid(smoothCaveGrid(cave,5),5);
  for(let pass=0;pass<2;pass++)for(let r=1;r<ROWS-1;r++)for(let c=1;c<COLS-1;c++){
   if(map[r][c]===1&&cave[r][c]===0&&getOpenNeighbors(map,c,r).length)map[r][c]=0;
  }
 }
 map=deserializeGridMap(serializeGridMap(map));
 const start={col:spec.rooms[0].cx,row:spec.rooms[0].cy},last=spec.rooms[spec.rooms.length-1];
 const goal={col:last.cx,row:last.cy};
 if(!findBfsPath(map,start,goal).length||countReachableTiles(map,start.col,start.row)<2)throw new Error('Generated floor is not connected');
 let spawn=null;
 for(let i=0;i<20;i++){
  const p=findWalkableSpawn(map,TILE,30,rng);
  if(p && (p.col!==start.col||p.row!==start.row) && (p.col!==goal.col||p.row!==goal.row) && findBfsPath(map,start,p).length){spawn={col:p.col,row:p.row};break;}
 }
 if(!spawn){
  for(let row=0;row<ROWS&&!spawn;row++)for(let col=0;col<COLS;col++){
   if(map[row][col]===0&&(col!==start.col||row!==start.row)&&(col!==goal.col||row!==goal.row)&&findBfsPath(map,start,{col,row}).length){spawn={col,row};break;}
  }
  if(!spawn)throw new Error('No reachable guard spawn');
 }
 const gemRng=createSeededRng(seed+':gems:'+stage),gemTiles=[];
 for(const p of scatterSpacedPoints(COLS,ROWS,3.2,60,gemRng)){
  const col=Math.floor(p.x),row=Math.floor(p.y);
  if(map[row]?.[col]!==0 || (col===start.col&&row===start.row) || (col===goal.col&&row===goal.row) || (col===spawn.col&&row===spawn.row))continue;
  if(!bfsPath(map,{c:start.col,r:start.row},{c:col,r:row}).length)continue;
  gemTiles.push({col,row});if(gemTiles.length===5)break;
 }
 const data={id:'floor-'+stage,grid:map,start,goal,spawn,stage,gems:gemTiles};
 if(!validateLevelDef(data).valid)throw new Error('Generated floor failed validation');
 return data;
}
function loadLevel(){
 level=levels.current();grid=level.grid;player={...level.start,hp:5};gems=level.gems.map(g=>({...g}));
 guard={...level.spawn,hp:Math.ceil(2*computeDifficultyMult(level.stage)),alive:true,engaged:false,patrolStep:0};
 fog=Array.from({length:ROWS},()=>Array(COLS).fill(0));waypoint=null;route=[];mapCamera=createCamera2D(MAP_W,MAP_H,COLS*TILE,ROWS*TILE);mapCamera.follow({x:(player.col+.5)*TILE,y:(player.row+.5)*TILE},1,1);memory=createTargetMemory(4);alert=createAlertMeter(80,40);
 noise=createValueNoise2D(1337+level.stage,4);moveCooldown=0;sceneTime=0;facingAngle=0;
 combatText=createFloatingTextSystem();hitIndicator=createHitIndicator();
 darkness=createDarknessLayer(canvas.width,canvas.height);fogBands=createFogBands(3,8);
 embers=createWeatherSystem('ember',18,canvas.width,canvas.height);floorScenes.switchTo(level.id);
 updateFogOfWar(fog,[{col:player.col,row:player.row,vision:5}]);
}
function resetGame(){dpad.endFrame();activeSeed=(seedEl.value||'boxz').slice(0,60);levels=createLevelRegistry([makeLevel(activeSeed,1),makeLevel(activeSeed,2)]);outcome='playing';notice='';gemsCollected=0;loadLevel();}
function saveFloor(){
 notice=saveSlot.save({version:1,seed:activeSeed,stage:level.stage})?'Floor saved.':'Could not save in this browser.';
}
function loadFloor(){
 try {
  const data=saveSlot.load();
  if(!data || data.version!==1 || typeof data.seed!=='string' || !data.seed || data.seed.length>60 || ![1,2].includes(data.stage))throw new Error('Invalid save');
  const migrated=migrateSaveData(data,1,{},{});
  seedEl.value=migrated.seed;resetGame();levels.goTo(migrated.stage-1);loadLevel();notice='Saved floor loaded from its entrance.';
 } catch (_) {notice='No valid saved floor is available.';}
}
function refreshRoute(){
 if(!waypoint){route=[];return;}
 if(player.col===waypoint.c && player.row===waypoint.r){waypoint=null;route=[];notice='Waypoint reached.';return;}
 const known=grid.map((row,r)=>row.map((tile,c)=>fog[r][c] ? tile : 1));
 route=bfsPath(known,{c:player.col,r:player.row},waypoint);
 if(!route.length){waypoint=null;notice='No explored route to that tile.';}
}
function waypointAt(x,y){
 if(outcome!=='playing'||x<MAP_X||x>=MAP_X+MAP_W*MAP_SCALE||y<MAP_Y||y>=MAP_Y+MAP_H*MAP_SCALE)return false;
 const point=screenToWorld((x-MAP_X)/MAP_SCALE,(y-MAP_Y)/MAP_SCALE,{x:Math.round(mapCamera.x),y:Math.round(mapCamera.y)});
 return selectWorldWaypoint(point);
}
function selectWorldWaypoint(point){
 if(outcome!=='playing')return false;
 const c=Math.floor(point.x/TILE),r=Math.floor(point.y/TILE);
 if(grid[r]?.[c]!==0||!fog[r]?.[c]){notice='Choose an explored floor tile.';return true;}
 waypoint={c,r};refreshRoute();if(waypoint)notice='Waypoint set on explored map.';return true;
}
canvas.addEventListener('pointerdown',event=>{
 const bounds=canvas.getBoundingClientRect();if(!bounds.width||!bounds.height)return;
 const x=(event.clientX-bounds.left)*canvas.width/bounds.width,y=(event.clientY-bounds.top)*canvas.height/bounds.height;
 if(!waypointAt(x,y)){
  const cam={x:(player.col+.5)*TILE,y:(player.row+.5)*TILE,zoom:1};
  selectWorldWaypoint(screenToMainWorld(x,y,canvas.width,canvas.height,cam));
 }
});
function guardTurn(){
 if(!guard.alive)return;
 const inRange=isInRange({x:guard.col,y:guard.row},{x:player.col,y:player.row},6);
 const sees=inRange&&hasLineOfSightGrid(grid,guard.col,guard.row,player.col,player.row,64);
 alert.update(sees,1);if(sees)memory.see(player.col,player.row);else memory.update(1);
 if(alert.isAlerted())guard.engaged=true;
 if(!memory.hasMemory())guard.engaged=false;
 if(!guard.engaged){
  const options=getOpenNeighbors(grid,guard.col,guard.row).filter(p=>p.c!==player.col||p.r!==player.row);
  if(options.length){const dest=options[guard.patrolStep++%options.length];guard.col=dest.c;guard.row=dest.r;}
  return;
 }
 let dc=0,dr=0;
 if(sees){const field=buildFlowField(grid,player.col,player.row);({dx:dc,dy:dr}=field[guard.row][guard.col]);}
 else {const p=memory.lastPos();
  // Guards prefer darker floor tiles while searching for the last seen player.
  const costs=grid.map((row,r)=>row.map((tile,c)=>tile===0?(noise(c,r)>.5?3:1):Infinity));
  const path=findWeightedPath(costs,guard,{col:p.x,row:p.y}).path;if(path.length>1){dc=path[1].col-guard.col;dr=path[1].row-guard.row;}}
 const nc=guard.col+dc,nr=guard.row+dr;
 if(nc===player.col&&nr===player.row){player.hp--;hitIndicator.trigger(Math.atan2(guard.row-player.row,guard.col-player.col));combatText.spawn((player.col+.5)*TILE,(player.row+.5)*TILE,'-1','#fb7185');if(player.hp<=0){player.hp=0;outcome='lost';}}
 else if(grid[nr]?.[nc]===0){guard.col=nc;guard.row=nr;}
}
function move(dc,dr){
 if(outcome!=='playing')return;
 const col=player.col+dc,row=player.row+dr;if(grid[row]?.[col]!==0)return;
 if(dc||dr)facingAngle=Math.atan2(dr,dc);
 if(guard.alive&&guard.col===col&&guard.row===row){guard.hp--;combatText.spawn((guard.col+.5)*TILE,(guard.row+.5)*TILE,'-1','#facc15');if(guard.hp<=0)guard.alive=false;}
 else {player.col=col;player.row=row;}
 const collected=removeWhere(gems,g=>g.col===player.col&&g.row===player.row);
 if(collected){gemsCollected+=collected;combatText.spawn((player.col+.5)*TILE,(player.row+.5)*TILE,`+${collected} gem`,'#67e8f9');}
 if(player.col===level.goal.col&&player.row===level.goal.row){
  if(levels.next())loadLevel();else outcome='won';return;
 }
 guardTurn();updateFogOfWar(fog,[{col:player.col,row:player.row,vision:5}]);refreshRoute();
}
function update(dt){
 mapCamera.follow({x:(player.col+.5)*TILE,y:(player.row+.5)*TILE},dt,8);
 sceneTime+=dt;floorScenes.update(dt);combatText.update(dt);hitIndicator.update(dt);
 if(outcome!=='playing')return;moveCooldown=Math.max(0,moveCooldown-dt);
 if(moveCooldown===0){
  const touch=dpad.state();
  const left=input.isHeld('left')||touch.left,right=input.isHeld('right')||touch.right,up=input.isHeld('up')||touch.up,down=input.isHeld('down')||touch.down;
  const dx=Number(right)-Number(left),dy=Number(down)-Number(up);
  if(dx||dy){move(dx,dx?0:dy);moveCooldown=.14;}
  dpad.endFrame();
 }
 input.endFrame();
}
// Actors are at most one tile wide. The extra tile keeps boundary-straddling
// actors in the active set before precise viewport culling.
function activeActors(actors,cam){
 const chunk=worldToChunk(cam.x,cam.y,256);
 const radius=Math.ceil((Math.max(canvas.width,canvas.height)/2+TILE)/256);
 const active=new Set(getActiveChunkKeys(chunk.cx,chunk.cy,radius));
 return actors.filter(actor=>active.has(worldToChunk(actor.x,actor.y,256).key));
}
function render(){
 ctx.clearRect(0,0,canvas.width,canvas.height);
 const cam={x:(player.col+.5)*TILE,y:(player.row+.5)*TILE,zoom:1};
 applyCameraTransform(ctx,canvas.width,canvas.height,cam);
 drawVisibleTilemap(ctx,grid,TILE,cam.x,cam.y,canvas.width,canvas.height,(c,t,x,y)=>{
  const col=Math.floor(x/TILE),row=Math.floor(y/TILE),visible=fog[row][col];
  if(!visible){c.fillStyle='#080f1e';c.fillRect(x,y,TILE,TILE);return;}
  const wall=t===1;
  const mask=wall?getCardinalMask4(grid[row-1]?.[col]===1,grid[row]?.[col+1]===1,grid[row+1]?.[col]===1,grid[row]?.[col-1]===1):0;
  const biome=wall?null:classifyBiome(noise(col,row),noise(col+77,row+11));
  c.fillStyle=wall?(mask===15?'#374151':'#475569'):({water:'#264657',sand:'#544d39',mountain:'#4b5156',forest:'#314b42',grass:'#294239'}[biome]);c.fillRect(x,y,TILE,TILE);
  if(!wall&&gems.some(g=>g.col===col&&g.row===row)){c.fillStyle='#67e8f9';c.fillRect(x+12,y+12,8,8);}
  if(!wall&&col===level.goal.col&&row===level.goal.row){c.fillStyle='#facc15';c.fillRect(x+8,y+8,16,16);}
  if(visible===1){c.fillStyle='rgba(0,0,0,.6)';c.fillRect(x,y,TILE,TILE);}
 });
 // The narrow beam indicates an active unobstructed sight line, not the guard's full vision area.
 if(guard.alive&&fog[guard.row]?.[guard.col]===2&&isInRange({x:guard.col,y:guard.row},{x:player.col,y:player.row},6)&&hasLineOfSightGrid(grid,guard.col,guard.row,player.col,player.row,64)){
  const dx=player.col-guard.col,dy=player.row-guard.row;
  drawVisionCone(ctx,(guard.col+.5)*TILE,(guard.row+.5)*TILE,Math.atan2(dy,dx),Math.hypot(dx,dy)*TILE,.12,'rgba(251,113,133,.25)');
 }
 const entities=[{x:player.col*TILE,y:player.row*TILE,width:TILE,height:TILE,color:'#38bdf8'},
  ...(guard.alive&&fog[guard.row][guard.col]===2?[{x:guard.col*TILE,y:guard.row*TILE,width:TILE,height:TILE,color:'#fb7185'}]:[])];
 const view={x:cam.x-canvas.width/2,y:cam.y-canvas.height/2,width:canvas.width,height:canvas.height};
 drawYSorted(cullVisibleEntities(activeActors(entities,cam),view,0),e=>{ctx.fillStyle=e.color;ctx.fillRect(e.x+7,e.y+7,TILE-14,TILE-14);});
 combatText.render(ctx);
 ctx.restore();
 const lightRadius=computeFlickerRadius(115,5,sceneTime);
 darkness.render(ctx,'rgba(6,10,24,0.34)',[{x:canvas.width/2,y:canvas.height/2,radius:lightRadius,strength:.9}]);
 drawLightCone(ctx,canvas.width/2,canvas.height/2,facingAngle,115,.6,'rgba(254,240,138,.09)');
 drawAmbientRadialGlow(ctx,canvas.width/2,canvas.height/2,45,'rgba(251,191,36,.08)');
 if(fog[level.goal.row][level.goal.col]===2){
  const sx=(level.goal.col+.5)*TILE-cam.x+canvas.width/2,sy=(level.goal.row+.5)*TILE-cam.y+canvas.height/2;
  drawLightShaft(ctx,sx,sy-80,30,110,0,'rgba(254,249,195,.08)');
 }
 floorScenes.render(ctx);
 drawScreenVignette(ctx,canvas.width,canvas.height,.2);
 hitIndicator.draw(ctx,canvas.width,canvas.height);
 // This minimap shows explored tiles only and uses a separate bounded camera.
 ctx.save();ctx.beginPath();ctx.rect(MAP_X,MAP_Y,MAP_W*MAP_SCALE,MAP_H*MAP_SCALE);ctx.clip();ctx.translate(MAP_X,MAP_Y);ctx.scale(MAP_SCALE,MAP_SCALE);
 ctx.fillStyle='#020617';ctx.fillRect(0,0,MAP_W,MAP_H);
 const miniCam={x:Math.round(mapCamera.x),y:Math.round(mapCamera.y),viewW:MAP_W,viewH:MAP_H};
 withCamera(ctx,miniCam,()=>{
  drawEditionTilemap(ctx,grid,TILE,miniCam,(c,t,col,row,x,y,size)=>{
   if(!fog[row][col])return;c.fillStyle=t?'#64748b':'#1e3a3a';c.fillRect(x,y,size,size);
  });
  for(const p of route){ctx.fillStyle='#facc15';ctx.fillRect(p.c*TILE+12,p.r*TILE+12,8,8);}
  ctx.fillStyle='#38bdf8';ctx.fillRect(player.col*TILE+8,player.row*TILE+8,16,16);
 });ctx.restore();
 ctx.strokeStyle='#94a3b8';ctx.strokeRect(MAP_X,MAP_Y,MAP_W*MAP_SCALE,MAP_H*MAP_SCALE);
 const chunk=worldToChunk(cam.x,cam.y,256);
 status.textContent=`Floor ${level.stage}/2 · HP ${player.hp} · Gems ${gemsCollected} · Chunk ${chunk.key}`+(outcome==='won'?' · You escaped!':outcome==='lost'?' · Defeated.':'')+(notice?' · '+notice:'');
}
document.getElementById('restart').addEventListener('click',resetGame);
document.getElementById('save').addEventListener('click',saveFloor);
document.getElementById('load').addEventListener('click',loadFloor);
window.addEventListener('keydown',e=>{if(e.target === seedEl)return;if(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.code))e.preventDefault();if(e.code==='KeyR'&&!e.repeat)resetGame();});
resetGame();render();const loop=createFixedTimestepLoop(update,render);loop.start();
'''


def build(workspace: Path) -> RunResult:
    result=RunResult(ok=False,stage='validate',trace=['reviewed_dungeon_adapter'])
    try:
        order,code=reviewed_code();js=code+'\n'+GLUE;syntax=validate(js,'javascript')
        if syntax.status!='passed':raise ValueError('JavaScript syntax could not be verified: '+str(syntax))
        workspace.mkdir(parents=True,exist_ok=True);path=Path(tempfile.mkdtemp(prefix='dungeon-',dir=str(workspace)))
        for name,body in {'index.html':HTML,'style.css':CSS,'game.js':js}.items():(path/name).write_text(body,encoding='utf-8')
        result.project=SimpleNamespace(order=order);result.path,result.ok,result.stage=path,True,'assembled'
        result.trace.extend(['resolved reviewed dependencies','javascript syntax passed','behaviour not verified for this build','real browser not tested'])
        result.message=('Built a small seeded two-floor dungeon from reviewed text skills and adapter code. '
                        'Explore the map, avoid or defeat guards, and find the exits. JavaScript syntax passed; '
                        'this build was not behaviour-tested or tested in a real browser.')
    except (ValueError,OSError,UnicodeError) as exc:
        result.problems.append(str(exc));result.message='Could not assemble dungeon: '+str(exc)
    return result
