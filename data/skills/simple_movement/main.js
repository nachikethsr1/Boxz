/* Integrates an object's velocity into its position, and clamps it to the world.
 *
 * Small on purpose.  platform_collide resolves penetration against solid
 * geometry, and needs geometry to exist.  A game with no platforms at all still
 * has to move, so the integration lives here and any project that has moving
 * objects can use it.
 *
 * Ordered late so it runs after every behaviour has set vx/vy.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var P = B.params;
  var WRAP = __wrap_edges__;

  B.system("simple_movement", __order__, function (dt) {
    var objs = B.all();
    for (var i = 0; i < objs.length; i += 1) {
      var o = objs[i];
      if (!o || o.alive === false) continue;
      if (o.vx) o.x += o.vx * dt;
      if (o.vy) o.y += o.vy * dt;
      if (WRAP) continue;                      // wrap_around owns the edges
      if (o.role !== "player") continue;
      if (o.x < 0) { o.x = 0; if (o.vx < 0) o.vx = 0; }
      if (o.x + o.w > P.width) { o.x = P.width - o.w; if (o.vx > 0) o.vx = 0; }
    }
  }, null, true);
}(typeof window !== "undefined" ? window : this));
