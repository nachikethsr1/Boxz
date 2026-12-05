/* Touch policy for the on-screen pad.
 *
 * The buttons and their input binding live in ui_overlay, because that is the
 * skill that creates the elements.  This skill decides *policy*: the page is
 * touch-enabled, and the jump button is shown or hidden to match the game.
 * Keeping policy separate is what lets a keyboard-only game and a touch game
 * share one movement implementation.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  if (!B) return;
  var SHOW_JUMP = __show_jump__;

  if (document.body) document.body.classList.add("boxz-touch");
  var jump = document.getElementById("btn-jump");
  if (jump) jump.style.display = SHOW_JUMP ? "" : "none";

  B.system("touch_controls", __order__, function () {});
}(typeof window !== "undefined" ? window : this));
