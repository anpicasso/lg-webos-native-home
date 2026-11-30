'use strict';
const test=require('node:test'), assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),P=require('../service/policy');
const main=path.join(__dirname,'../app/index.html');
const {block}=require('./seal-page');
const mod={exports:{}};
require('node:vm').runInThisContext('(function(module){'+block(fs.readFileSync(main,'utf8'),'script')+'\n})')(mod);
const u=mod.exports;
test('UI permits all and only service actions and shows an unassigned choice',()=>{
 assert.ok(fs.existsSync(main),'missing TV UI');
 assert.deepEqual(Object.keys(u.labels).sort(),[''].concat(P.ACTIONS).sort());
 assert.match(u.labels[''],/Sin asignar/);
});
test('catalogue deduplicates native launch points by app id, ignores malformed and preserves exclusions',()=>{
 const data=u.catalogue([{id:'netflix',title:'Netflix'},{id:'netflix',launchPointId:'foo'}, {launchPointId:'other_default'}, {id:'../bad'}],['com.renjfk.hotaru']);
 assert.deepEqual(data.map(x=>[x.id,x.installed]),[['com.renjfk.hotaru',false],['netflix',true]]);
});
