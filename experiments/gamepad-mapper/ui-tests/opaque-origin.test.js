'use strict';
const test=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs');
const {inspect,browser,app}=require('./chromium');
const html=fs.readFileSync(app,'utf8');
for(const [name,opaque] of [['file: sin archivos vecinos',false],['origen opaco',true]]) {
 test('Documento distribuido: CSS, JS e icono en '+name,{skip:!browser && 'Chromium no disponible'},async()=>{
  await inspect({html,opaque}, async ({evaluate,events})=>{
   const s=await evaluate(`({scale:parseInt(getComputedStyle(document.querySelector('h1')).fontSize),logo:document.querySelector('header img').naturalWidth,started:!!document.querySelector('[id^=slot-]'),requests:performance.getEntriesByType('resource').map(r=>r.name).filter(r=>!r.startsWith('data:'))})`);
   assert.ok(s.scale>=48,'H1 sin el estilo de TV: '+s.scale);assert.equal(s.logo,80,'El PNG empaquetado no ha cargado');assert.equal(s.started,true,'No se inició el JS');assert.deepEqual(s.requests,[]);
   assert.deepEqual(events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.entry?.text||e.method),[]);
  });
 });
}
test('CSP sellada al contenido distribuido; la única imagen coincide con el icono del Home',()=>{
 const {sealed}=require('./seal-page'),path=require('node:path');
 assert.equal(html,sealed(html));
 assert.deepEqual(Buffer.from(html.match(/srcset="data:image\/png;base64,([A-Za-z0-9+/=]+) 1x"/)[1],'base64'),fs.readFileSync(path.join(__dirname,'../app/icon.png')));
 const csp=html.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/)[1];
 assert.match(csp,/^default-src 'none'; script-src 'sha256-[^']+'; style-src 'sha256-[^']+'; img-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'$/);
});
test('la modificación de un solo bloque invalida su hash sin afectar al icono',{skip:!browser},async()=>{
 const changed=html.replace('<script>','<script>/* comentario de prueba */').replace('<style>','<style>/* comentario de prueba */');
 await inspect({html:changed,opaque:true},async({evaluate})=>{
  assert.deepEqual(await evaluate(`({ran:!!document.getElementById('slot-305'),scale:parseInt(getComputedStyle(document.querySelector('h1')).fontSize),icon:document.querySelector('header img').naturalWidth})`),{ran:false,scale:32,icon:80});
 });
});
