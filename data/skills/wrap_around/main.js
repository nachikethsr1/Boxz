/* Edge wrapping: leaving one side of the world enters the other.
 *
 * A separate skill because it is a real, testable choice a user asks for
 * explicitly ("a snake game that wraps around"), and because it must reach
 * every moving object, not just the player.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var P = B.params;
  var MARGIN = __margin__;
  var MODE = __mode__;

  function wrapAxis(pos, size, limit) {
    if (pos + size < -MARGIN) return limit + MARGIN;
    if (pos > limit + MARGIN) return -size - MARGIN;
    return pos;
  }

  B.system("wrap_around", __order__, function (dt) {
    if (B.state.status !== "playing") return;
    var objs = B.all();
    for (var i = 0; i < objs.length; i += 1) {
      var o = objs[i];
      if (!o || o.alive === false) continue;
      if (o.role !== "player" && o.role !== "enemy") continue;
      if (MODE === "x" || MODE === "both") o.x = wrapAxis(o.x, o.w, P.width);
      if (MODE === "both") o.y = wrapAxis(o.y, o.h, P.height);
    }
  }, null, true);

  //: exposed so a test can prove the wrap happened without simulating a screen
  B.wrapped = function (o) {
    return o.x >= 0 && o.x + o.w <= P.width;
  };
}(typeof window !== "undefined" ? window : this));
