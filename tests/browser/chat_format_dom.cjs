// Simulated DOM test; does not establish real-browser rendering.
const fs = require('fs');
const assert = require('assert');
const {JSDOM} = require('../../tools/browser_probe/node_modules/jsdom');
const html = fs.readFileSync('boxz/app/static/index.html', 'utf8');
const urls = [];
class Source {
  constructor(url) {
    urls.push(url);
    setTimeout(() => {
      const first = urls.length === 1;
      const final = first
        ? {text:'Choose file format', trace:{source:'tool'}, format_choice:{id:'choice_123'}}
        : {text:'Ready to build', trace:{source:'conversation'}};
      this.onmessage({data: JSON.stringify({text:final.text})});
      this.onmessage({data: JSON.stringify({text:final.text, final})});
      this.onmessage({data:'[DONE]'});
    }, 0);
  }
  close() {}
}
(async () => {
  const dom = new JSDOM(html, {url:'http://localhost:8000/', runScripts:'dangerously',
    beforeParse(w) { w.EventSource=Source; w.fetch=async()=>({json:async()=>({available:false})}); }});
  await dom.window.send('Make a platformer');
  const buttons = [...dom.window.document.querySelectorAll('.format-choices button')];
  assert.deepStrictEqual(buttons.map(b => b.textContent), ['Single HTML file', 'Separate files']);
  buttons[0].click();
  await new Promise(resolve => setTimeout(resolve, 40));
  assert(buttons.every(b => b.disabled));
  const url = new URL(urls[1], 'http://localhost:8000/');
  assert.equal(url.searchParams.get('file_format'), 'single');
  assert.equal(url.searchParams.get('choice_id'), 'choice_123');
  assert(dom.window.document.querySelector('#log').textContent.includes('Ready to build'));
  dom.window.close();
})().catch(e => { console.error(e); process.exitCode = 1; });
