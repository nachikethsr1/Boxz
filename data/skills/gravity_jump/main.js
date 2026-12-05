/* Gravity, jumping and mid-air control for one physics-enabled object.
 *
 * The three live together because they share one integrator: gravity without
 * landing lets the object sink, and jumping without re-arming never works
 * twice.  Landing geometry is NOT here -- platform_collide owns it, and the
 * composer orders physics before collision resolution.
 *
 * Integration is semi-implicit Euler at the runtime's fixed timestep.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var G = __gravity__;
  var POWER = __jump_power__;
  var MAX_FALL = __max_fall__;
  var MODE = __keys__;

  var KEYS = MODE === "up" ? ["ArrowUp"]
           : MODE === "space_or_up" ? [" ", "ArrowUp"]
           : [" "];

  B.system("gravity_jump", __order__, function (dt) {
    var p = B.get("player");
    if (!p || !p.alive) return;

    // jump only from the ground, and only on a fresh press
    if (p.onGround && B.pressed.apply(null, KEYS)) {
      p.vy = -POWER;
      p.onGround = false;
    }

    // Real units: g in px/s^2, velocities in px/s.  The previous
    // "per-60Hz-tick" convention made gravity 60x too weak (36 px/s^2), which
    // looked like a physics bug rather than a units bug.
    // Velocity only.  Position is integrated by simple_movement, exactly once,
    // for every object -- integrating here as well moved the player twice as
    // fast as the declared gravity implied.
    //
    // Resting contact: collision runs *after* this skill, so a grounded object
    // would otherwise accumulate one frame of gravity, be pushed back out,
    // and then read as airborne again on the next frame -- a permanent
    // 1-pixel jitter and onGround flickering.  A grounded object that is not
    // jumping keeps zero vertical velocity.
    if (p.onGround && p.vy >= 0) {
      p.vy = 0;
    } else {
      p.vy += G * dt;
      if (p.vy > MAX_FALL) p.vy = MAX_FALL;
    }
  }, function (ctx) {
    var p = B.get("player");
    if (!p || !p.alive) return;
    ctx.fillStyle = p.color;
    ctx.fillRect(p.x, p.y, p.w, p.h);
  });
}(typeof window !== "undefined" ? window : this));
