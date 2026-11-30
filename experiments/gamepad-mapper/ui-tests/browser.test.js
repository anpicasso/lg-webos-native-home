'use strict';
const test=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path');
const {browser,inspect}=require('./chromium');
const script=name=>fs.readFileSync(path.join(__dirname,name),'utf8');
test('real browser: D-pad focus, editing, manual fallback, confirmation and failure states',{skip:!browser && 'Chromium no disponible'},async()=>{
 await inspect({init:script('browser-fixture.js')+'\n'+script('browser-steps.js')},async({wait,evaluate})=>{
  await wait('document.body.dataset.result');
  assert.equal(await evaluate('document.body.dataset.result'),'PASS');
  assert.ok(Number(await evaluate('document.body.dataset.checks'))>=22);
 });
});
