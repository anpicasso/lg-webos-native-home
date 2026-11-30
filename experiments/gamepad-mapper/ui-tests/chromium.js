'use strict';
// Node 22+, no dependencies. Inspect the actual document without modifying its CSP.
const fs = require('node:fs'), path = require('node:path'), os = require('node:os');
const {spawn} = require('node:child_process'), {pathToFileURL} = require('node:url');
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const browser = [process.env.CHROMIUM_BIN,'C:/Program Files/Google/Chrome/Application/chrome.exe','C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','/usr/bin/chromium','/usr/bin/google-chrome','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(x => x && fs.existsSync(x));
const app = path.resolve(__dirname,'../app/index.html');
async function inspect({init='', opaque=false, width=1920, height=1080, html}, run) {
  const scratch = process.platform === 'win32' ? path.join(process.env.LOCALAPPDATA,'hermes','cache','scratch') : os.tmpdir();
  fs.mkdirSync(scratch,{recursive:true});
  const root=fs.mkdtempSync(path.join(scratch,'mapper-chrome-')), profile=path.join(root,'profile');
  const chrome=spawn(browser,['--headless','--disable-gpu','--disable-background-networking','--disable-sync','--disable-component-update','--disable-default-apps','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
  const exited=new Promise(resolve=>chrome.once('exit',resolve)); let socket, send;
  try {
    const portFile=path.join(profile,'DevToolsActivePort');
    for(let i=0; !fs.existsSync(portFile) && i<200; i++) await pause(25);
    const port=Number(fs.readFileSync(portFile,'utf8').split('\n')[0]);
    const targets=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
    socket=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
    await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject;});
    let seq=0; const pending=new Map(), events=[];
    socket.onmessage=e=>{const m=JSON.parse(e.data);if(m.id && pending.has(m.id)){const {resolve,reject,timer}=pending.get(m.id);clearTimeout(timer);pending.delete(m.id);if(m.error)reject(Error(m.error.message));else resolve(m.result);}else if(m.method)events.push(m);};
    send=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;const timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout: '+method));},10000);pending.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params}));});
    const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;};
    const wait=async (expression,ms=3500)=>{const end=Date.now()+ms;do{if(await evaluate(expression))return;await pause(30);}while(Date.now()<end);throw Error('Timed out: '+expression);};
    await send('Page.enable');await send('Runtime.enable');await send('Log.enable');
    await send('Page.bringToFront');await send('Emulation.setFocusEmulationEnabled',{enabled:true});
    await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
    if(init)await send('Page.addScriptToEvaluateOnNewDocument',{source:init});
    let target=app;
    if(html!==undefined){target=path.join(root,'isolated.html');fs.writeFileSync(target,html);}
    const url=opaque ? 'data:text/html;base64,'+fs.readFileSync(target).toString('base64') : pathToFileURL(target).href;
    await send('Page.navigate',{url});await wait("location.href!=='about:blank' && document.readyState==='complete'");
    const shot=async dest=>{const r=await send('Page.captureScreenshot',{format:'png'});fs.mkdirSync(path.dirname(dest),{recursive:true});fs.writeFileSync(dest,Buffer.from(r.data,'base64'));};
    return await run({evaluate,wait,send,events,shot});
  } finally {
    if(socket && socket.readyState===WebSocket.OPEN){socket.send(JSON.stringify({id:99999,method:'Browser.close'}));socket.close();}
    await Promise.race([exited,pause(500)]);if(chrome.exitCode===null)chrome.kill();await exited;
    fs.rmSync(root,{recursive:true,force:true,maxRetries:8,retryDelay:100});
  }
}
module.exports={inspect,browser,app};
