/* A goal object, and the rule that reaching it wins.
 *
 * The goal is a normal scene object with role "goal", so collectible and
 * health logic treat it consistently.  "Reaching" is an overlap test with an
 * optional key gate, which covers both "touch the flag" and "have every coin,
 * then touch the door".
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var LABEL = __label__;
  var REQUIRE_ALL = __require_collectibles__;
  var COLOR = __color__;
  var W = __width__;
  var H = __height__;

  // Give the renderer a colour even if it runs before this skill's draw order.
  var goal = B.add("goal", {
    role: "goal",
    color: COLOR,
    x: B.params.width - W - 30,
    y: B.params.height - 40 - H,
    w: W, h: H,
    color: COLOR,
    label: LABEL
  });

  function overlaps(a, b) {
    return a.x < b.x + b.w && a.x + a.w > b.x &&
           a.y < b.y + b.h && a.y + a.h > b.y;
  }

  B.system("win_condition", __order__, function (dt) {
    if (B.state.status !== "playing") return;
    var p = B.get("player");
    if (!p) return;
    if (!overlaps(p, goal)) return;
    if (REQUIRE_ALL) {
      var left = B.withRole("collectible").filter(function (c) { return c.alive; });
      if (left.length > 0) {
        B.state.hud.hint = left.length + " left";
        return;
      }
    }
    B.state.hud.hint = "";
    B.end("won");
  }, function (ctx) {
    ctx.fillStyle = goal.color;
    ctx.fillRect(goal.x, goal.y, goal.w, goal.h);
  });

  B.goal = goal;
}(typeof window !== "undefined" ? window : this));
