/* The story's antagonist: one named object with health, an ability and a label.
 *
 * This is deliberately not enemy_patrol with a different colour.  A patrol is N
 * anonymous objects that exist to be avoided; a villain is a single character
 * the user named, which is why it carries its own kind ("robot"), its own
 * ability, and health that the player can actually remove.  Everything a user
 * says about "the villain" has to land somewhere, and this is that somewhere.
 *
 * The ability fires on a timer without the player acting -- that is what makes
 * it an ability rather than a parameter -- and each kind draws differently, so
 * "make it a robot instead of a dragon" changes the pixels, not just a string.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var KIND = __kind__;
  var ABILITY = __ability__;
  var HEALTH = __health__;
  var SPEED = __speed__;
  var COLOR = __color__;
  var W = __width__;
  var H = __height__;

  //: Seconds between ability uses.  Short enough that a 3-second test observes
  //: it, long enough that it reads as a *special* ability rather than a stream.
  var COOLDOWN = 0.7;

  var x = B.params.width - W - 60;
  var y = B.params.height / 2 - H / 2;

  var villain = B.add("villain", {
    role: "villain",
    kind: KIND,
    ability: ABILITY,
    x: x, y: y,
    w: W, h: H,
    vx: 0, vy: 0,
    health: HEALTH,
    maxHealth: HEALTH,
    color: COLOR,
    //: The verifier and the player both need a way to hit it.  Left false by
    //: default so simply walking into it is not the intended mechanic; the
    //: window opens when the ability has just fired and it is recharging.
    vulnerable: false,
    shotsFired: 0,
    nextShotAt: 0,
    label: KIND + " (the villain)"
  });

  //: Ability projectiles.  They are real objects so health_system can see them
  //: by role, exactly as it sees any other enemy.
  var shots = [];

  //: Never derived from a field the verifier restores.  ``shotsFired`` goes back
  //: to 0 when the harness rewinds the world, but the objects it already added
  //: stay in the scene -- so a namespace built from that counter collides on the
  //: next assertion and the whole system throws.  This only ever counts up.
  var seq = 0;

  function fire() {
    // Drop spent projectiles before deciding whether there is room.  Counting
    // the *array* rather than the live shots meant that after six firings the
    // villain went silent for the rest of the game -- a permanent stall that
    // only shows up on a long-running scene, which is why an assertion that
    // steps far enough to observe it exists.
    var live = [];
    for (var i = 0; i < shots.length; i += 1) {
      if (shots[i].alive) live.push(shots[i]);
    }
    shots = live;
    if (shots.length >= 6) return;
    seq += 1;
    var s = B.add("villain_shot_" + seq, {
      // Not "enemy": enemy_patrol owns that role and asserts every member stays
      // inside a lane it never gave these.  One owner per slot.
      role: "villain_shot",
      hostile: true,
      x: villain.x + villain.w / 2 - 4,
      y: villain.y + villain.h / 2 - 4,
      w: 8, h: 8,
      vx: 0, vy: 0,
      color: "#ff5d5d",
      fromAbility: ABILITY
    });
    //: Every kind aims differently, and the difference is visible in play.
    if (ABILITY === "shockwave") {
      s.w = 180; s.h = 10; s.x = villain.x - 70; s.vy = 0; s.vx = 0;
    } else if (ABILITY === "magnet") {
      s.w = 14; s.h = 14; s.vx = -SPEED * 2; s.vy = 0;
    } else if (ABILITY === "charge") {
      s.w = villain.w; s.h = villain.h; s.x = villain.x; s.y = villain.y;
      s.vx = -SPEED * 6; s.vy = 0;
    } else if (ABILITY === "spikes") {
      s.w = 12; s.h = 24; s.vx = -SPEED * 3; s.vy = 0;
    } else {                              // laser: a fast straight bolt
      s.w = 22; s.h = 5; s.vx = -260; s.vy = 0;
    }
    shots.push(s);
    villain.shotsFired += 1;
    villain.vulnerable = true;
  }

  function drawKind(ctx, v) {
    ctx.fillStyle = v.color;
    if (KIND === "dragon") {
      ctx.fillRect(v.x, v.y + v.h * 0.25, v.w, v.h * 0.6);
      ctx.beginPath();                     // a snout
      ctx.moveTo(v.x, v.y + v.h * 0.4);
      ctx.lineTo(v.x - v.w * 0.45, v.y + v.h * 0.55);
      ctx.lineTo(v.x, v.y + v.h * 0.7);
      ctx.fill();
    } else if (KIND === "ghost") {
      ctx.globalAlpha = 0.75;
      ctx.beginPath();
      ctx.arc(v.x + v.w / 2, v.y + v.h * 0.4, v.w / 2, Math.PI, 0);
      ctx.fill();
      ctx.fillRect(v.x, v.y + v.h * 0.4, v.w, v.h * 0.6);
      ctx.globalAlpha = 1;
    } else if (KIND === "slime" || KIND === "blob") {
      ctx.beginPath();
      ctx.ellipse(v.x + v.w / 2, v.y + v.h * 0.65, v.w / 2, v.h * 0.4,
                  0, 0, Math.PI * 2);
      ctx.fill();
    } else if (KIND === "robot" || KIND === "android") {
      ctx.fillRect(v.x, v.y, v.w, v.h);                 // body
      ctx.fillStyle = "#0b0f14";
      ctx.fillRect(v.x + v.w * 0.2, v.y + v.h * 0.2, v.w * 0.22, v.h * 0.18);
      ctx.fillRect(v.x + v.w * 0.58, v.y + v.h * 0.2, v.w * 0.22, v.h * 0.18);
      ctx.fillStyle = "#ff5d5d";                        // the eye light
      ctx.fillRect(v.x + v.w / 2 - 2, v.y - 6, 4, 6);
    } else {
      ctx.fillRect(v.x, v.y, v.w, v.h);
    }
  }

  B.system("villain", __order__, function (dt) {
    if (B.state.status !== "playing") return;
    var t = B.state.t;

    // A slow drift toward the player's side of the screen: the villain closes
    // in rather than patrolling a fixed lane, which is what makes it a threat.
    var p = B.get("player");
    if (p && SPEED > 0) {
      var dy = (p.y - villain.y);
      villain.vy = Math.abs(dy) > 4 ? (dy > 0 ? SPEED : -SPEED) : 0;
      var dx = (p.x - villain.x);
      villain.vx = Math.abs(dx) > 90 ? (dx > 0 ? SPEED * 0.6 : -SPEED * 0.6) : 0;
    }

    if (t >= villain.nextShotAt) {
      fire();
      villain.nextShotAt = t + COOLDOWN;
      //: Vulnerable while it is recharging, which is the window to attack.
      villain.vulnerable = true;
    } else if (t >= villain.nextShotAt - COOLDOWN * 0.45) {
      villain.vulnerable = false;
    }

    //: The player destroys it by touching it while it is vulnerable.  This is
    //: the villain's own rule; health_system does not know it exists.
    if (p && villain.vulnerable && p.x < villain.x + villain.w &&
        p.x + p.w > villain.x && p.y < villain.y + villain.h &&
        p.y + p.h > villain.y) {
      villain.health -= 1;
      villain.vulnerable = false;
      villain.nextShotAt = t + COOLDOWN;
      B.state.hud.villainHealth = villain.health;
      if (villain.health <= 0) {
        villain.alive = false;
        B.state.hud.villainDefeated = true;
        if (B.state.hud) B.state.hud.banner = "VILLAIN DEFEATED";
      }
    }
    B.state.hud.villainHealth = villain.health;

    // The ability hurts the player on contact.  This skill owns it: health_system
    // damages against role "enemy", and giving the shots that role to borrow its
    // damage would have made them part of another skill's contract.
    if (p && typeof B.hurt === "function") {
      for (var i = 0; i < shots.length; i += 1) {
        var s = shots[i];
        if (!s.alive) continue;
        if (p.x < s.x + s.w && p.x + p.w > s.x &&
            p.y < s.y + s.h && p.y + p.h > s.y) {
          B.hurt(p, 1);
          s.alive = false;
          break;
        }
      }
    }
  }, function (ctx) {
    if (villain.alive) drawKind(ctx, villain);
    for (var i = 0; i < shots.length; i += 1) {
      var s = shots[i];
      if (!s.alive) continue;
      ctx.fillStyle = s.color;
      ctx.fillRect(s.x, s.y, s.w, s.h);
    }
  });

  //: Only culls.  Movement belongs to simple_movement, which integrates every
  //: object with a velocity -- two integrators is how an object moves twice as
  //: fast, and that is exactly what happened before this system existed.
  B.system("villain_shots", __order__ + 1, function () {
    for (var i = 0; i < shots.length; i += 1) {
      var s = shots[i];
      if (!s.alive) continue;
      if (s.x < -80 || s.x > B.params.width + 80) s.alive = false;
    }
  });

  B.villain = villain;
}(typeof window !== "undefined" ? window : this));
