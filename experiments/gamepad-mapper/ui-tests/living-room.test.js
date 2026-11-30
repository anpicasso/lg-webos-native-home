'use strict';
const test=require('node:test'), assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {inspect,browser}=require('./chromium');
const init=fs.readFileSync(path.join(__dirname,'browser-fixture.js'),'utf8');
for (const [width,height] of [[1920,1080],[1280,720]]) {
 test('Desde el sofá: ajuste principal, exclusión y botones reconocibles a '+width+'×'+height,{skip:!browser && 'Chromium no disponible'},async()=>{
  await inspect({init,width,height},async({evaluate})=>{
   const home=await evaluate(`({initial:document.activeElement.id,scope:document.querySelector('#p-general').innerText,allFits:view.scrollHeight<=view.clientHeight+2,visibleAction:document.querySelector('#toggle-action')?.innerText})`);
   assert.equal(home.initial,'toggle','OK debe accionar el ajuste principal');assert.ok(await evaluate("parseInt(getComputedStyle(document.activeElement).outlineWidth)>=4"),'foco visible en la captura');assert.ok(home.allFits);assert.match(home.scope,/Hotaru/);assert.match(home.visibleAction,/activar/i);
   await evaluate(`document.getElementById('nav-buttons').click()`);
   const simple=await evaluate(`document.getElementById('p-buttons').innerText`);
   assert.match(simple,/Cruz/);assert.match(simple,/Círculo/);assert.doesNotMatch(simple,/EV_KEY|ejes 16|Código 30[47]/);
   await evaluate(`document.getElementById('advanced').click()`);
   assert.equal(await evaluate(`!!document.getElementById('slot-304').offsetWidth`),true);
  });
 });
}
test('las excepciones van primero; el resto sigue el ajuste, incluso apagado',{skip:!browser},async()=>{
 const many=`${init}\nconst Base=PalmServiceBridge;window.PalmServiceBridge=class extends Base {call(uri,p){if(uri.endsWith('/listApps'))return this.onservicecallback(JSON.stringify({returnValue:true,apps:[{id:'aaa.app',title:'Ajedrez'},{id:'com.renjfk.hotaru',title:'Hotaru'}]}));super.call(uri,p);}};`;
 await inspect({init:many},async({evaluate,wait})=>{
  await evaluate("document.getElementById('nav-apps').click()");await wait("document.getElementById('app-aaa.app')");
  assert.deepEqual(await evaluate(`Array.from(catalog.children,b=>[b.id,b.querySelector('.badge').textContent])`),[['app-com.renjfk.hotaru','Controles del juego'],['app-aaa.app','Seguir el ajuste general']]);
 });
});
