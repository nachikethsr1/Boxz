import { JSDOM, VirtualConsole } from 'jsdom';
import fs from 'node:fs';
const html = fs.readFileSync('/tmp/page.html','utf8');
const logs=[]; const vc=new VirtualConsole();
vc.on('jsdomError',e=>logs.push('ERR: '+(e.message||e)));
const dom=new JSDOM(html,{runScripts:'dangerously',url:'https://boxz.invalid/',pretendToBeVisual:true,virtualConsole:vc});
const w=dom.window;
try { console.log(JSON.stringify({r:w.eval(process.argv[2]),logs})); }
catch(e){ console.log(JSON.stringify({threw:String(e),logs})); }
