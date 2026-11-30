'use strict';
// Test-only platform boundary. Never packaged or loaded by the production page.
window.fixture = {state:{enabled:false,excluded:['com.renjfk.hotaru'],bindings:{}},inventory:'apps',failWrite:false,requests:[]};
window.PalmServiceBridge = class {
  call(uri, payload) {
    const f=window.fixture, params=JSON.parse(payload); f.requests.push(uri); let reply;
    const owner='luna://org.homebrew.gamepadmapper.service/', sam='luna://com.webos.applicationManager/';
    if(uri===owner+'getPolicy') reply=Object.assign({returnValue:true},f.state);
    if(uri===owner+'setPolicy'){if(f.failWrite)reply={returnValue:false};else {f.state=params;reply=Object.assign({returnValue:true},params);}}
    if(uri===sam+'listApps')reply=f.inventory==='apps'?{returnValue:true,apps:[{id:'new.app',title:'Nueva aplicación'},{id:'com.renjfk.hotaru',title:'Hotaru'}]}:{returnValue:false};
    if(uri===sam+'listLaunchPoints')reply=f.inventory==='points'?{returnValue:true,launchPoints:[{id:'lp.app',title:'App visible'}]}:{returnValue:false};
    if(!reply)throw Error('Ruta no reconocida'); queueMicrotask(()=>this.onservicecallback(JSON.stringify(reply)));
  }
};
