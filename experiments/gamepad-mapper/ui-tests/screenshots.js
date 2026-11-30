'use strict';
// Reproducible LOCAL evidence: the browser fixture supplies only the TV service.
const fs=require('node:fs'),path=require('node:path'),{inspect,browser}=require('./chromium');
const dest=path.join(__dirname,'screenshots'),init=fs.readFileSync(path.join(__dirname,'browser-fixture.js'),'utf8');
(async()=>{
 if(!browser)throw Error('Chromium no disponible');
 await inspect({init},async({evaluate,shot,wait})=>{
  await wait("document.activeElement.id==='toggle'");await shot(path.join(dest,'01-general.png'));
  await evaluate('toggle.click()');await wait("toggle.getAttribute('aria-checked')==='true'");await shot(path.join(dest,'02-ajuste-guardado.png'));
  await evaluate("document.getElementById('nav-apps').click()");await wait("document.getElementById('app-com.renjfk.hotaru')");await evaluate("document.getElementById('app-com.renjfk.hotaru').focus()");await shot(path.join(dest,'03-aplicaciones.png'));
  await evaluate("document.getElementById('nav-buttons').click();document.getElementById('slot-305').focus()");await shot(path.join(dest,'04-botones.png'));
  await evaluate("document.getElementById('slot-305').click()");await shot(path.join(dest,'05-elegir-accion.png'));
 });
 await inspect({width:1280,height:720,init},async({shot})=>shot(path.join(dest,'06-general-720.png')));
 await inspect({},async({wait,shot})=>{await wait("document.activeElement.id==='reload'",6500);await shot(path.join(dest,'07-sin-conexion.png'));});
 console.log(dest);
})().catch(e=>{console.error(e);process.exitCode=1;});
