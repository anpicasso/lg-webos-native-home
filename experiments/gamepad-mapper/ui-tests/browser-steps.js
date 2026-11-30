'use strict';
window.addEventListener('load',async()=>{
 const $=id=>document.getElementById(id), f=window.fixture, results=[];
 const check=(yes,msg)=>{if(!yes)throw Error(msg+' (foco: '+document.activeElement.id+')');results.push(msg);};
 const settle=()=>new Promise(resolve=>setTimeout(resolve,5));
 const key=(k,n)=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:k,keyCode:n,bubbles:true,cancelable:true}));
 const down=()=>key('ArrowDown',40),right=()=>key('ArrowRight',39),back=()=>key('Escape',27),activate=()=>key('Enter',13);
 try {
  await settle();check(document.activeElement.id==='toggle','foco inicial en el interruptor');check(document.activeElement.id==='toggle' && $('toggle').textContent==='Desactivado','interruptor apagado');activate();await settle();check(f.state.enabled && $('toggle').textContent==='Activado','confirmación del interruptor');check(document.querySelector('.motor').textContent.includes('No comprueba si el mando responde'),'no confunde motor y preferencia');
  key('ArrowUp',38);right();await settle();check(document.activeElement.id==='nav-apps','navegación a aplicaciones');check($('app-com.renjfk.hotaru').getAttribute('aria-pressed')==='true'&&$('app-new.app').getAttribute('aria-pressed')==='false','solo Hotaru excluida');
  $('app-new.app').focus();activate();await settle();check(f.state.excluded.includes('new.app') && document.activeElement.id==='app-new.app','guardar exclusión y mantener foco');activate();await settle();check(!f.state.excluded.includes('new.app'),'volver a admitir');
  f.inventory='points';$('inventory').click();await settle();check(!!$('app-lp.app'),'alternativa de launch points');f.inventory='denied';$('inventory').click();await settle();check($('catalog-state').textContent.includes('manualmente') && !$('app-lp.app'),'denegación del catálogo');
  $('manual').focus();activate();check(document.activeElement.id==='app-id','entrada manual enfocada');$('app-id').value='../invalid';down();activate();check($('dialog-body').querySelector('[role=alert]').textContent.length && !$('shade').hidden,'rechazo de ID inválido');$('app-id').value='manual.app';down();activate();await settle();check(f.state.excluded.includes('manual.app') && $('shade').hidden,'exclusión manual');
  back();right();right();down();check(document.activeElement.id==='slot-305','Cruz primero');down();check(document.activeElement.id==='slot-306','Círculo después');down();check(document.activeElement.id==='advanced','otros botones accesibles');activate();down();check(document.activeElement.id==='guide','guía accesible');down();check(document.activeElement.id==='slot-304','primer código avanzado');activate();check(document.activeElement.id==='act-none','opción vacía');down();activate();await settle();check(f.state.bindings['304']==='UP' && document.activeElement.id==='slot-304','asignación y retorno de foco');activate();key('ArrowUp',38);activate();await settle();check(!Object.prototype.hasOwnProperty.call(f.state.bindings,'304'),'quitar asignación');
  $('slot-317').focus();activate();check($('dialog-body').querySelectorAll('.choice').length===33,'todas las acciones más vacía');back();check(document.activeElement.id==='slot-317','Atrás conserva foco');back();check(document.activeElement.id==='nav-general','Atrás vuelve a General');
  f.failWrite=true;down();activate();await settle();check($('toggle').disabled && $('toggle').textContent==='Sin confirmar' && $('status').textContent.includes('no confirmado'),'fallo de escritura no se presenta como éxito');$('reload').click();await settle();check($('toggle').textContent==='Activado','recupera estado autoritativo');
  document.body.dataset.result='PASS';
 } catch(e){document.body.dataset.result='FAIL: '+e.message;}
 document.body.dataset.checks=String(results.length);
});
