'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {inspect,browser}=require('./chromium');
const init=fs.readFileSync(path.join(__dirname,'browser-fixture.js'),'utf8');
const local={skip:!browser && 'Chromium no disponible'};
test('puente tardío y lectura lenta: no finge apagado, no escribe, no roba foco',local,async()=>{
 const delayed=`${init}\nconst Real=window.PalmServiceBridge; delete window.PalmServiceBridge;
  // Virtualize platform wait durations, not app state. One service call must see a real delay beyond 5.5 s.
  const nativeTimeout=window.setTimeout.bind(window); window.setTimeout=(fn,ms)=>nativeTimeout(fn,Math.max(1,ms/20));
  window.WebOSServiceBridge={}; setTimeout(()=>{window.PalmServiceBridge=class extends Real {call(uri,p){if(uri.endsWith('/getPolicy'))setTimeout(()=>super.call(uri,p),8000);else super.call(uri,p);}};},1200);`;
 await inspect({init:delayed},async({evaluate,wait})=>{
  assert.equal(await evaluate("toggle.disabled && !toggle.hasAttribute('aria-checked')"),true,'una lectura pendiente no es un ajuste desactivado');
  await evaluate("document.getElementById('nav-buttons').click()");
  await wait("!toggle.disabled && toggle.getAttribute('aria-checked')==='false'",2300);
  assert.equal(await evaluate("document.activeElement.id"),'nav-buttons');
  assert.deepEqual(await evaluate('fixture.requests.map(r=>r.split("/").pop())'),['getPolicy']);
 });
});
test('volver del segundo plano durante un guardado obliga a releer una sola vez',local,async()=>{
 const writes=`${init}\nconst Base=PalmServiceBridge; window.PalmServiceBridge=class extends Base {call(uri,p){if(uri.endsWith('/setPolicy')){window.finishWrite=()=>{super.call(uri,p);fixture.state.enabled=false;};return;}super.call(uri,p);}};`;
 await inspect({init:writes},async({evaluate,wait})=>{
  await evaluate("toggle.click();toggle.click();document.dispatchEvent(new Event('visibilitychange'));document.dispatchEvent(new Event('visibilitychange'));finishWrite()");
  await wait("!toggle.disabled && toggle.getAttribute('aria-checked')==='false'",1200);
  assert.deepEqual(await evaluate('fixture.requests.map(r=>r.split("/").pop())'),['getPolicy','setPolicy','getPolicy']);
 });
});
test('timeout: ofrece reintento y descarta el resultado tardío de la consulta anterior',local,async()=>{
 const delayed=`${init}\nconst nativeTimeout=window.setTimeout.bind(window);window.setTimeout=(fn,ms)=>nativeTimeout(fn,ms/25);const Real=PalmServiceBridge;let reads=0;window.PalmServiceBridge=class extends Real {call(uri,p){if(uri.endsWith('/getPolicy') && reads++===0){window.late=()=>this.onservicecallback(JSON.stringify({...fixture.state,returnValue:true,enabled:true}));return;}super.call(uri,p);}};`;
 await inspect({init:delayed},async({evaluate,wait})=>{
  await wait("!reload.disabled && toggle.disabled && document.activeElement===reload");
  assert.ok(await evaluate("!toggle.hasAttribute('aria-checked')"));
  await evaluate('reload.click()');await wait("!toggle.disabled");await evaluate('late()');
  assert.equal(await evaluate("toggle.getAttribute('aria-checked')"),'false');
  assert.ok(await evaluate('fixture.requests.every(r=>!r.endsWith("/setPolicy"))'));
 });
});
