/* Quests: ordered objectives the player walks into, in order.
 *
 * A quest is the difference between "collect three coins" and "there is
 * something to do here".  The user asked for quests, so the thing built has to
 * contain objectives with an order and an end -- not a counter that happens to
 * increment.
 *
 * Only the current quest is reachable.  That is the mechanic: walking onto a
 * later marker does nothing, which is what "ordered" means in play and what the
 * assertion checks.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var COUNT = __count__;
  var RADIUS = __radius__;
  var COLOR = __color__;

  var W = B.params.width;
  var H = B.params.height;

  //: A deliberate, readable route rather than random points: a player standing
  //: on the last one should have had to cross the others.
  var PLACES = [
    { x: W * 0.18, y: H * 0.22, name: "find the old map" },
    { x: W * 0.50, y: H * 0.78, name: "cross the bridge" },
    { x: W * 0.82, y: H * 0.24, name: "reach the villain" },
    { x: W * 0.30, y: H * 0.60, name: "open the gate" },
    { x: W * 0.68, y: H * 0.44, name: "ring the bell" },
    { x: W * 0.86, y: H * 0.74, name: "escape" }
  ];

  var quests = [];
  for (var i = 0; i < COUNT; i += 1) {
    var place = PLACES[i % PLACES.length];
    var q = B.add("quest_" + (i + 1), {
      role: "quest",
      index: i,
      x: place.x - RADIUS / 2,
      y: place.y - RADIUS / 2,
      w: RADIUS, h: RADIUS,
      vx: 0, vy: 0,
      color: COLOR,
      name: place.name,
      done: false
    });
    quests.push(q);
  }

  var current = 0;
  B.state.hud.questsDone = 0;
  B.state.hud.questTotal = COUNT;
  B.state.hud.quest = quests.length ? quests[0].name : "";

  B.system("quest", __order__, function () {
    if (B.state.status !== "playing") return;
    var p = B.get("player");
    if (!p || current >= quests.length) return;
    var q = quests[current];
    if (!q.alive) return;
    if (p.x < q.x + q.w && p.x + p.w > q.x &&
        p.y < q.y + q.h && p.y + p.h > q.y) {
      q.done = true;
      q.alive = false;
      current += 1;
      B.state.hud.questsDone = current;
      B.state.hud.quest = current < quests.length ? quests[current].name : "";
      if (current >= quests.length) {
        B.state.hud.banner = "ALL QUESTS DONE";
        B.end("won");
      }
    }
  }, function (ctx) {
    for (var i = 0; i < quests.length; i += 1) {
      var q = quests[i];
      if (!q.alive) continue;
      //: Only the current one is drawn bright; the rest are dim, so the order
      //: is visible without reading the HUD.
      ctx.globalAlpha = (i === current) ? 1 : 0.28;
      ctx.fillStyle = q.color;
      ctx.beginPath();
      ctx.arc(q.x + q.w / 2, q.y + q.h / 2, q.w / 2, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1;
    }
  });

  B.quests = quests;
}(typeof window !== "undefined" ? window : this));
