/* Parallax-ish backdrop drawn behind the scene.
 *
 * Registers with a very low order so it paints first, and never touches game
 * state beyond reading the canvas size.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var P = B.params;
  var SKY = __sky__;
  var GROUND = __ground__;
  var STARS = __stars__;

  var seeds = [];
  for (var i = 0; i < STARS; i += 1) {
    seeds.push({ x: (i * 137.5) % P.width, y: (i * 71.3) % (P.height - 60), r: (i % 3) + 1 });
  }

  B.system("background_design", __order__, function () {}, function (ctx) {
    ctx.fillStyle = SKY;
    ctx.fillRect(0, 0, P.width, P.height);
    for (var i = 0; i < seeds.length; i += 1) {
      ctx.fillStyle = GROUND;
      ctx.beginPath();
      ctx.arc(seeds[i].x, seeds[i].y, seeds[i].r, 0, Math.PI * 2);
      ctx.fill();
    }
  });
}(typeof window !== "undefined" ? window : this));
