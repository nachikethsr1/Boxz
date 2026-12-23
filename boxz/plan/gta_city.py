"""Small reviewed GTA-style prototype assembled from draft text skills.

Only exact pinned snippets are used. Integration code is ours, separate from
those snippets. This is not a general text-skill executor or a full GTA game.
"""
from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

from ..coding.engine import validate
from ..skills.text_registry import TextRegistry
from .orchestrator import RunResult

SELECTED = ('generate_city_grid', 'create_gta_player', 'move_player_topdown',
            'create_vehicle_entity', 'apply_vehicle_acceleration', 'apply_vehicle_steering',
            'move_vehicle_heading', 'enter_nearby_vehicle', 'exit_current_vehicle',
            'create_mission_record', 'check_mission_completion', 'draw_city_tile',
            'vec2_normalize', 'aabb_overlap', 'create_input_mapper')
REVIEWED = {
    'create_grid': 'a3932ceab8846242fe9efdffdf779964d913c0b1c518d47f2f6aa731131c915b',
    'create_city_tile': '9a7672d4082bc18599e1058bb8843ddbd94fec35b90c6ae4d3f842abb0942aef',
    'generate_city_grid': '43d638a024e7d940165aa388a3d076703dbe131ce16c34852e4ac9a50bbb7112',
    'create_entity_id': 'd1378d15c0bc6a27a47af6a8cb659d1c8cfdbe95745641a9e04355b31c8304b3',
    'clamp_number': '22a84881618ba6f57419b23947227aaf6be0d57194034e009aa8be75cf232ec4',
    'create_health_system': '4e26334d57ac3db3b4fe5387aa2e232d1e61eb252dc67a331cff6ce757a957aa',
    'create_gta_player': '10ae35a8005f361be88b7b812f467b5d04ec2aab0dfbcd904bebf595a8bd17b5',
    'move_player_topdown': 'de6dffba64300fd74ec22d893506217d53c62cb97c450ef0855c76ac46d96eb4',
    'create_vehicle_entity': 'f31fbffa63718b5a03bee10d41ed07218d4202290d9a75daf1e51b036a7a7934',
    'apply_vehicle_acceleration': '59a0b1714b2ba75fdca36d8c51efd55194cc8ebca0295d6d68ec10d175e66d81',
    'apply_vehicle_steering': '956b241a38f55e14f8acae2238c19cea7265e7a112ec18acbc3f254d2d2e9346',
    'move_vehicle_heading': '0909fa8fe22b69e0771d4ce4825315fa9ef4f59c3ca54da8f7dc9f173919059b',
    'calculate_distance': '30dc84bdc2d9739f5cc04e78b9bc515dac4d8363d1ac0e1413f9025b5d0912af',
    'enter_nearby_vehicle': '453bc9998e2be1e5d8a79eb4c3f836ff4d5cce0dc9f3796e7601c5ad57f0cf87',
    'exit_current_vehicle': 'c017632881146ff426f6183c89b009e691b8802c4f0b913344a2e235cf8ff1b8',
    'create_mission_record': '1f3e597fb76e17207f2acc1f7dbe3c8c51ff8555cf729258b7a9da623c0d356b',
    'check_mission_completion': 'c2a738db15a783b427487dd1c863b7191a59b803354d55e0c2487e5724f38d70',
    'create_rectangle': 'ec999749da5d2b12520f80fa1c96df41b34bd967f124f2858c74ff3c9643a639',
    'draw_line': 'e9dc92a5c2ddb8d3c03bf8a4eb950a08e4fea1944b2269ceabd74bf78c66c510',
    'draw_dashed_line': 'f6c6acc64ffcec60f8f8444c368dc6937ce4e3fc24a290051141b6603fda595e',
    'draw_city_tile': 'fc07f57c8b7eb430f7bf0c6477e82329291843d621b00a9f82c919602085710d',
    'vec2_create': '01c7af9015a86cdde56863f4edae2aae6685262990d6fdd1709d280f77f23d56',
    'vec2_length': '65ef689daa9d5e83691aa172a3b89dc0287d51a084d75ff7af012968a8db089c',
    'vec2_normalize': 'd4b649c9bca0457d4cb0507637ecc25d7d238636898b7eef967cec289b4e2088',
    'aabb_overlap': 'e742cc3cd9dcb95b7c1c520d824dbec42d1dd3e1de4a5f49a20931594aabe520',
    'create_input_mapper': '678d0ffc70263c4ad4fe1fff5eb29b889bdd15c4b0dc9b8455ef37f73564e757',
}


def matches(message: str) -> bool:
    text = message.lower()
    return bool(re.search(r'\b(?:gta|grand theft auto)\b', text) or
                (re.search(r'\b(?:city|open.world)\b', text) and
                 re.search(r'\b(?:car|cars|vehicle|driv\w*)\b', text)))


def unsupported(message: str) -> list[str]:
    # A limited fixed prototype must not silently impersonate a complex request.
    terms = {'police': r'\b(?:police|cops?|wanted)\b',
             'shooting and weapons': r'\b(?:shoot\w*|guns?|weapons?|combat)\b',
             'traffic and pedestrians': r'\b(?:traffic|pedestrians?|npcs?)\b',
             'multiplayer': r'\b(?:multiplayer|online|co.op)\b',
             '3D': r'\b3d\b'}
    return [label for label, pattern in terms.items() if re.search(pattern, message, re.I)]


def reviewed_code(registry: TextRegistry | None = None) -> tuple[list[str], str]:
    registry = registry or TextRegistry.load()
    resolved = registry.resolve_dependencies(SELECTED)
    if not resolved['ok']:
        raise ValueError('Unresolved dependencies: ' + '; '.join(resolved['errors']))
    order = resolved['order']
    if order != list(REVIEWED):
        raise ValueError('Dependency set changed; review is required before building.')
    parts = []
    for sid in order:
        skill = registry.get_skill(sid)
        code = skill.fields.get('IMPLEMENTATION') or skill.fields.get('CODE') or ''
        if hashlib.sha256(code.encode('utf-8')).hexdigest() != REVIEWED[sid]:
            raise ValueError(f'Skill {sid} changed; review is required before building.')
        parts.append('// Original text skill: ' + sid + '\n' + code)
    return order, '\n\n'.join(parts)


HTML = '''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Boxz City Prototype</title>
<link rel="stylesheet" href="style.css">
</head><body><main><h1>City prototype</h1><p>Walk: WASD / arrow keys. Near the car, press E to enter or exit. Drive: W/S accelerate or reverse; A/D steer. Reach the gold checkpoint. R restarts.</p><p id="status" aria-live="polite"></p><canvas id="city" width="800" height="600" aria-label="Top-down city game"></canvas><p>Small prototype: no police, traffic, weapons, or multiplayer. Keyboard required.</p></main>
<script src="game.js"></script>
</body></html>'''
CSS = '''* { box-sizing: border-box; } body { margin: 0; color: #e5e7eb; background: #101827; font: 16px system-ui, sans-serif; } main { max-width: 850px; margin: auto; padding: 1rem; } canvas { width: 100%; height: auto; background: #334155; border: 2px solid #64748b; display: block; } #status { color: #fde68a; font-weight: bold; }'''

# Glue is authored here. It does not change the original skill source above.
GLUE = r'''
// Adapter glue: world loop, bounding-box collision, UI and drawing.
const canvas = document.getElementById('city');
const ctx = canvas.getContext('2d');
const status = document.getElementById('status');
const bindings = {left: ['KeyA', 'ArrowLeft'], right: ['KeyD', 'ArrowRight'],
  up: ['KeyW', 'ArrowUp'], down: ['KeyS', 'ArrowDown']};
let input = createInputMapper(bindings);
const tileSize = 100, cols = 8, rows = 6;
const city = generateCityGrid(cols, rows, tileSize, 4);
let player, car, mission;
function resetGame() {
  player = createGtaPlayer(35, 50);
  car = createVehicleEntity(70, 50);
  mission = createMissionRecord('Reach the checkpoint', 450, 450, 100, 30);
  mission.status = 'active';
  input.destroy();
  input = createInputMapper(bindings);
}
function blocked(x, y, radius) {
  const bounds = {x: x - radius, y: y - radius, width: radius * 2, height: radius * 2};
  if (bounds.x < 0 || bounds.y < 0 || bounds.x + bounds.width > canvas.width ||
      bounds.y + bounds.height > canvas.height) return true;
  for (const row of city) for (const tile of row) {
    if (tile.type === 'building' && aabbOverlap(bounds,
        {x: tile.x, y: tile.y, width: tile.size, height: tile.size})) return true;
  }
  return false;
}
function interact() {
  if (player.state === 'on_foot') enterNearbyVehicle(player, [car]);
  else {
    const before = {x: player.x, y: player.y};
    exitCurrentVehicle(player, [car]);
    if (blocked(player.x, player.y, player.radius)) {
      player.x = before.x; player.y = before.y;
      player.state = 'driving'; player.vehicleId = car.id; car.driverId = player.id;
    }
  }
}
window.addEventListener('keydown', e => {
  if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space'].includes(e.code)) e.preventDefault();
  if (!e.repeat && e.code === 'KeyE') interact();
  if (!e.repeat && e.code === 'KeyR') resetGame();
});
function step(delta) {
  delta = Math.max(0, Math.min(delta, 0.05));
  const x = Number(input.isHeld('right')) - Number(input.isHeld('left'));
  const y = Number(input.isHeld('down')) - Number(input.isHeld('up'));
  if (player.state === 'on_foot') {
    const length = Math.hypot(x, y) || 1, oldX = player.x, oldY = player.y;
    movePlayerTopdown(player, {x: x / length, y: y / length}, delta);
    if (blocked(player.x, player.y, player.radius)) { player.x = oldX; player.y = oldY; }
  } else {
    const oldX = car.x, oldY = car.y;
    applyVehicleAcceleration(car, -y, delta);
    applyVehicleSteering(car, x, delta);
    moveVehicleHeading(car, delta);
    // A conservative square around the rotated car, not pixel-perfect collision.
    if (blocked(car.x, car.y, Math.hypot(car.length, car.width) / 2)) {
      car.x = oldX; car.y = oldY; car.speed = 0;
    }
    player.x = car.x; player.y = car.y;
  }
  checkMissionCompletion(mission, player);
  status.textContent = (mission.status === 'completed' ? 'Checkpoint reached! ' : 'Reach the gold checkpoint. ')
    + 'Money: $' + player.money + ' · ' + (player.state === 'driving' ? 'Driving' : 'On foot');
  input.endFrame();
}
function draw() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  for (const row of city) for (const tile of row) drawCityTile(ctx, tile);
  ctx.beginPath(); ctx.arc(mission.targetX, mission.targetY, mission.radius, 0, Math.PI * 2);
  ctx.strokeStyle = mission.status === 'completed' ? '#22c55e' : '#facc15'; ctx.lineWidth = 5; ctx.stroke();
  ctx.save(); ctx.translate(car.x, car.y); ctx.rotate(car.angle);
  ctx.fillStyle = '#ef4444'; ctx.fillRect(-car.length / 2, -car.width / 2, car.length, car.width);
  ctx.fillStyle = '#bfdbfe'; ctx.fillRect(3, -car.width / 2 + 3, 8, car.width - 6); ctx.restore();
  if (player.state === 'on_foot') {
    ctx.beginPath(); ctx.arc(player.x, player.y, player.radius, 0, Math.PI * 2);
    ctx.fillStyle = '#38bdf8'; ctx.fill();
  }
}
resetGame(); step(0); draw();
let previous = null;
function frame(time) {
  if (previous !== null) step((time - previous) / 1000);
  previous = time; draw(); requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
'''


def build(workspace: Path) -> RunResult:
    result = RunResult(ok=False, stage='validate', trace=['gta_text_skills_adapter'])
    try:
        order, code = reviewed_code()
        js = code + '\n' + GLUE
        syntax = validate(js, 'javascript')
        if syntax.status != 'passed':
            raise ValueError('JavaScript syntax could not be verified: ' + str(syntax))
        workspace.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix='gta-city-', dir=str(workspace)))
        for name, body in {'index.html': HTML, 'style.css': CSS, 'game.js': js}.items():
            (path / name).write_text(body, encoding='utf-8')
        result.project = SimpleNamespace(order=order)
        result.path = path
        result.ok = True
        result.stage = 'assembled'
        result.trace.extend(['resolved reviewed dependencies', 'javascript syntax passed',
                             'behaviour not verified for this build', 'real browser not tested'])
        result.message = ('Built a small top-down city prototype from reviewed GTA text skills and adapter code. '
                          'Walk, enter and drive one car, and reach one checkpoint. '
                          'No police, traffic, weapons, multiplayer, or mobile controls. '
                          'JavaScript syntax passed; this build was not behaviour-tested or tested in a real browser.')
    except (ValueError, OSError, UnicodeError) as exc:
        result.problems.append(str(exc))
        result.message = 'Could not assemble the GTA prototype: ' + str(exc)
    return result
