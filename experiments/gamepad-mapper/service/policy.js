'use strict';
function defaults() { return { enabled: false, excluded: ['com.renjfk.hotaru'], bindings: {} }; }
const ACTIONS = ('UP DOWN LEFT RIGHT OK BACK HOME SETTINGS INPUT VOLUP VOLDOWN MUTE CHUP CHDOWN PLAYPAUSE PREVIOUS NEXT GUIDE RED GREEN YELLOW BLUE ' +
  'DIGIT0 DIGIT1 DIGIT2 DIGIT3 DIGIT4 DIGIT5 DIGIT6 DIGIT7 DIGIT8 DIGIT9').split(' ');
function record(x) { return x !== null && typeof x === 'object' && (Object.getPrototypeOf(x) === Object.prototype || Object.getPrototypeOf(x) === null); }
function check(ok) { if (!ok) throw new Error('Política no válida'); }
function validID(id) { return typeof id === 'string' && id.length >= 2 && id.length <= 128 && /^[a-z0-9]/.test(id) && !/[^a-z0-9.-]/.test(id); }
function validate(v) {
  check(record(v) && Object.keys(v).sort().join('|') === 'bindings|enabled|excluded');
  check(typeof v.enabled === 'boolean' && Array.isArray(v.excluded) && v.excluded.length <= 256 && record(v.bindings));
  const seen = Object.create(null), keys = Object.keys(v.bindings), bindings = {};
  for (let i = 0; i < v.excluded.length; i++) {
    const id = v.excluded[i]; check(validID(id) && !seen[id]); seen[id] = true;
  }
  check(keys.length <= 14);
  keys.forEach(function (k) {
    check(String(Number(k)) === k && Number.isInteger(Number(k)) && Number(k) >= 304 && Number(k) <= 317);
    check(ACTIONS.indexOf(v.bindings[k]) !== -1); bindings[k] = v.bindings[k];
  });
  const result = {enabled: v.enabled, excluded: v.excluded.slice().sort(), bindings: bindings};
  // Leave room in the companion's bounded LS2 response buffer.
  check(JSON.stringify(result).length <= 24576);
  return result;
}
module.exports = { defaults, validate, ACTIONS, validID, record };
