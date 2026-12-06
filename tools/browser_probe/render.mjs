// Render a composed page in jsdom with a real 2D canvas backend, then read back
// pixels.
//
// What this proves and what it does not
// ------------------------------------
// jsdom has no layout and no paint, so a *browser* assertion (a CSS colour, a
// box that is 40px tall) still cannot be checked here.  But the game draws into
// a <canvas> with the 2D context, and `@napi-rs/canvas` implements that context
// for real.  So "the renderer actually put the player on the canvas" -- which is
// the single most important visual claim -- *can* be verified in this sandbox.
//
// The distinction matters: this is not browser verification.  It is renderer
// verification.  Layout, paint, CSS and input are still unverified.
//
//   node render.mjs /tmp/page.html '<js expression returning JSON>'
import { JSDOM, VirtualConsole } from 'jsdom';
import fs from 'node:fs';
import { createCanvas, Image } from '@napi-rs/canvas';

const [file, expr] = process.argv.slice(2);
const html = fs.readFileSync(file || '/tmp/page.html', 'utf8');
const logs = [];
const vc = new VirtualConsole();
vc.on('jsdomError', (e) => logs.push('ERR: ' + (e.message || e)));

let canvasCalls = 0;
const dom = new JSDOM(html, {
  runScripts: 'dangerously',
  url: 'https://boxz.invalid/',
  // Deliberately NO pretendToBeVisual: it installs a rAF driven by a real
  // clock, so a game that starts its own loop never returns control to the
  // harness and the probe hangs.  The verifier steps the world explicitly.
  virtualConsole: vc,
  beforeParse(window) {
    // Every <canvas> gets a real backing context.
    window.HTMLCanvasElement.prototype.getContext = function (kind) {
      if (kind !== '2d') return null;
      if (!this.__c) {
        this.__c = createCanvas(this.width || 300, this.height || 150);
        canvasCalls += 1;
      }
      // keep the backing store in step with the element
      if (this.__c.width !== this.width) this.__c.width = this.width || 300;
      if (this.__c.height !== this.height) this.__c.height = this.height || 150;
      return this.__c.getContext('2d');
      return this.__c.getContext('2d');
    };
    window.HTMLCanvasElement.prototype.toDataURL = function () {
      return this.__c ? this.__c.toDataURL() : '';
    };
    window.Image = Image;
    // No rAF: the harness steps the simulation, so nothing self-schedules.
    window.requestAnimationFrame = undefined;
  },
});

const w = dom.window;
function readPixels(canvas, w0, h0) {
  const ctx = canvas.getContext('2d');
  const { data } = ctx.getImageData(0, 0, w0, h0);
  const colours = new Set();
  let opaque = 0;
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] > 0) {
      opaque += 1;
      colours.add(`${data[i]},${data[i + 1]},${data[i + 2]}`);
    }
  }
  return { opaque, distinctColours: colours.size };
}

try {
  const result = w.eval(expr);
  const canvas = w.document.getElementById('boxz-canvas');
  let pixels = null;
  if (canvas) {
    const width = w.BOXZ && w.BOXZ.params ? w.BOXZ.params.width : canvas.width;
    const height = w.BOXZ && w.BOXZ.params ? w.BOXZ.params.height : canvas.height;
    try {
      pixels = readPixels(canvas, width, height);
    } catch (e) {
      pixels = { error: String(e) };
    }
  }
  console.log(JSON.stringify({ r: result, pixels, canvasCalls, logs }));
  process.exit(0);
} catch (e) {
  console.log(JSON.stringify({ threw: String(e), canvasCalls, logs }));
}
process.exit(0);
