/* Directional movement for any object with vx/facing.
 *
 * Named for the keyboard because that is the common case, but it reads
 * BOXZ.input (the runtime's input map), never the DOM.  Anything that writes
 * that map -- arrow keys, WASD, or the on-screen touch buttons in
 * ui_overlay/touch_controls -- therefore drives the same movement code.  That
 * is why touch and keyboard cannot drift apart: there is one movement path.
 *
 * Only horizontal intent: left/right set vx and facing.  Vertical motion
 * belongs to gravity_jump, because "can I move sideways" and "can I jump" are
 * different questions a player may want to enable separately.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var SPEED = __speed__;
  var USE_WASD = __wasd__;

  var LEFT = USE_WASD ? ["a", "A", "ArrowLeft"] : ["ArrowLeft"];
  var RIGHT = USE_WASD ? ["d", "D", "ArrowRight"] : ["ArrowRight"];

  B.system("keyboard_controls", __order__, function (dt) {
    var p = B.get("player");
    if (!p || !p.alive) return;
    if (B.down.apply(null, LEFT)) { p.vx = -SPEED; p.facing = -1; }
    else if (B.down.apply(null, RIGHT)) { p.vx = SPEED; p.facing = 1; }
    else { p.vx = 0; }
  });
}(typeof window !== "undefined" ? window : this));
