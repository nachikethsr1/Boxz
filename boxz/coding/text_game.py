"""A narrowly reviewed adapter from text snippets to a playable platform game.

Only the allowlisted, exact reviewed snippet versions are used. This is not a
free-form JavaScript composer: arbitrary snippets from the user-authored file
must not silently become executable just because a skill ID matches.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Dict

from .customize import GeneratedProject
from ..skills.text_registry import TextRegistry

SOURCE = Path(__file__).resolve().parents[2] / "skills_basic_medium.txt"
REVIEWED = {
    "create_webpage": "3dd0193a30f840c28cff811f17089e28a490a66c97a7d230455302d7821f89d5",
    "add_canvas": "bd61768e02cf9f54145a0da1edf78a836f2eb26a54ee8aef24612f39b4506d23",
    "link_js": "dc36a09dcbe6b1ce6f07429b9fd419ef7744660005fa0fb4b75016353cedc186",
    "link_css": "f035d0c379e8843b919fed9a35d4cb03e7e93845965c4d741cd79a6ed6e76e00",
    "css_reset": "29a458d154087dad1b1bbc8e6d5256bef23937174901bef4cfbfce60b3f6efd3",
    "style_canvas": "39ac292b108557b342a4003e51e122cc170fe87a7567f6c6e7e05e26159ad8a0",
    "create_platformer_player": "7828b80c9a9dcb01d1b0a8525f4ec53edcd5610d9817ed0986a2e922fec480ba",
    "platforms": "348c1286a10e1cffff6ff323a1d62660a3c73423a7f1dc7a7f33ac5bfbc53439",
    "rectangles_collide": "c8e7ffbd60c279adbe2f6905f94a5b772544f72f74c2069d4e6a271b3e9bdda0",
    "platformer_move_x": "ef8f5a890862ce1f581b842b6788ac8e652aabaed4d2a659c2e4e4aed2db3f3c",
    "apply_gravity": "25c291c3cd5907ad3762a93c7b7ecf8b2a537442bf16b8b650064d0f988ee123",
    "jump": "d45c00243c6d8861d4cb3792cdc98bb45c2c0e094ca841af5961e210c1f937d3",
    "move_and_collide": "aabd21c0acf5fddf0cf728795ee04fad034a3d800948b5d6fb05f4b3b1e99d03",
    "draw_box_canvas": "04b2215150d56ea1d379fa6e904287c1e5926d75ecc06438d5bc6d14b2c3cf30",
    "read_controls": "0ce79fc88a80e77f0105642c42dc6d6a6d72624356ba45e2db21327c0695cab6",
}

# This fixed plan is intentionally curated, not guessed from DEPENDS_ON. The
# original metadata refers to absent skills and rectangles_collide incorrectly
# requires create_object, which conflicts with create_platformer_player. The
# adapter supplies input, canvas, loop and drawing glue exactly once.
JS_PLAN = ("create_platformer_player", "draw_box_canvas", "rectangles_collide",
           "read_controls", "platformer_move_x", "apply_gravity", "jump",
           "platforms", "move_and_collide")


class TextGameError(ValueError):
    pass


# The 2D snippets are separately pinned; registry membership alone does not
# grant permission to execute arbitrary uploaded code.
PLATFORMER_2D = {
    "create_coyote_timer": "001c1d0fd322b49259161c39ae385606ea1d6537b11faeb5209142515492f613",
    "create_jump_buffer": "97aa4f780049785a9ae0f118bfea8b87a2da87a5d77f420fc7d5637f08a55e5b",
    "create_checkpoint_system": "b0f2ac39eb48bde30ddf804f3ebaaac3758b7fe9d625a27f583fd05db11d0627",
    "apply_variable_jump_cut": "012842f7dbdd5141b9a02b00ad7d150598484129b5aa46fa7be12a7cfcec5960",
    "update_horizontal_accel": "9457afd7ee9a58cfdb9ad8d5b33cb759720e7b3fa246bc95121d44d7fcf44668",
    "create_dash_ability": "273cc3946c0ef96c7eedcba059112ae377ab6d4a3e7afcbe998421f98be85e9f",
    "resolve_one_way_platform": "4c591672075d2e22f0e996636b75982e9bf792ff89cdaf290c3b9e7b3d427350",
    "update_moving_platform": "8291c1d88cae4b8fd14a48fb2672e536077aa1377cfa5ccf03d1a7b4c421a22f",
    "update_ladder_climb": "5ed684a3d51afa35c762cc814b1a7432af6f4dd6eb5548fcf5583c04917da60e",
    "update_wall_slide_jump": "3b194b4a30038bf64cd0d0b6a268861b2e9e5a2b8fd6f76975ccff59172130c5",
}


def load_reviewed_2d(registry: TextRegistry | None = None) -> Dict[str, str]:
    registry = registry or TextRegistry.load()
    resolved = registry.resolve_dependencies(PLATFORMER_2D)
    if not resolved['ok'] or resolved['order'] != list(PLATFORMER_2D):
        raise TextGameError("2D skill dependencies changed or are unresolved; review required")
    result = {}
    for sid, expected in PLATFORMER_2D.items():
        code = registry.get_skill(sid).fields.get('IMPLEMENTATION', '')
        if hashlib.sha256(code.encode('utf-8')).hexdigest() != expected:
            raise TextGameError(f"Skill {sid} has changed; it needs review before building")
        result[sid] = code
    return result


def load_reviewed(path: Path = SOURCE) -> Dict[str, str]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise TextGameError(f"Cannot read text skill file: {exc}") from exc
    headers = list(re.finditer(r"^=== SKILL: ([a-z][a-z0-9_]*)\s*$", text, re.M))
    found: Dict[str, str] = {}
    for index, match in enumerate(headers):
        sid = match.group(1)
        if sid not in REVIEWED:
            continue
        if sid in found:
            raise TextGameError(f"Duplicate reviewed skill: {sid}")
        stop = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        section = text[match.end():stop]
        end = re.search(r"^=== END SKILL\s*$", section, re.M)
        if not end:
            raise TextGameError(f"Missing end marker: {sid}")
        section = section[:end.start()]
        lang = re.findall(r"^LANGUAGE: (html|css|javascript)\s*$", section, re.M)
        code = re.findall(r"^CODE:\s*\n```(?:html|css|javascript)\n(.*?)^```\s*$", section, re.M | re.S)
        if len(lang) != 1 or len(code) != 1:
            raise TextGameError(f"Malformed code block: {sid}")
        if hashlib.sha256(code[0].encode("utf-8")).hexdigest() != REVIEWED[sid]:
            raise TextGameError(f"Skill {sid} has changed; it needs review before building")
        found[sid] = code[0]
    missing = set(REVIEWED) - found.keys()
    if missing:
        raise TextGameError("Missing reviewed skills: " + ", ".join(sorted(missing)))
    return found


# Only exact, simple requests are routed to this experimental adapter. A richer
# request remains with the existing planner rather than silently losing features.
def matches_request(text: str) -> bool:
    return bool(re.fullmatch(
        r"\s*(?:(?:can you|please)\s+)?(?:make|build|create)\s+(?:(?:me|us)\s+)?(?:a\s+)?(?:simple\s+|basic\s+)?(?:platformer(?:\s+game)?|platform\s+game)[.!?]*\s*",
        text, flags=re.I))


_GLUE = r'''// Adapter glue: single input map and fixed-step loop.
const canvas = document.getElementById("gameCanvas");
const ctx = canvas.getContext("2d");
const keys = Object.create(null);
window.addEventListener("keydown", e => {
  if (["ArrowLeft", "ArrowRight", "ArrowUp", " "].includes(e.key)) e.preventDefault();
  keys[e.key] = true;
});
window.addEventListener("keyup", e => { keys[e.key] = false; });
window.addEventListener("blur", () => { for (const k of Object.keys(keys)) delete keys[k]; });
let won = false;
let coyote = createCoyoteTimer(), jumpBuffer = createJumpBuffer(), jumpWasHeld = false;
let dash = createDashAbility(7, 0.14, 0.9), dashWasHeld = false;
const checkpoint = createCheckpointSystem(player.startX, player.startY);
const goal = {x: 680, y: 90, width: 25, height: 50};
const ladder = {x: 742, y: 160, width: 38, height: 200};
const moving = {x: 20, y: 175, width: 65, height: 12, t: 0, dir: 1};
function wallDirection() {
  if (platforms.some(p => rectsOverlap({...player, x: player.x + 1}, p))) return 1;
  if (platforms.some(p => rectsOverlap({...player, x: player.x - 1}, p))) return -1;
  return 0;
}
function reset() {
  checkpoint.respawn(player);
  player.onGround = false; won = false;
  coyote = createCoyoteTimer(); jumpBuffer = createJumpBuffer(); jumpWasHeld = false;
  dash = createDashAbility(7, 0.14, 0.9); dashWasHeld = false;
  Object.assign(moving, {x: 20, y: 175, t: 0, dir: 1});
}
window.addEventListener("keydown", e => { if (e.key.toLowerCase() === "r") reset(); });
function update() {
  if (won) return;
  const controls = readControls(keys);
  const dt = 1 / 60;
  const previousBottom = player.y + player.height;
  const riding = player.onGround && Math.abs(previousBottom - moving.y) < 0.01 &&
    player.x + player.width > moving.x && player.x < moving.x + moving.width;
  const movement = updateMovingPlatform(moving, 20, 175, 120, 175, 60, dt);
  if (riding && !controls.down) player.x += movement.dx;
  const moveDir = Number(controls.right) - Number(controls.left);
  if (moveDir) player.facing = moveDir;
  // Legacy movement is measured in pixels per fixed frame, not pixels/second.
  updatePlatformerMoveX(player, moveDir, dt,
    {maxSpeed: player.speed, groundAccel: 240, airAccel: 240, friction: 240, airFriction: 240});
  coyote.update(player.onGround, dt);
  jumpBuffer.update(dt);
  if (controls.jump && !jumpWasHeld) jumpBuffer.press();
  if (!controls.jump && jumpWasHeld) applyVariableJumpCut(player, false, 0.5);
  jumpWasHeld = controls.jump;
  const climbDir = Number(controls.down) - Number(controls.up);
  const climbing = climbDir !== 0 && rectsOverlap(player, ladder);
  const wall = updateWallSlide(player, wallDirection(), 4.5);
  if (climbing) jumpBuffer.consume();
  else if (jumpBuffer.isActive() && (player.onGround || coyote.canJump() || wall.sliding)) {
    // These velocities are measured in pixels per fixed frame.
    if (wall.sliding && !player.onGround && !coyote.canJump()) wall.wallJump(5, JUMP_POWER);
    else { player.vy = -JUMP_POWER; player.onGround = false; }
    coyote.consume(); jumpBuffer.consume();
  }
  const dashHeld = !!(keys.x || keys.X);
  if (dashHeld && !dashWasHeld && !climbing) dash.trigger(player.facing, 0);
  dashWasHeld = dashHeld;
  const dashing = dash.update(player, dt);
  if (climbing && !dashing) {
    // Ladder snippet uses pixels per second, unlike the older velocity loop.
    updateLadderClimb(player, true, climbDir, 120, dt);
  } else if (!dashing) applyGravity(player);
  moveAndCollide(player, platforms);
  resolveOneWayPlatform(player, previousBottom, moving, controls.down);
  player.x = Math.max(0, Math.min(canvas.width - player.width, player.x));
  if (player.y > canvas.height) reset();
  if (rectsOverlap(player, goal)) won = true;
}
function draw() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  drawPlatforms(ctx, platforms);
  drawBox(ctx, ladder.x, ladder.y, ladder.width, ladder.height, "#9a7049");
  drawBox(ctx, moving.x, moving.y, moving.width, moving.height, "#38bdf8");
  drawBox(ctx, player.x, player.y, player.width, player.height, player.color);
  drawBox(ctx, goal.x, goal.y, goal.width, goal.height, "gold");
  if (won) { ctx.fillStyle = "white"; ctx.font = "28px sans-serif";
    ctx.fillText("You win! Press R to restart.", 160, 70); }
}
let last = null, accumulator = 0;
function frame(time) {
  if (last === null) last = time;
  accumulator += Math.min((time - last) / 1000, 0.1);
  last = time;
  while (accumulator >= 1 / 60) { update(); accumulator -= 1 / 60; }
  draw();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
'''


def build_platformer(path: Path = SOURCE) -> GeneratedProject:
    skills = load_reviewed(path)
    reviewed_2d = load_reviewed_2d()
    html = skills["create_webpage"]
    if html.count("</head>") != 1 or html.count("</body>") != 1:
        raise TextGameError("Unexpected HTML skeleton")
    html = html.replace("</head>", skills["link_css"] + "</head>")
    html = html.replace("</body>", '<p>Move: arrows or A/D. Jump: space, W, or up; release early for a shorter jump. Dash: X. Climb the ladder with up/down; down drops through the moving platform. Reach the gold flag. R restarts.</p>\n' + skills["add_canvas"] + skills["link_js"] + "</body>")
    js = "\n".join("// Skill: " + sid + "\n" + skills[sid] for sid in JS_PLAN) + "\n" + "\n".join("// Skill: " + sid + "\n" + code for sid, code in reviewed_2d.items()) + "\n" + _GLUE
    css = skills["css_reset"] + "\n" + skills["style_canvas"] + "\nbody { color: white; background: #222; font: 16px sans-serif; }\np { padding: 1rem; }\ncanvas { max-width: 100%; height: auto; }\n"
    return GeneratedProject(template_id="text_skills_platformer", files={"index.html": html, "style.css": css, "app.js": js},
                            languages={"index.html": "html", "style.css": "css", "app.js": "javascript"},
                            values={"source": "reviewed text skills", "skills": [
                                "create_webpage", "add_canvas", "link_js", "link_css",
                                "css_reset", "style_canvas", *JS_PLAN, *reviewed_2d]})
