/* The DOM overlay: score, lives and the win/lose banner.
 *
 * Kept out of canvas on purpose.  Text drawn on canvas is invisible to jsdom,
 * so a DOM overlay makes the state of the game *assertable* as well as more
 * accessible.
 */
(function (global) {
  "use strict";
  var B = global.BOXZ;
  var SHOW_SCORE = __show_score__;
  var SHOW_LIVES = __show_lives__;
  var SHOW_BANNER = __show_banner__;

  var scoreEl = document.getElementById("boxz-score");
  var livesEl = document.getElementById("boxz-lives");
  var bannerEl = document.getElementById("boxz-banner");
  var hintEl = document.getElementById("boxz-hint");

  function paint() {
    var hud = B.state.hud;
    if (scoreEl && SHOW_SCORE) {
      scoreEl.textContent = "Score " + (hud.score || 0);
    }
    if (livesEl && SHOW_LIVES) {
      var p = B.get("player");
      var n = p && p.health !== undefined ? p.health : 0;
      var hearts = "";
      for (var i = 0; i < n; i += 1) hearts += "\u2665";
      livesEl.textContent = hearts || "\u2661";
    }
    if (hintEl) { hintEl.textContent = hud.hint || ""; }
    if (bannerEl && SHOW_BANNER) {
      if (B.state.status === "won") {
        bannerEl.textContent = "You win";
        bannerEl.className = "boxz-banner won";
      } else if (B.state.status === "lost") {
        bannerEl.textContent = "Game over";
        bannerEl.className = "boxz-banner lost";
      } else {
        bannerEl.textContent = "";
        bannerEl.className = "boxz-banner";
      }
    }
  }

  // `always`: the win/lose banner is painted here, so this must keep
  // running after the game stops being "playing".
  B.system("hud_score", 100, function () { paint(); }, null, true);
  paint();
}(typeof window !== "undefined" ? window : this));
