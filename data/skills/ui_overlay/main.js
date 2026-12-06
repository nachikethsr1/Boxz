/* The HTML shell around the canvas: HUD slots, instructions, responsive fit.
 *
 * A structure-only skill.  It creates the elements other skills paint into,
 * so no other skill has to invent DOM ids.
 *
 * It owns the on-screen buttons, so it also owns the code that turns them into
 * input.  They write BOXZ.state.input -- the same map the keyboard writes -- so
 * a touch press and an arrow key are indistinguishable to every physics skill.
 * Binding them anywhere else would duplicate that path and let the two drift.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  if (!B) return;
  var SHOW_TOUCH = __show_touch__;

  var MAP = { "btn-left": "ArrowLeft", "btn-right": "ArrowRight", "btn-jump": " " };
  var pad = document.querySelector(".boxz-touchpad");
  if (pad) pad.style.display = SHOW_TOUCH ? "" : "none";
  if (SHOW_TOUCH && document.body) document.body.classList.add("boxz-touch");

  Object.keys(MAP).forEach(function (id) {
    var el = document.getElementById(id);
    if (!el) return;
    var key = MAP[id];
    var press = function (e) {
      if (e && e.preventDefault) e.preventDefault();
      if (!B.state.input.keys[key]) B.state.input.pressed[key] = true;
      B.state.input.keys[key] = true;
    };
    var release = function (e) {
      if (e && e.preventDefault) e.preventDefault();
      B.state.input.keys[key] = false;
    };
    ["touchstart", "mousedown"].forEach(function (ev) {
      el.addEventListener(ev, press);
    });
    ["touchend", "mouseup", "touchcancel", "mouseleave"].forEach(function (ev) {
      el.addEventListener(ev, release);
    });
  });
}(typeof window !== "undefined" ? window : this));
