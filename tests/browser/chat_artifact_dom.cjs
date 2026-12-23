// Simulated DOM test of the real chat UI, not a real-browser/download test.
const fs = require('fs');
const assert = require('assert');
const {JSDOM} = require('../../tools/browser_probe/node_modules/jsdom');
const html = fs.readFileSync('boxz/app/static/index.html', 'utf8');
const source = '</pre><script>window.pwned = true</script><b>code & stuff</b>';
let copied;
const final = {
  text: 'Project built', trace: {source:'conversation', model_invoked:false},
  artifact: {url:'/api/artifacts/abc_123.zip', previews:[
    {name:'index.html', content:source}, {name:'game.js', content:'console.log("ok");'},
    {name:'broken.js', content:null, error:'File is not UTF-8 text; download the ZIP to view it.'}
  ]}
};
class FakeEventSource {
  constructor() {
    setTimeout(() => {
      this.onmessage({data:JSON.stringify({text:'Project built'})});
      this.onmessage({data:JSON.stringify({text:'Project built', final})});
      this.onmessage({data:'[DONE]'});
    }, 0);
  }
  close() {}
}
(async () => {
  const dom = new JSDOM(html, {
    url:'http://localhost:8000/', runScripts:'dangerously', pretendToBeVisual:true,
    beforeParse(win) {
      win.EventSource = FakeEventSource;
      win.fetch = async () => ({json:async () => ({available:false})});
      Object.defineProperty(win.navigator, 'clipboard', {value:{writeText:async text => {copied = text;}}});
    }
  });
  await dom.window.send('build it');
  const doc = dom.window.document;
  const summaries = [...doc.querySelectorAll('.project-files summary')].map(e => e.textContent);
  assert.deepStrictEqual(summaries, ['index.html','game.js','broken.js']);
  assert.equal(doc.querySelector('.project-files pre').textContent, source);
  assert.equal(dom.window.pwned, undefined, 'source is inert text, not inserted as HTML');
  assert.equal(doc.querySelectorAll('.project-files script').length, 0);
  assert(doc.querySelector('.project-files details').open);
  assert(doc.querySelector('.project-files').textContent.includes('not UTF-8'));
  const links = [...doc.querySelectorAll('.download-links a')];
  assert.equal(links.length, 2);
  assert.equal(links[0].getAttribute('download'), 'boxz-project.zip');
  assert.equal(links[1].getAttribute('target'), '_blank');
  assert.equal(links[1].getAttribute('href'), '/api/artifacts/abc_123.zip');
  doc.querySelector('.file-copy').click();
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(copied, source);
  assert.equal(doc.querySelector('.copy-status').textContent, 'Copied');
  dom.window.close();
  console.log('Simulated DOM passed: filenames, text, copy, links and inert HTML.');
})().catch(error => { console.error(error); process.exitCode = 1; });
