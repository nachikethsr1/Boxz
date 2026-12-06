/* A player entity: a box with position, velocity, facing and health fields.
 *
 * Deliberately dumb: it has no physics and no controls.  Those are separate
 * skills that attach to the object this one creates.  That split is what lets
 * "same player, now with gravity" be a re-composition rather than a rewrite.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;

  B.add("player", {
    role: "player",
    x: __start_x__, y: __start_y__,
    w: __width__, h: __height__,
    vx: 0, vy: 0,
    onGround: false,
    facing: 1,
    color: __color__,
    label: "player",
    health: 3,
    maxHealth: 3,
    spawnX: __start_x__,
    spawnY: __start_y__,
    respawn: function () {
      this.x = this.spawnX;
      this.y = this.spawnY;
      this.vx = 0;
      this.vy = 0;
      this.onGround = false;
    }
  });
}(typeof window !== "undefined" ? window : this));
