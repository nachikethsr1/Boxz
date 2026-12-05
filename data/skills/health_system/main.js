/* Lives, damage, invulnerability frames, and the loss condition.
 *
 * Contact damage is computed generically: any object with role "enemy" that
 * overlaps the player hurts it.  No skill names another skill; they agree on
 * roles and slots instead.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var MAX = __max_health__;
  var IFRAMES = __invulnerable_ms__;
  var ON_DAMAGE = __on_damage__;

  function hurt(obj, amount) {
    if (!obj) return false;
    if (obj.invulnUntil !== undefined && B.state.t < obj.invulnUntil) return false;
    var cur = obj.health === undefined ? MAX : obj.health;
    obj.health = Math.max(0, cur - (amount || 1));
    obj.invulnUntil = B.state.t + IFRAMES / 1000;
    B.state.hud.health = obj.health;
    if (obj.health <= 0) {
      if (ON_DAMAGE === "respawn" && obj.respawn) obj.respawn();
      B.end("lost");
    }
    return true;
  }

  B.hurt = hurt;
  B.loseLife = function () {
    var p = B.get("player");
    if (p) hurt(p, 1);
  };
  B.health = function () {
    var q = B.get("player");
    return q ? q.health : 0;
  };

  // Full health is applied at load, before any system runs, so that a skill
  // ordered earlier cannot be the thing that decides the starting health.
  var p0 = B.get("player");
  if (p0) {
    p0.health = MAX;
    p0.maxHealth = MAX;
    p0.invulnUntil = 0;
  }

  function overlaps(a, b) {
    return a.x < b.x + b.w && a.x + a.w > b.x &&
           a.y < b.y + b.h && a.y + a.h > b.y;
  }

  B.state.hud.health = MAX;

  B.system("health_system", __order__, function (dt) {
    var player = B.get("player");
    if (!player || B.state.status !== "playing") return;
    var enemies = B.withRole("enemy");
    for (var i = 0; i < enemies.length; i += 1) {
      if (overlaps(player, enemies[i])) { hurt(player, 1); break; }
    }
  });
}(typeof window !== "undefined" ? window : this));
