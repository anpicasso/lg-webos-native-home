'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const base=path.join(__dirname,'..');
test('packaged entry uses the supplied module, normal identity, exact registrations and no builtins',()=>{
 const meta=require('../service/package.json'), reg=require('../service/services.json'),app=require('../app/appinfo.json');const source=fs.readFileSync(path.join(base,'service',meta.main),'utf8');
 function boot(ids){let log=[];class Bus {constructor(name,unused,opts){log.push([name,unused,opts.noBuiltinMethods]);}register(name){log.push(name);}call(uri,params,cb){cb({payload:{returnValue:true}});}};
 const context={process:ids,require:key=>{if(key==='webos-service')return Bus;if(key==='./service')return require('../service/service');assert.fail(key);}};
 vm.runInNewContext(source,context);return log;}
 const actual=boot({getuid:()=>2500,geteuid:()=>2500});assert.deepEqual(actual,[[reg.id,undefined,true],'getPolicy','setPolicy']);
 for(const ids of [{},{getuid:()=>1,geteuid:()=>0},{getuid:()=>0,geteuid:()=>1}])assert.throws(()=>boot(ids));
 assert.equal(reg.id,app.id+'.service');assert.equal(meta.version,app.version);assert.deepEqual(reg.services[0].commands.map(c=>c.name),actual.slice(1));const png=fs.readFileSync(path.join(base,'app',app.icon));assert.equal(png.readUInt32BE(16),80);assert.equal(png.readUInt32BE(20),80);
});
