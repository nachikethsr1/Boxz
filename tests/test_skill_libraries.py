"""Structural checks for the reorganized, still-draft text skill libraries."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1] / 'skills' / 'libraries'
LIBRARIES = ('skills_basic_medium.txt', 'skills_advanced.txt', 'skills_open_world.txt')
BLOCK = re.compile(r'^=== SKILL: ([a-z][a-z0-9_]*)\n(.*?)^=== END SKILL[ \t]*$', re.M | re.S)


def load():
    result = {}
    counts = {}
    for filename in LIBRARIES:
        text = (ROOT / filename).read_text(encoding='utf-8')
        matches = list(BLOCK.finditer(text))
        assert len(matches) == len(re.findall(r'^=== SKILL:', text, re.M))
        assert len(matches) == len(re.findall(r'^=== END SKILL', text, re.M))
        counts[filename] = len(matches)
        for match in matches:
            sid, block = match.group(1), match.group(2)
            assert sid not in result, f'duplicate skill: {sid}'
            result[sid] = (filename, block)
    return result, counts


def test_all_skills_are_present_and_unique():
    skills, counts = load()
    assert counts == {'skills_basic_medium.txt': 256,
                      'skills_advanced.txt': 16,
                      'skills_open_world.txt': 39}
    assert len(skills) == 311
    assert 'const player = {' in skills['create_object'][1]
    assert 'function createEntity(' in skills['create_entity_object'][1]


def test_advanced_and_open_world_references_resolve():
    skills, _ = load()
    for sid, (filename, body) in skills.items():
        if filename not in ('skills_advanced.txt', 'skills_open_world.txt') and not re.search(r'^LEVEL:', body, re.M):
            continue
        match = re.search(r'^DEPENDS_ON:[ \t]*(.*?)(?=^[A-Z][A-Z _]*:)', body, re.M | re.S)
        assert match, sid
        value = match.group(1).strip()
        deps = re.findall(r'^-\s*([a-z][a-z0-9_]*)', value, re.M)
        assert value.upper() == 'NONE' or deps, (sid, value)
        for dep in deps:
            assert dep in skills, (sid, dep)


def test_declared_dependency_graph_has_no_cycles():
    skills, _ = load()
    graph = {}
    for sid, (_, body) in skills.items():
        if re.search(r'^LEVEL:', body, re.M):
            value = re.search(r'^DEPENDS_ON:[ \t]*(.*?)(?=^[A-Z][A-Z _]*:)', body, re.M | re.S).group(1).strip()
            deps = re.findall(r'^-\s*([a-z][a-z0-9_]*)', value, re.M)
        else:
            value = re.search(r'^DEPENDS_ON:[ \t]*(.*?)$', body, re.M).group(1).strip()
            deps = [] if value.lower() == 'none' else [x.strip() for x in value.split(',')]
        graph[sid] = [dep for dep in deps if dep in skills]
    visiting, done = set(), set()

    def visit(sid):
        assert sid not in visiting, f'dependency cycle at {sid}'
        if sid in done:
            return
        visiting.add(sid)
        for dep in graph[sid]:
            visit(dep)
        visiting.remove(sid)
        done.add(sid)

    for sid in graph:
        visit(sid)


def test_advanced_levels_and_open_world_scope():
    skills, _ = load()
    for sid, (filename, body) in skills.items():
        if filename == 'skills_advanced.txt':
            assert re.search(r'^LEVEL:\s*(ADVANCED|ULTRA)\s*$', body, re.M), sid
    assert skills['create_mission_record'][0] == 'skills_open_world.txt'
    assert skills['create_vehicle_entity'][0] == 'skills_open_world.txt'


def test_javascript_snippets_parse():
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    skills, _ = load()
    checked = 0
    for sid, (_, body) in skills.items():
        if re.search(r'^IMPLEMENTATION:', body, re.M):
            pattern = r'^IMPLEMENTATION:\s*\n(.*?)^USAGE:'
        elif re.search(r'^LEVEL:', body, re.M):
            pattern = r'^CODE:\s*\n(.*?)^EXAMPLE:'
        else:
            pattern = r'^CODE:\s*\n```javascript\n(.*?)^```\s*$'
        match = re.search(pattern, body, re.M | re.S)
        if not match:
            continue  # Original HTML and CSS blocks are not JavaScript.
        checked += 1
        result = subprocess.run([node, '--check'], input=match.group(1),
                                capture_output=True, text=True)
        assert result.returncode == 0, f'{sid}: {result.stderr}'
    assert checked == 238


def test_selected_open_world_skills_work_together(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    skills, _ = load()
    universal = ['clamp_number', 'create_health_system', 'calculate_distance', 'create_grid']
    gta = ['create_entity_id', 'create_city_tile', 'generate_city_grid',
           'create_gta_player', 'create_vehicle_entity', 'enter_nearby_vehicle',
           'exit_current_vehicle', 'create_mission_record', 'check_mission_completion',
           'create_wanted_state', 'add_wanted_heat', 'update_wanted_decay',
           'apply_vehicle_acceleration']
    code = []
    for sid in universal:
        body = skills[sid][1]
        code.append(re.search(r'^CODE:\s*\n(.*?)^EXAMPLE:', body, re.M | re.S).group(1))
    for sid in gta:
        body = skills[sid][1]
        code.append(re.search(r'^IMPLEMENTATION:\s*\n(.*?)^USAGE:', body, re.M | re.S).group(1))
    checks = r'''
const assert = require('assert');
const grid = generateCityGrid(6, 6, 128, 4);
assert.equal(grid.length, 6);
assert.equal(grid[0][0].type, 'intersection');
assert.equal(grid[0][2].type, 'road_h');
const player = createGtaPlayer(0, 0);
const car = createVehicleEntity(5, 5);
assert.equal(enterNearbyVehicle(player, [car]), car);
assert.equal(player.state, 'driving');
assert.equal(car.driverId, player.id);
applyVehicleAcceleration(car, 1, 0.1);
assert(car.speed > 0);
assert(exitCurrentVehicle(player, [car]));
assert.equal(player.state, 'on_foot');
assert.equal(car.driverId, null);
const mission = createMissionRecord('test', player.x, player.y, 25);
mission.status = 'active';
assert(checkMissionCompletion(mission, player));
assert.equal(player.money, 25);
assert(!checkMissionCompletion(mission, player));
assert.equal(player.money, 25);
const wanted = createWantedState();
assert.equal(addWantedHeat(wanted, 100), 1);
updateWantedDecay(wanted, false, 13);
updateWantedDecay(wanted, false, 4);
assert.equal(wanted.stars, 0);
'''
    path = tmp_path / 'open_world.cjs'
    path.write_text('\n'.join(code) + checks, encoding='utf-8')
    result = subprocess.run([node, str(path)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
