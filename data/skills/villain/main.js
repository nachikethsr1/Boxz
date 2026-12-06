/* The story's antagonists: one named object per entry in the cast.
 *
 * This was one villain with scalar parameters.  That was enough until a
 * conversation contained two: a single skill configured twice would have been
 * two objects with one shared configuration, and two villains that share an
 * ability are not two villains.  The cast is a list, each entry carrying its
 * own identity, kind, ability, health and starting place.
 *
 * Identity is separate from kind on purpose.  "villain_dragon" can become a
 * ghost without becoming "villain_ghost", so a later "the dragon" still refers
 * to the antagonist the user has been talking about, and a later "the ghost"
 * cannot collide with it.
 *
 * A scalar configuration is still accepted, because a single-villain project
 * (every project Patch 1 could produce) passes one.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;

  //: The cast, or a one-entry cast built from the scalar parameters.  Reading
  //: both here means the planner does not have to decide which shape to send.
  var CAST = __villains__;
  if (!CAST || !CAST.length) {
    CAST = [{
      identity: "villain_" + __kind__,
      kind: __kind__,
      ability: __ability__,
      health: __health__,
      speed: __speed__,
      color: __color__,
      width: __width__,
      height: __height__,
      label: __label__
    }];
  }

  //: Seconds between ability uses.  Short enough that a 3-second test observes
  //: it, long enough that it reads as a *special* ability rather than a stream.
  var COOLDOWN = 0.7;

  var villains = [];
  var shots = [];
  var systemsAdded = false;
  //: Never derived from a field the verifier restores.  Only ever counts up.
  var seq = 0;

  for (var i = 0; i < CAST.length; i += 1) {
    var spec = CAST[i] || {};
    var kind = spec.kind || spec.identity || "villain";
    var w = spec.width || 34;
    var h = spec.height || 40;
    var sx = (spec.start_x !== undefined ? spec.start_x : 0.72 - 0.18 * i);
    var sy = (spec.start_y !== undefined ? spec.start_y : 0.30 + 0.22 * i);
    villains.push(B.add("villain_" + i, {
      role: "villain",
      identity: spec.identity || ("villain_" + kind),
      kind: kind,
      ability: spec.ability || "laser",
      finalBoss: !!spec.final_boss,
      x: B.params.width * sx,
      y: B.params.height * sy,
      w: w, h: h,
      vx: 0, vy: 0,
      speed: (spec.speed === undefined ? 55 : spec.speed),
      health: (spec.health === undefined ? 3 : spec.health),
      maxHealth: (spec.health === undefined ? 3 : spec.health),
      color: spec.color || "#b06cff",
      //: The verifier and the player both need a way to hit it.  The window
      //: opens when the ability has just fired and it is recharging.
      vulnerable: false,
      shotsFired: 0,
      nextShotAt: 0,
      label: spec.label || (kind + " (the villain)")
    }));
  }

  function projectileFor(villain) {
    //: Every kind aims differently, and the difference is visible in play.  An
    //: ability the user named outside this table still fires -- it gets the
    //: bolt shape -- because refusing to fire would be a silent downgrade.
    var ability = villain.ability;
    var s = {
      role: "villain_shot",
      hostile: true,
      x: villain.x + villain.w / 2 - 4,
      y: villain.y + villain.h / 2 - 4,
      w: 8, h: 8, vx: 0, vy: 0,
      color: "#ff5d5d",
      fromAbility: ability,
      owner: villain.identity
    };
    if (ability === "shockwave") {
      s.w = 180; s.h = 10; s.x = villain.x - 70;
    } else if (ability === "magnet") {
      s.w = 14; s.h = 14; s.vx = -villain.speed * 2;
    } else if (ability === "charge") {
      s.w = villain.w; s.h = villain.h;
      s.x = villain.x; s.y = villain.y;
      s.vx = -villain.speed * 6;
    } else if (ability === "spikes") {
      s.w = 12; s.h = 24; s.vx = -villain.speed * 3;
    } else if (ability === "fire_breath") {
      s.w = 16; s.h = 16; s.vx = -200; s.color = "#ff8c2b";
    } else if (ability === "ice") {
      s.w = 12; s.h = 12; s.vx = -230; s.color = "#8fe3ff";
    } else if (ability === "summon") {
      s.w = 14; s.h = 14; s.vx = -140; s.color = "#b06cff";
    } else if (ability === "shield") {
      //: A shield is a defence, not a projectile: it raises the villain's own
      //: damage resistance for a moment instead of firing at the player.
      villain.shielding = true;
      return null;
    } else {
      s.w = 22; s.h = 5; s.vx = -260;
    }
    return s;
  }

  function fire(villain) {
    // Drop spent projectiles before deciding whether there is room.  Counting
    // the array meant that after six firings a villain went silent for good --
    // a permanent stall that only a long-running scene reveals.
    var live = [];
    for (var i = 0; i < shots.length; i += 1) {
      if (shots[i].alive) live.push(shots[i]);
    }
    shots = live;
    if (shots.length >= 12) return;
    seq += 1;
    var s = B.add("villain_shot_" + seq, projectileFor(villain) || {});
    if (!s || !s.ns) return;
    shots.push(s);
    villain.shotsFired += 1;
    villain.vulnerable = true;
  }

  function drawKind(ctx, v) {
    ctx.fillStyle = v.color;
    if (v.kind === "dragon") {
      ctx.fillRect(v.x, v.y + v.h * 0.25, v.w, v.h * 0.6);
      ctx.beginPath();
      ctx.moveTo(v.x, v.y + v.h * 0.4);
      ctx.lineTo(v.x - v.w * 0.45, v.y + v.h * 0.55);
      ctx.lineTo(v.x, v.y + v.h * 0.7);
      ctx.fill();
    } else if (v.kind === "ghost" || v.kind === "spirit") {
      ctx.globalAlpha = 0.75;
      ctx.beginPath();
      ctx.arc(v.x + v.w / 2, v.y + v.h * 0.4, v.w / 2, Math.PI, 0);
      ctx.fill();
      ctx.fillRect(v.x, v.y + v.h * 0.4, v.w, v.h * 0.6);
      ctx.globalAlpha = 1;
    } else if (v.kind === "slime" || v.kind === "blob") {
      ctx.beginPath();
      ctx.ellipse(v.x + v.w / 2, v.y + v.h * 0.65, v.w / 2, v.h * 0.4,
                  0, 0, Math.PI * 2);
      ctx.fill();
    } else if (v.kind === "robot" || v.kind === "android" || v.kind === "droid") {
      ctx.fillRect(v.x, v.y, v.w, v.h);
      ctx.fillStyle = "#0b0f14";
      ctx.fillRect(v.x + v.w * 0.2, v.y + v.h * 0.2, v.w * 0.22, v.h * 0.18);
      ctx.fillRect(v.x + v.w * 0.58, v.y + v.h * 0.2, v.w * 0.22, v.h * 0.18);
      ctx.fillStyle = "#ff5d5d";
      ctx.fillRect(v.x + v.w / 2 - 2, v.y - 6, 4, 6);
    } else {
      ctx.fillRect(v.x, v.y, v.w, v.h);
    }
    //: A final boss is visibly marked, so "make the dragon the final boss" is
    //: something a player can see rather than a flag in a manifest.
    if (v.finalBoss) {
      ctx.strokeStyle = "#ffd75e";
      ctx.lineWidth = 3;
      ctx.strokeRect(v.x - 3, v.y - 3, v.w + 6, v.h + 6);
    }
  }

  function overlaps(a, b) {
    return a.x < b.x + b.w && a.x + a.w > b.x &&
           a.y < b.y + b.h && a.y + a.h > b.y;
  }

  B.system("villain", __order__, function () {
    if (B.state.status !== "playing") return;
    var t = B.state.t;
    var p = B.get("player");

    for (var i = 0; i < villains.length; i += 1) {
      var v = villains[i];
      if (!v.alive) continue;

      // A slow drift toward the player's side: the villain closes in rather
      // than patrolling a fixed lane, which is what makes it a threat.
      if (p && v.speed > 0) {
        var dy = p.y - v.y;
        v.vy = Math.abs(dy) > 4 ? (dy > 0 ? v.speed : -v.speed) : 0;
        var dx = p.x - v.x;
        v.vx = Math.abs(dx) > 90 ? (dx > 0 ? v.speed * 0.6 : -v.speed * 0.6) : 0;
      }

      if (t >= v.nextShotAt) {
        fire(v);
        v.nextShotAt = t + COOLDOWN;
        v.vulnerable = true;
      } else {
        v.shielding = false;
        if (t >= v.nextShotAt - COOLDOWN * 0.45) v.vulnerable = false;
      }

      // The player destroys it by touching it while it is vulnerable.  A
      // shielded villain resists: that is what the shield ability *does*.
      if (p && v.vulnerable && !v.shielding && overlaps(p, v)) {
        v.health -= 1;
        v.vulnerable = false;
        v.nextShotAt = t + COOLDOWN;
        B.state.hud.villainHealth = v.health;
        if (v.health <= 0) {
          v.alive = false;
          B.state.hud.villainDefeated = true;
          B.state.hud.banner = "VILLAIN DEFEATED";
        }
      }
      if (i === 0) B.state.hud.villainHealth = v.health;
    }

    // The ability hurts the player on contact.  This skill owns it: health_system
    // damages against role "enemy", and giving the shots that role to borrow its
    // damage would have made them part of another skill's contract.
    if (p && typeof B.hurt === "function") {
      for (var j = 0; j < shots.length; j += 1) {
        var s = shots[j];
        if (!s.alive) continue;
        if (overlaps(p, s)) {
          B.hurt(p, 1);
          s.alive = false;
          break;
        }
      }
    }
  }, function (ctx) {
    for (var i = 0; i < villains.length; i += 1) {
      if (villains[i].alive) drawKind(ctx, villains[i]);
    }
    for (var j = 0; j < shots.length; j += 1) {
      var s = shots[j];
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

  //: The cast, exposed so a test can ask which villains exist without parsing
  //: the source.  ``villain`` keeps the Patch 1 single-villain name working.
  B.villains = villains;
  B.villain = villains[0] || null;
}(typeof window !== "undefined" ? window : this));
