/* Solid platforms and landing/blocking resolution.
 *
 * Creates the floor and any declared platforms, then resolves the player
 * against them after gravity has moved it.  Resolution is axis-separated and
 * uses the direction of travel, which avoids the classic bug where a player
 * walking into a wall is teleported on top of it.
 *
 * The floor always exists, so a project using this skill can never fall
 * forever; a fall out of the world costs a life instead of vanishing.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var P = B.params;
  var GROUND_H = __ground_height__;
  var SPEC = __platforms__;
  var COLOR = __color__;

  var solids = [];

  function rect(x, y, w, h) {
    solids.push({ x: x, y: y, w: w, h: h });
  }

  rect(0, P.height - GROUND_H, P.width, GROUND_H);

  var spec = [];
  try { spec = JSON.parse(SPEC); } catch (e) { spec = []; }
  for (var i = 0; i < spec.length; i += 1) {
    var f = spec[i];
    rect(f[0], f[1], f[2], 12);
  }

  // Overlap is tested with a small upward slop and *no* vertical shrink:
  // a body resting exactly on a surface must still count as touching it.
  // Shrinking both edges made a landed player read as airborne on the very
  // next frame, which produced a permanent 1px jitter and a flickering
  // onGround flag.
  var SLOP = 1.5;

  function overlaps(a, b) {
    return a.x < b.x + b.w && a.x + a.w > b.x &&
           a.y < b.y + b.h && a.y + a.h + SLOP > b.y;
  }

  B.system("platform_collide", __order__, function (dt) {
    var p = B.get("player");
    if (!p || !p.alive) return;

    // Velocity integration belongs to keyboard_controls/simple_movement; this
    // skill only resolves penetration.  Splitting them wrongly made
    // "a blue box that moves" fail, because it has no platforms at all.
    for (var i = 0; i < solids.length; i += 1) {
      var s = solids[i];
      if (!overlaps(p, s)) continue;
      if (p.vx > 0) { p.x = s.x - p.w; }
      else if (p.vx < 0) { p.x = s.x + s.w; }
      p.vx = 0;
    }

    // ---- vertical: landing and head bumps ------------------------
    p.onGround = false;
    for (var j = 0; j < solids.length; j += 1) {
      var t = solids[j];
      if (!overlaps(p, t)) continue;
      if (p.vy >= 0) {
        p.y = t.y - p.h;
        p.vy = 0;
        p.onGround = true;
      } else {
        p.y = t.y + t.h;
        p.vy = 0;
      }
    }

    // ---- world bounds --------------------------------------------
    if (p.x < 0) p.x = 0;
    if (p.x + p.w > P.width) p.x = P.width - p.w;

    if (p.y > P.height + 200) {
      if (p.respawn) p.respawn();
      if (B.loseLife) B.loseLife();
    }
  }, function (ctx) {
    ctx.fillStyle = COLOR;
    for (var i = 0; i < solids.length; i += 1) {
      ctx.fillRect(solids[i].x, solids[i].y, solids[i].w, solids[i].h);
    }
  });

  B.solids = solids;
}(typeof window !== "undefined" ? window : this));
