// A tiny CLI: run a page's HTML + script and report what the DOM looks like.
// The evaluation suite calls this with a generated page; nothing else uses it.
//
// Input (JSON on stdin):
//   { "html": "...", "script": "...", "actions": [ {"click": "#id"} ],
//     "read": {"text": "#id", "style": {"selector": "#id", "props": ["color"]}},
//     "wait_ms": 50 }
// Output (JSON on stdout):
//   { "ok": bool, "error": str|null, "dom": {...}, "styles": {...}, "console": [...] }
import { JSDOM, VirtualConsole } from 'jsdom';

const chunks = [];
for await (const c of process.stdin) chunks.push(c);
let req;
try {
  req = JSON.parse(Buffer.concat(chunks).toString('utf8'));
} catch (e) {
  console.log(JSON.stringify({ ok: false, error: 'bad input JSON: ' + e.message }));
  process.exit(0);
}

const logs = [];
const vc = new VirtualConsole();
vc.on('error', (m) => logs.push(String(m)));
vc.on('jsdomError', (e) => logs.push('jsdomError: ' + (e && e.message ? e.message : String(e))));

const out = { ok: false, error: null, dom: {}, styles: {}, console: logs };

try {
  const dom = new JSDOM(req.html || '<!doctype html><html><body></body></html>', {
    runScripts: 'dangerously',
    url: 'https://boxz.invalid/',
    // No pretendToBeVisual: that installs a real-clock rAF, and now that the
    // boot block correctly starts the game loop, the harness would never get
    // control back.  The verifier steps the world explicitly via BOXZ.step().
    pretendToBeVisual: false,
    virtualConsole: vc,
  });
  const { window } = dom;

  // A real 2D canvas, so browser-tier assertions can read back pixels. jsdom
  // still has no layout or paint -- a CSS claim remains unverifiable -- but
  // "the renderer put pixels on the canvas" is now checkable, and it is the
  // claim that matters most for a game.
  try {
    const { createCanvas, Image } = await import('@napi-rs/canvas');
    window.HTMLCanvasElement.prototype.getContext = function (kind) {
      if (kind !== '2d') return null;
      if (!this.__c) this.__c = createCanvas(this.width || 300, this.height || 150);
      if (this.__c.width !== this.width || this.__c.height !== this.height) {
        this.__c.width = this.width || 300;
        this.__c.height = this.height || 150;
      }
      return this.__c.getContext('2d');
    };
    window.Image = Image;
    out.canvas = true;
  } catch (e) {
    out.canvas = false;
    out.canvas_error = String(e);
  }

  if (req.script) {
    try {
      window.eval(req.script);
    } catch (e) {
      out.error = 'script threw: ' + (e && e.message ? e.message : String(e));
    }
  }

  // Snapshot the world the page settled into. Every assertion restores this,
  // so one test's damage cannot make the next test fail.
  if (window.BOXZ && window.BOXZ.snapshot) {
    try { window.__boxzInit = window.BOXZ.snapshot(); } catch (e) { /* noop */ }
  }

  // Fire the requested interactions, letting timers run between them.
  const settle = (ms) => new Promise((r) => setTimeout(r, ms));
  await settle(0);
  for (const action of req.actions || []) {
    if (action.click) {
      const el = window.document.querySelector(action.click);
      if (!el) { out.error = 'no element for click ' + action.click; break; }
      el.click();
      await settle(req.wait_ms || 10);
    }
    if (action.dispatch) {
      const el = window.document.querySelector(action.dispatch.selector);
      if (!el) { out.error = 'no element for dispatch ' + action.dispatch.selector; break; }
      const ev = new window.Event(action.dispatch.type, { bubbles: true });
      if (action.dispatch.value !== undefined) el.value = action.dispatch.value;
      el.dispatchEvent(ev);
      await settle(req.wait_ms || 10);
    }
    if (action.set) {
      const el = window.document.querySelector(action.set.selector);
      if (!el) { out.error = 'no element for set ' + action.set.selector; break; }
      el.value = action.set.value;
      el.dispatchEvent(new window.Event('input', { bubbles: true }));
      await settle(req.wait_ms || 10);
    }
    if (action.eval) {
      try { window.eval(action.eval); } catch (e) { out.error = 'action eval threw: ' + e.message; }
      await settle(req.wait_ms || 10);
    }
  }
  await settle(req.wait_ms || 10);

  const read = req.read || {};
  for (const [name, sel] of Object.entries(read.text || {})) {
    const el = window.document.querySelector(sel);
    out.dom[name] = el ? el.textContent : null;
  }
  for (const [name, spec] of Object.entries(read.style || {})) {
    const el = window.document.querySelector(spec.selector);
    const vals = {};
    if (el) {
      const cs = window.getComputedStyle(el);
      for (const p of spec.props || []) vals[p] = cs.getPropertyValue(p);
    }
    out.styles[name] = el ? vals : null;
  }
  for (const [name, sel] of Object.entries(read.count || {})) {
    out.dom[name] = window.document.querySelectorAll(sel).length;
  }
  for (const [name, sel] of Object.entries(read.exists || {})) {
    out.dom[name] = !!window.document.querySelector(sel);
  }
  // ---- Boxz: run declared skill assertions ---------------------------
  if (Array.isArray(req.assertions) && req.assertions.length) {
    out.results = {};
    for (const a of req.assertions) {
      const rec = { status: 'error', detail: '' };
      try {
        // Restore the world captured right after load, so every assertion is
        // independent of the ones before it.
        if (window.BOXZ && window.BOXZ.restore && window.__boxzInit) {
          window.BOXZ.restore(window.__boxzInit);
        }
        if (a.setup) window.eval(a.setup);
        if (window.__boxzTest && window.__boxzTest.clearInput === undefined) {
          // no prelude: nothing to do
        }
        // direct eval: returns the completion value, so both a bare
        // expression and a multi-statement program ending in one work.
        const value = window.eval(a.expr);
        rec.status = value ? 'pass' : 'fail';
        if (!value) rec.detail = 'expression was false: ' + a.expr;
      } catch (e) {
        rec.status = 'error';
        rec.detail = (e && e.message ? e.message : String(e));
      }
      out.results[a.key] = rec;
      if (rec.detail) out.console.push(a.key + ': ' + rec.detail);
    }
  }

  if (out.error === null) out.ok = true;
} catch (e) {
  out.error = 'harness failure: ' + (e && e.message ? e.message : String(e));
}
console.log(JSON.stringify(out));
