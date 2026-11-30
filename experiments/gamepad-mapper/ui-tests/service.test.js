'use strict';
const test=require('node:test'), assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const api=path.join(__dirname,'../service/service.js');
const P=require('../service/policy'), APP='org.homebrew.gamepadmapper', SVC=APP+'.service';
// Simulates only the LS2/DB8 boundary. Production handlers and serialization run unmodified.
function platform(db={}) {
  const methods={}, calls=[];
  const bus={register:(name,fn)=>{methods[name]=fn;},call:(uri,body,cb)=>{
    calls.push({uri,body:structuredClone(body)}); let r;
    switch(uri){
      case 'luna://com.palm.db/putKind': r={returnValue:!db.denyKind && body.owner===SVC && body.private===true && body.sync===false};break;
      case 'luna://com.palm.db/find':
        assert.deepEqual(body,{query:{from:SVC+':1',limit:2}});
        r=db.readError || {returnValue:true,results:db.row?[structuredClone(db.row)]:[]}; break;
      case 'luna://com.palm.db/put': {
        const o=body.objects[0];
        assert.equal(body.objects.length,1);
        // DB8 owns the opaque ID. No assumed file path and no caller-chosen record ID.
        if (!db.row) assert.equal(o._id,undefined,'first put must let DB8 generate its opaque ID');
        if (db.quota || (db.row && o._rev!==db.row._rev)) r={returnValue:false};
        else {db.row={...o,_id:o._id||'J8rTIa65u++',_rev:db.row?db.row._rev+1:1};r={returnValue:true,results:[{id:db.row._id,rev:db.row._rev}]};}break;
      }
      default: throw new Error('unexpected call '+uri);
    }
    queueMicrotask(()=>cb({payload:r}));
  }};
  assert.ok(fs.existsSync(api),'missing service registration');
  require(api).register(bus);
  return {db,calls,request:(method,sender,payload)=>new Promise(resolve=>methods[method]({sender,payload,respond:resolve}))};
}
test('getPolicy is read-only after startup; setPolicy is durable across service instances',async()=>{
 const db={}, a=platform(db); const saved={enabled:true,excluded:['tv.demo'],bindings:{304:'BLUE'}};
 assert.deepEqual(await a.request('getPolicy',undefined,{}),{returnValue:true,...P.defaults()});
 assert.deepEqual(await a.request('setPolicy',APP,saved),{returnValue:true,...saved});
 const b=platform(db);const res=await b.request('getPolicy','worker',{});
 assert.deepEqual(res,{returnValue:true,...saved});const n=b.calls.length;
 await b.request('getPolicy','another.reader',{});assert.deepEqual(b.calls.slice(n).map(c=>c.uri),['luna://com.palm.db/find']);
});
test('unknown, prefixed, decorated, payload-supplied and sibling identities cannot write',async()=>{
 const a=platform();for(const sender of [undefined,null,{},'','org.homebrew.gamepadmapper 42',APP+'.other',SVC,' '+APP]){
 const valid=await a.request('setPolicy',sender,P.defaults());assert.equal(valid.errorCode,403);
 const reply=await a.request('setPolicy',sender,{...P.defaults(),sender:APP});assert.equal(reply.errorCode,403);}
 assert.equal((await a.request('setPolicy',APP,{...P.defaults(),sender:APP})).errorCode,400);
 assert.ok(!a.db.row);assert.ok(!a.calls.some(c=>c.uri.endsWith('/put')));
});
test('corrupt or foreign record, bad DB8 envelope, denied namespace and failed put fail closed',async()=>{
 for(const db of [{denyKind:true},{readError:{returnValue:'true',results:[]}}, {readError:{returnValue:true}}, {row:{state:'{}'}}, {row:{state:'garbage',_kind:'wrong'}}]){
  const a=platform(db);for(const [m,args] of [['getPolicy',{}],['setPolicy',P.defaults()]]){
   const x=await a.request(m,APP,args);assert.equal(x.returnValue,false);assert.notEqual(x.enabled,true);}
  assert.ok(!a.calls.some(c=>c.uri.endsWith('/put')));
 }
 const a=platform({quota:true});assert.equal((await a.request('setPolicy',APP,{...P.defaults(),enabled:true})).returnValue,false);
 assert.equal((await a.request('getPolicy',APP,{})).enabled,false);
});
