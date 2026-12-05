/* Boxz project runtime.
 *
 * Exactly one of these exists per project.  It owns the things that must not
 * be duplicated:
 *
 *   - the single requestAnimationFrame loop
 *   - the scene (every object, by namespace)
 *   - the input map (keys and pointer)
 *   - the fixed-timestep accumulator and the global time scale
 *
 * Skills never start a loop.  They register an `update(dt)` and the runtime
 * calls all of them in `order` sequence, once per frame.  Two skills that each
 * wanted "their own loop" therefore still produce one loop -- the conflict is
 * structurally impossible rather than patched per skill.
 *
 * Skills also never touch the canvas directly: `draw()` is called with the
 * context and the shared palette, so a styling skill can change the look of
 * everything at once.
 *
 * Exposed as `window.BOXZ` so the test harness (jsdom) can read state after
 * dispatching keys.  That is the only contract the verifier relies on.
 */
(function (global) {
  "use strict";

  var state = {
    t: 0,          // seconds of simulated time
    frame: 0,
    objects: {},   // namespace -> object
    systems: [],   // {id, order, update, draw}
    input: {
      keys: {},            // physical key names held down
      pressed: {},         // keys pressed since the last consume()
      pointer: null        // {x, y} in canvas pixels, or null
    },
    status: "playing",     // playing | won | lost | paused
    hud: {},               // label -> value, for the DOM overlay
    log: []
  };

  var params = { speed_scale: 1.0, gravity: 0.6, width: 640, height: 360 };

  function configure(p) {
    if (!p) return;
    Object.keys(p).forEach(function (k) { params[k] = p[k]; });
  }

  // -- input -------------------------------------------------------------
  function bind(target) {
    target = target || global;
    target.addEventListener("keydown", function (e) {
      if (!state.input.keys[e.key]) state.input.pressed[e.key] = true;
      state.input.keys[e.key] = true;
      // Arrow keys and space scroll the page; a game must claim them.
      if ([" ", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].indexOf(e.key) >= 0) {
        if (e.preventDefault) e.preventDefault();
      }
    });
    target.addEventListener("keyup", function (e) {
      state.input.keys[e.key] = false;
    });
  }

  function down() {
    for (var i = 0; i < arguments.length; i += 1) {
      if (state.input.keys[arguments[i]]) return true;
    }
    return false;
  }

  //: "was pressed this frame", edge-triggered, consumed once.
  function pressed() {
    for (var i = 0; i < arguments.length; i += 1) {
      if (state.input.pressed[arguments[i]]) return true;
    }
    return false;
  }

  function endFrame() {
    state.input.pressed = {};
  }

  // -- scene -------------------------------------------------------------
  function add(ns, obj) {
    if (state.objects[ns]) {
      throw new Error("runtime: object namespace " + ns + " already exists");
    }
    obj.ns = ns;
    obj.alive = true;
    state.objects[ns] = obj;
    return obj;
  }

  function get(ns) { return state.objects[ns] || null; }

  function all() {
    return Object.keys(state.objects).map(function (k) { return state.objects[k]; });
  }

  function withRole(role) {
    return all().filter(function (o) { return o.role === role && o.alive; });
  }

  function remove(ns) {
    if (state.objects[ns]) state.objects[ns].alive = false;
  }

  // -- systems -----------------------------------------------------------
  //: `always` systems keep updating after the game is won or lost.  The HUD is
  //: the reason this exists: without it the win banner can never appear,
  //: because the banner is painted by a system that stopped running the moment
  //: the game ended.
  function system(id, order, update, draw, always) {
    state.systems = state.systems.filter(function (s) { return s.id !== id; });
    state.systems.push({ id: id, order: order || 0, update: update,
                         draw: draw || null, always: !!always });
    state.systems.sort(function (a, b) { return a.order - b.order; });
  }

  // -- loop --------------------------------------------------------------
  var STEP = 1 / 60;
  var acc = 0;
  var last = null;

  function frame(dt) {
    // dt in seconds, already scaled. Clamped so a tab switch cannot teleport
    // the player through a wall.
    dt = Math.min(dt, 0.1) * (params.speed_scale || 1);
    state.t += dt;
    state.frame += 1;
    for (var i = 0; i < state.systems.length; i += 1) {
      if (state.status !== "playing" && !state.systems[i].always) continue;
      state.systems[i].update(dt, state);
    }
    endFrame();
  }

  function drawFrame(ctx) {
    for (var i = 0; i < state.systems.length; i += 1) {
      if (state.systems[i].draw) state.systems[i].draw(ctx, state);
    }
  }

  var rafId = null;
  function start(canvas, ctx) {
    if (rafId !== null) return;             // idempotent: never two loops
    var tick = function (now) {
      if (last === null) last = now;
      acc += (now - last) / 1000;
      last = now;
      var guard = 0;
      while (acc >= STEP && guard < 5) { frame(STEP); acc -= STEP; guard += 1; }
      if (acc > STEP) acc = 0;              // dropped frames: skip, do not spiral
      if (ctx) {
        ctx.clearRect(0, 0, params.width, params.height);
        drawFrame(ctx);
      }
      rafId = global.requestAnimationFrame(tick);
    };
    rafId = global.requestAnimationFrame(tick);
  }

  //: Deterministic advance, for tests.  Never used in the browser loop.
  function step(n, dt) {
    for (var i = 0; i < (n || 1); i += 1) frame(dt || STEP);
  }

  //: Draw one frame into a context.  Exists so rendering can be tested without
  //: starting a loop: `step()` advances the world but deliberately draws
  //: nothing, and the only other caller of drawFrame is the rAF tick.  That
  //: left "does the game actually paint the player" unverifiable, which is how
  //: the platformer shipped with no renderer at all.
  function render(ctx) {
    if (!ctx) return false;
    ctx.clearRect(0, 0, params.width, params.height);
    drawFrame(ctx);
    return true;
  }

  function end(status) {
    state.status = status || "won";
    state.log.push({ t: state.t, event: status });
  }

  //: Everything an assertion can disturb, captured so the next assertion
  //: starts from the same world.  Without this, "hold Right moves the player"
  //: fails simply because an earlier test parked the player at the right wall.
  function snapshot() {
    return JSON.parse(JSON.stringify({
      objects: state.objects, status: state.status, hud: state.hud, t: state.t
    }));
  }

  function restore(snap) {
    if (!snap) return;
    Object.keys(state.objects).forEach(function (ns) {
      if (snap.objects[ns]) {
        var target = state.objects[ns];
        var src = snap.objects[ns];
        Object.keys(src).forEach(function (k) { target[k] = src[k]; });
      }
    });
    state.status = snap.status;
    state.hud = snap.hud;
    state.t = snap.t;
    state.input.keys = {};
    state.input.pressed = {};
  }

  global.BOXZ = {
    // state the verifier reads
    get state() { return state; },
    get params() { return params; },
    // configuration
    configure: configure,
    bind: bind,
    // input
    down: down, pressed: pressed, endFrame: endFrame,
    // scene
    add: add, get: get, all: all, withRole: withRole, remove: remove,
    // systems
    system: system,
    // loop
    start: start, step: step, render: render, end: end,
    snapshot: snapshot, restore: restore,
    //: read-only view of registered systems, for tests and debugging
    systems: function () {
      return state.systems.map(function (s) {
        return { id: s.id, order: s.order, always: s.always };
      });
    },
    // test hook
    _reset: function () {
      state.t = 0; state.frame = 0; state.objects = {}; state.systems = [];
      state.input.keys = {}; state.input.pressed = {}; state.status = "playing";
      state.hud = {}; state.log = [];
    }
  };
}(typeof window !== "undefined" ? window : this));
