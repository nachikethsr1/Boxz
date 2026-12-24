"""Two explicit grid-game plans from reviewed text skills, not a general composer."""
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
    'swap_grid_cells': '51b78d747ff0754bc268877f42db03db4f1475ddb89d1df1db6d75ace341e3fd',
    'find_match3_runs': '40752c7abb25d016f22b965d4fe7f11930abc5596496b6e59ba1a318e496f33c',
    'collapse_grid_gravity': '29c781422a7e08c8472c45c5559e405777ad8e38fbd21c40ec1c04196539c02f',
    'slide_merge_2048_row': '4ba1c1141ca09cf9f51e546546807d9e6d52f60f1be9e1d19f4eabf2c3ac497d',
    'rotate_matrix_cw': '11fef28be5aa9f0a51aca7ca2515a1bc4c3fc2740db6eb7ea09d32052bf545cd',
    'seeded_rng_range': '3b1b4bcdbf16ea1e885f44b355aea92e37800fae4ffa7148790336d20bbda41f',
    'create_command_history': '31b14e3934e45b19db8eaf2bdbd4b510ff215efa4ebb7f50bb306717fa064786',
    'try_sokoban_push': 'aa305d08aaa2bd4806493a9f4f0960286b4fc91ed6ee464f02ed735b8ba5a906',
    'check_grid_win_pattern': 'd4af847c311e058ae4dc9bda5da260aac32c845e0f49a846c8533157d8a8177c',
}
PLANS = {
    'match3': ('swap_grid_cells', 'find_match3_runs', 'collapse_grid_gravity', 'seeded_rng_range', 'create_command_history'),
    '2048': ('slide_merge_2048_row', 'rotate_matrix_cw', 'seeded_rng_range', 'create_command_history'),
    'sokoban': ('try_sokoban_push', 'check_grid_win_pattern', 'create_command_history'),
}


def matches(message: str) -> str | None:
    """Do not silently replace a more specific request with a fixed demo."""
    text = re.sub(r'\s+(?:build|make|create)\s+(?:it|this|that)[.!?]*\s*$', '', message, flags=re.I)
    m = re.fullmatch(r'\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+'
                     r'(?:(?:me|us)\s+)?(?:a\s+)?(?:simple\s+|basic\s+)?'
                     r'(2048|sokoban|match[ -]?3)(?:\s+(?:game|puzzle))?[.!?]*\s*', text, re.I)
    return re.sub(r'[ -]', '', m.group(1).lower()) if m else None


def is_grid_build_request(message: str) -> bool:
    """Recognize specific grid-game requests that the fixed plans cannot satisfy."""
    return bool(re.search(r'\b(?:make|build|create)\b', message, re.I) and
                re.search(r'\b(?:2048|sokoban|match[ -]?3)\b', message, re.I))


def reviewed_code(kind: str, registry: TextRegistry | None = None) -> tuple[list[str], str]:
    if kind not in PLANS:
        raise ValueError('Unknown grid game')
    registry = registry or TextRegistry.load()
    plan = PLANS[kind]
    resolution = registry.resolve_dependencies(plan)
    if not resolution['ok'] or resolution['order'] != list(plan):
        raise ValueError('Grid-game dependencies changed or are unresolved; review required')
    parts = []
    for sid in plan:
        skill = registry.get_skill(sid)
        if not skill.fields.get('LANGUAGE', '').lower().startswith('javascript'):
            raise ValueError(f'{sid} language changed; review required')
        code = skill.fields.get('IMPLEMENTATION', '')
        if hashlib.sha256(code.encode()).hexdigest() != REVIEWED[sid]:
            raise ValueError(f'{sid} changed; review required')
        parts.append('// Original text skill: ' + sid + '\n' + code)
    return list(plan), '\n\n'.join(parts)


CSS = '''*{box-sizing:border-box}body{font:16px system-ui,sans-serif;background:#111827;color:#f8fafc;margin:0}main{max-width:560px;margin:auto;padding:1rem}#board{display:grid;gap:4px;background:#475569;padding:6px;border-radius:8px}.cell{display:grid;place-items:center;aspect-ratio:1;border-radius:4px;background:#cbd5e1;color:#172033;font-weight:bold;font-size:clamp(14px,5vw,26px)}.wall{background:#334155}.goal{background:#facc15}.crate{background:#d97706}.player{background:#38bdf8}button{font:inherit;padding:.55rem .8rem;margin:.2rem;border:0;border-radius:6px;cursor:pointer}#controls{margin-top:1rem}#status{min-height:1.5em}'''
HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxz Grid Game</title><link rel="stylesheet" href="style.css"></head><body><main><h1 id="title">Grid game</h1><p id="instructions"></p><p id="status" aria-live="polite"></p><div id="board" role="grid" aria-label="Game board"></div><div id="controls"><button data-action="up" aria-label="Up">↑</button><button data-action="left" aria-label="Left">←</button><button data-action="down" aria-label="Down">↓</button><button data-action="right" aria-label="Right">→</button><br><button data-action="select" id="select">Select</button><button data-action="undo">Undo</button><button data-action="redo">Redo</button><button data-action="restart">Restart</button></div></main><script src="game.js"></script></body></html>'''

COMMON = r'''
const boardEl = document.getElementById('board');
const statusEl = document.getElementById('status');
const titleEl = document.getElementById('title');
const instructionsEl = document.getElementById('instructions');
const controlsEl = document.getElementById('controls');
let history;
if (typeof selectCell !== 'function') document.getElementById('select').hidden = true;
function cell(text, style) {
  const item = document.createElement('div');
  item.className = 'cell' + (style ? ' ' + style : '');
  item.setAttribute('role', 'gridcell');
  item.textContent = text;
  boardEl.appendChild(item);
}
function renderBoard(rows, cols) {
  boardEl.textContent = '';
  boardEl.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) drawCell(r, c);
}
function action(name) {
  if (name === 'restart') resetGame();
  else if (name === 'undo') history.undo();
  else if (name === 'redo') history.redo();
  else if (name === 'select' && typeof selectCell === 'function') selectCell();
  else if (['up','down','left','right'].includes(name)) move(name);
  render();
}
controlsEl.addEventListener('click', e => {
  const btn = e.target.closest('button[data-action]');
  if (btn && controlsEl.contains(btn)) action(btn.dataset.action);
});
window.addEventListener('keydown', e => {
  const keys = {ArrowUp:'up',ArrowDown:'down',ArrowLeft:'left',ArrowRight:'right',
    KeyW:'up',KeyS:'down',KeyA:'left',KeyD:'right',KeyZ:'undo',KeyY:'redo',KeyR:'restart',Enter:'select',Space:'select'};
  const name = keys[e.code];
  if (name) { e.preventDefault(); if (!e.repeat) action(name); }
});
'''
GAME_MATCH3 = r'''
let board, score, cursor, selected;
function initialBoard() {
  const grid = Array.from({length:5}, (_,r) => Array.from({length:5}, (_,c) => (r*2+c)%5));
  grid[0][0]=0; grid[0][1]=1; grid[0][2]=0; grid[1][1]=0;
  return grid;
}
function snapshot() { return {board:board.map(row=>row.slice()),score}; }
function restore(s) { board=s.board.map(row=>row.slice());score=s.score;selected=null; }
function resetGame() { board=initialBoard();score=0;cursor={r:0,c:0};selected=null;history=createCommandHistory(); }
function move(dir) {
  const [dr,dc] = {up:[-1,0],down:[1,0],left:[0,-1],right:[0,1]}[dir];
  cursor.r=Math.max(0,Math.min(4,cursor.r+dr)); cursor.c=Math.max(0,Math.min(4,cursor.c+dc));
}
function hasPossibleMove() {
  for (let r=0;r<5;r++) for(let c=0;c<5;c++) for (const [dr,dc] of [[0,1],[1,0]]) {
    if(r+dr>=5||c+dc>=5) continue;
    swapAdjacentCells(board,c,r,c+dc,r+dr);
    const possible=findMatchRuns(board).length>0;
    swapAdjacentCells(board,c,r,c+dc,r+dr);
    if(possible) return true;
  }
  return false;
}
function selectCell() {
  if (!selected) { selected={...cursor}; return; }
  const prev=selected; selected=null;
  if (prev.r===cursor.r && prev.c===cursor.c) return;
  const before=snapshot();
  if (!swapAdjacentCells(board,prev.c,prev.r,cursor.c,cursor.r)) return;
  if (!findMatchRuns(board).length) { restore(before); return; }
  // Cascades are bounded so even adversarial random sources cannot hang the UI.
  let runs, cascades=0;
  while ((runs=findMatchRuns(board)).length && cascades++<40) {
    score += runs.length*10;
    for (const {r,c} of runs) board[r][c]=null;
    collapseGridColumns(board,()=>Math.floor(randomFloat(0,5)));
  }
  if (findMatchRuns(board).length || !hasPossibleMove()) board=initialBoard();
  const after=snapshot(); history.execute({do(){restore(after)},undo(){restore(before)}});
}
function drawCell(r,c) {
  const marks=['●','◆','▲','■','★'];
  let style = (cursor.r===r && cursor.c===c) ? 'player' : '';
  if (selected && selected.r===r && selected.c===c) style='goal';
  cell(marks[board[r][c]],style);
}
function render() {
  titleEl.textContent='Match 3';
  instructionsEl.textContent='Use arrows or WASD to move the cursor. Select two adjacent tiles with Enter or Select; match three. Z undoes, Y redoes, R restarts.';
  statusEl.textContent=`Score: ${score}` + (selected ? ' · Choose an adjacent tile.' : '');
  renderBoard(5,5);
}
resetGame(); render();
'''
GAME_2048 = r'''
let board, score;
function snapshot() { return {board: board.map(row => row.slice()), score}; }
function restore(s) { board = s.board.map(row => row.slice()); score = s.score; }
function spawn() {
  const empty = [];
  for (let r=0;r<4;r++) for (let c=0;c<4;c++) if (!board[r][c]) empty.push([r,c]);
  if (!empty.length) return;
  const [r,c] = empty[Math.floor(randomFloat(0, empty.length))];
  board[r][c] = randomFloat(0, 1) < .9 ? 2 : 4;
}
function resetGame() {
  board = Array.from({length:4}, () => [0,0,0,0]); score = 0;
  history = createCommandHistory(); spawn(); spawn();
}
function move(dir) {
  const rotations = {left:0,down:1,right:2,up:3}[dir];
  const before = snapshot(); let rotated = board.map(row => row.slice()), points = 0;
  for (let i=0;i<rotations;i++) rotated = rotateMatrixCW(rotated);
  rotated = rotated.map(row => { const result = slideRowLeft(row); points += result.gained; return result.row; });
  for (let i=0;i<(4-rotations)%4;i++) rotated = rotateMatrixCW(rotated);
  if (JSON.stringify(rotated) === JSON.stringify(board)) return;
  board = rotated; score += points; spawn();
  const after = snapshot();
  history.execute({do(){restore(after)}, undo(){restore(before)}});
}
function drawCell(r,c) { cell(board[r][c] ? String(board[r][c]) : '', ''); }
function render() {
  titleEl.textContent = '2048'; instructionsEl.textContent = 'Combine matching tiles. Arrows or WASD move; Z undoes, Y redoes, R restarts.';
  const win = board.some(row => row.some(v => v >= 2048));
  const canMove = board.some((row,r) => row.some((v,c) => !v || (c<3 && v===row[c+1]) || (r<3 && v===board[r+1][c])));
  statusEl.textContent = `Score: ${score}` + (win ? ' · 2048 reached!' : !canMove ? ' · No moves left.' : '');
  renderBoard(4,4);
}
resetGame(); render();
'''
GAME_SOKOBAN = r'''
const walls = [
 [1,1,1,1,1,1,1],
 [1,0,0,0,0,0,1],
 [1,0,0,0,0,0,1],
 [1,0,0,0,0,0,1],
 [1,1,1,1,1,1,1]
];
const goals = ['2,4'];
let player, crates, moves;
function snapshot() { return {player:{...player}, crates:[...crates], moves}; }
function restore(s) { player = {...s.player}; crates = new Set(s.crates); moves = s.moves; }
function resetGame() { player = {r:2,c:2}; crates = new Set(['2,3']); moves = 0; history = createCommandHistory(); }
function move(dir) {
  const [dr,dc] = {up:[-1,0],down:[1,0],left:[0,-1],right:[0,1]}[dir];
  const before = snapshot();
  if (!trySokobanMove(walls, crates, player, dr, dc)) return;
  moves++; const after = snapshot();
  history.execute({do(){restore(after)}, undo(){restore(before)}});
}
function drawCell(r,c) {
  const key = `${r},${c}`, goal = goals.includes(key);
  if (walls[r][c]) cell('','wall');
  else if (player.r === r && player.c === c) cell('●','player');
  else if (crates.has(key)) cell(goal ? '✓' : '■','crate');
  else cell(goal ? '✦' : '',goal ? 'goal' : '');
}
function render() {
  titleEl.textContent = 'Sokoban'; instructionsEl.textContent = 'Push the crate onto the gold goal. Arrows or WASD move; Z undoes, Y redoes, R restarts.';
  statusEl.textContent = `Moves: ${moves}` + (allGoalsCovered(goals, crates) ? ' · Puzzle complete!' : '');
  renderBoard(walls.length,walls[0].length);
}
resetGame(); render();
'''


def build(kind: str, workspace: Path) -> RunResult:
    result = RunResult(ok=False, stage='validate', trace=['reviewed_grid_game_adapter'])
    try:
        order, code = reviewed_code(kind)
        js = code + '\n' + COMMON + {'2048': GAME_2048, 'sokoban': GAME_SOKOBAN, 'match3': GAME_MATCH3}[kind]
        syntax = validate(js, 'javascript')
        if syntax.status != 'passed':
            raise ValueError('JavaScript syntax could not be verified: ' + str(syntax))
        workspace.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix='grid-game-', dir=str(workspace)))
        for name, body in {'index.html': HTML, 'style.css': CSS, 'game.js': js}.items():
            (path / name).write_text(body, encoding='utf-8')
        result.project = SimpleNamespace(order=order)
        result.path, result.ok, result.stage = path, True, 'assembled'
        result.trace.extend(['resolved reviewed dependencies', 'javascript syntax passed',
                             'behaviour not verified for this build', 'real browser not tested'])
        result.message = (f'Built a basic {kind} game from reviewed text skills and adapter code. '
                          'Supports keyboard, on-screen controls, undo, redo and restart. '
                          'JavaScript syntax passed; this build was not behaviour-tested or tested in a real browser.')
    except (ValueError, OSError, UnicodeError) as exc:
        result.problems.append(str(exc))
        result.message = 'Could not assemble the grid game: ' + str(exc)
    return result
