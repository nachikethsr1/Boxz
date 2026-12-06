/* The default renderer: draws every scene object as a rounded box.
 *
 * Without this, a project that has entities but no physics skill draws
 * nothing at all -- the player exists in the scene and is invisible.  Every
 * gameplay skill can then drop its own draw call, because this one covers the
 * scene generically.
 *
 * Uses role-based shapes rather than special-casing object names: a player is a
 * square, an enemy is a triangle-topped box, a collectible is a circle, a goal
 * is a tall bar.  Add a role and it renders; no skill registry change needed.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var OUTLINE = __outline__;
  var ROUND = __rounded__;

  function box(ctx, o, fill) {
    ctx.fillStyle = fill || o.color || "#cccccc";
    ctx.fillRect(o.x, o.y, o.w, o.h);
    if (OUTLINE) {
      ctx.strokeStyle = OUTLINE;
      ctx.lineWidth = 2;
      ctx.strokeRect(o.x, o.y, o.w, o.h);
    }
  }

  B.system("sprite_render", __order__, function () {}, function (ctx) {
    var objs = B.all();
    for (var i = 0; i < objs.length; i += 1) {
      var o = objs[i];
      if (!o || o.alive === false) continue;
      if (o.role === "collectible") {
        ctx.fillStyle = o.color || "#ffcf5c";
        ctx.beginPath();
        ctx.arc(o.x + o.w / 2, o.y + o.h / 2, o.w / 2, 0, Math.PI * 2);
        ctx.fill();
      } else if (o.role === "enemy") {
        box(ctx, o, "#e05252");
        ctx.fillStyle = "#1a1005";
        ctx.fillRect(o.x + 5, o.y + 7, 4, 4);
        ctx.fillRect(o.x + o.w - 9, o.y + 7, 4, 4);
      } else if (o.role === "goal") {
        box(ctx, o);
      } else {
        box(ctx, o);
      }
    }
  }, true);
}(typeof window !== "undefined" ? window : this));
