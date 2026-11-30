'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const file = path.join(__dirname, '../service/policy.js');

test('first run is off, only Hotaru is excluded and optional slots are empty', () => {
  assert.ok(fs.existsSync(file), 'missing service policy model');
  const p = require(file);
  assert.deepEqual(p.defaults(), {enabled:false, excluded:['com.renjfk.hotaru'], bindings:{}});
  assert.deepEqual(p.validate(p.defaults()), p.defaults());
});

test('only canonical 304–317 EV_KEY overrides and the entire closed output enum are accepted', () => {
  const p = require(file);
  const actions = 'UP DOWN LEFT RIGHT OK BACK HOME SETTINGS INPUT VOLUP VOLDOWN MUTE CHUP CHDOWN PLAYPAUSE PREVIOUS NEXT GUIDE RED GREEN YELLOW BLUE'.split(' ').concat(Array.from({length:10},(_,i)=>'DIGIT'+i));
  for(let n=304;n<=317;n++) for(const a of actions){
    const v={enabled:true, excluded:[], bindings:{[n]:a}};
    assert.deepEqual(p.validate(v),v);
  }
  for(const v of [null,[],{}, {...p.defaults(),enabled:1}, {...p.defaults(),arbitrary:true},
    ...['0304','303','318','16','305\n','__proto__'].map(k=>({...p.defaults(),bindings:{[k]:'OK'}})),
    ...['POWER','VOICE','',false,'sh'].map(a=>({...p.defaults(),bindings:{304:a}})),
    ...[["a"],["BAD.APP"],["bad_id"],['../x'],['foo\n'],[''],['a'.repeat(129)],['dup','dup'],Array(257).fill('x')].map(excluded=>({...p.defaults(),excluded}))]){
    assert.throws(()=>p.validate(v));
  }
});
