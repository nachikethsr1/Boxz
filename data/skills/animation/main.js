/* Small tween/juice helpers other skills can call: bob, pulse, fade.
 *
 * Provides generic functions rather than owning any object, so it can be added
 * to an existing game without conflicting with whatever already draws.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var ENABLED = __enabled__;
  var AMPLITUDE = __bob_amplitude__;

  function bob(obj, t) {
    if (!ENABLED || !obj) return 0;
    return Math.sin((t || B.state.t) * 4) * AMPLITUDE;
  }

  function pulse(everyMs) {
    if (!ENABLED) return 1;
    return 0.85 + 0.15 * Math.sin(B.state.t * (60000 / (everyMs || 600)));
  }

  B.anim = { bob: bob, pulse: pulse, enabled: ENABLED };

  B.system("animation", 5, function () {}, function (ctx) {
    if (!ENABLED) return;
    var g = B.get("goal");
    if (g && g.alive) {
      var y = g.y + bob(g);
      ctx.fillStyle = g.color;
      ctx.fillRect(g.x, y, g.w, g.h);
    }
  });
}(typeof window !== "undefined" ? window : this));
