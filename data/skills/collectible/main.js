/* Coins or pickups that disappear when touched and raise a score.
 *
 * Score lives in BOXZ.state.hud so the HUD skill can display it and the
 * evaluator can assert on it without either skill importing the other.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var COUNT = __count__;
  var VALUE = __value__;
  var COLOR = __color__;
  var SIZE = __size__;

  var items = [];
  var p = B.get("player");
  if (p && p.health === undefined) { p.health = 3; p.maxHealth = 3; }

  // spread them along the level, above the floor
  for (var i = 0; i < COUNT; i += 1) {
    var x = 120 + i * Math.floor((B.params.width - 240) / Math.max(1, COUNT));
    var y = B.params.height - 140 - (i % 3) * 45;
    items.push(B.add("coin_" + (i + 1), {
      role: "collectible",
      x: x, y: y, w: SIZE, h: SIZE,
      value: VALUE, color: COLOR, label: "coin"
    }));
  }

  B.state.hud.score = B.state.hud.score || 0;
  B.state.hud.collected = 0;

  function overlaps(a, b) {
    return a.x < b.x + b.w && a.x + a.w > b.x &&
           a.y < b.y + b.h && a.y + a.h > b.y;
  }

  B.system("collectible", __order__, function (dt) {
    var q = B.get("player");
    if (!q || B.state.status !== "playing") return;
    for (var i = 0; i < items.length; i += 1) {
      var c = items[i];
      if (!c.alive) continue;
      if (overlaps(q, c)) {
        c.alive = false;
        B.state.hud.score += c.value;
        B.state.hud.collected += 1;
        break;          // one pickup per frame, so score is never a surprise
      }
    }
  }, function (ctx) {
    for (var i = 0; i < items.length; i += 1) {
      var c = items[i];
      if (!c.alive) continue;
      ctx.fillStyle = c.color;
      ctx.beginPath();
      ctx.arc(c.x + c.w / 2, c.y + c.h / 2, c.w / 2, 0, Math.PI * 2);
      ctx.fill();
    }
  });

  B.collectibles = items;
}(typeof window !== "undefined" ? window : this));
