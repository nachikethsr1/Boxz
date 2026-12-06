/* Enemies that patrol between fixed bounds.
 *
 * Each enemy owns a lane and reverses at its ends.  Simple on purpose: what
 * happens on contact belongs to health_system, so an enemy can exist in a game
 * that has no damage at all.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var SPEED = __speed__;
  var COUNT = __count__;
  var COLOR = __color__;
  var W = __width__;
  var H = __height__;
  var Y = __y__;

  var enemies = [];
  var SPAN = B.params.width - 80;
  var seg = Math.floor(SPAN / COUNT);

  for (var i = 0; i < COUNT; i += 1) {
    var left = 40 + i * seg;
    enemies.push(B.add("enemy_" + (i + 1), {
      role: "enemy",
      x: left + seg / 2,
      y: Y,
      w: W, h: H,
      vx: SPEED,
      minX: left,
      maxX: left + seg - W,
      color: COLOR,
      label: "enemy"
    }));
  }

  B.system("enemy_patrol", __order__, function (dt) {
    for (var i = 0; i < enemies.length; i += 1) {
      var e = enemies[i];
      if (!e.alive) continue;
      // Integration is simple_movement's job; this only decides direction.
      if (e.x <= e.minX) { e.x = e.minX; e.vx = Math.abs(e.vx); }
      if (e.x >= e.maxX) { e.x = e.maxX; e.vx = -Math.abs(e.vx); }
      // Keep the object inside the lane it owns, whatever moved it.  Contact
      // damage from another skill can end the run mid-step, and this system
      // does not run once the game is over -- but simple_movement does.  A
      // lane is this skill's contract, so it is enforced here too rather than
      // assumed to be the integrator's business.
      if (e.x < e.minX) { e.x = e.minX; e.vx = Math.abs(e.vx); }
      if (e.x > e.maxX) { e.x = e.maxX; e.vx = -Math.abs(e.vx); }
    }
  }, function (ctx) {
    for (var i = 0; i < enemies.length; i += 1) {
      var e = enemies[i];
      if (!e.alive) continue;
      ctx.fillStyle = e.color;
      ctx.fillRect(e.x, e.y, e.w, e.h);
    }
  }, true);

  B.enemies = enemies;
}(typeof window !== "undefined" ? window : this));
