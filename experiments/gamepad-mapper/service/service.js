'use strict';
const crypto = require('crypto');
const P = require('./policy');
const APP = 'org.homebrew.gamepadmapper', SERVICE = APP + '.service';
const KIND = SERVICE + ':1';
const FIND = 'luna://com.palm.db/find', PUT = 'luna://com.palm.db/put', KIND_PUT = 'luna://com.palm.db/putKind';
function requireTrue(ok) { if (!ok) throw new Error('Almacén de preferencias no disponible o dañado'); }
function hash(body) { return crypto.createHash('sha256').update(body, 'utf8').digest('hex'); }
function rev(n) { return Number.isSafeInteger(n) && n > 0; }
function done(policy) { return Object.assign({returnValue:true}, policy); }
function failed(code, text) { return {returnValue:false, enabled:false, errorCode:code, errorText:text}; }
function register(bus) {
  let writing = false;
  function call(uri, params) {
    return new Promise((resolve, reject) => {
      let settled = false;
      const timer = setTimeout(() => { settled = true; reject(new Error('Tiempo de espera agotado')); }, 2500);
      try {
        bus.call(uri, params, message => {
          if (settled) return; settled = true; clearTimeout(timer);
          const r = message && message.payload;
          if (!P.record(r) || r.returnValue !== true) { reject(new Error('DB8 no disponible')); return; }
          resolve(r);
        });
      } catch (e) { clearTimeout(timer); reject(e); }
    });
  }
  // Establish DB8 ownership once per service activation, before any policy is trusted.
  // No policy is created here. A colliding kind owned by a different bus name is fatal.
  const namespaceReady = call(KIND_PUT, {id:KIND, owner:SERVICE, private:true, sync:false}).then(() => true, () => false);
  async function read() {
    requireTrue(await namespaceReady);
    const r = await call(FIND, {query:{from:KIND,limit:2}});
    requireTrue(Array.isArray(r.results) && r.results.length <= 1 && !r.next);
    if (!r.results.length) return {value:P.defaults(), revision:null, id:null};
    const row = r.results[0];
    requireTrue(P.record(row) && typeof row._id === 'string' && row._id.length > 0 && row._id.length <= 256 && row._kind === KIND && rev(row._rev) && !row._del && row.format === 1 &&
      typeof row.body === 'string' && row.body.length <= 24576 && row.sha256 === hash(row.body));
    const value = P.validate(JSON.parse(row.body));
    requireTrue(JSON.stringify(value) === row.body);
    return {value:value, revision:row._rev, id:row._id};
  }
  bus.register('getPolicy', function (m) {
    if (m.isSubscription || !P.record(m.payload) || Object.keys(m.payload).length) return m.respond(failed(400,'Consulta no válida'));
    // No side effects, even on first boot. No stale positive reads.
    return read().then(s => m.respond(done(s.value)), () => m.respond(failed(503,'No se pudo leer la política privada')));
  });
  bus.register('setPolicy', async function (m) {
    // sender belongs to the framework, not the JSON payload. Unknown encodings are denied.
    if (m.sender !== APP) return m.respond(failed(403,'Esta aplicación no puede guardar preferencias'));
    let value;
    try { if (m.isSubscription) throw new Error(); value = P.validate(m.payload); }
    catch (_) { return m.respond(failed(400,'Preferencias no válidas')); }
    if (writing) return m.respond(failed(409,'Otra escritura está en curso'));
    writing = true;
    let response;
    try {
      const previous = await read();
      const body = JSON.stringify(value);
      const row = {_kind:KIND, format:1, body:body, sha256:hash(body)};
      if (previous.revision !== null) {row._id = previous.id; row._rev = previous.revision;}
      const put = await call(PUT, {objects:[row]});
      requireTrue(Array.isArray(put.results) && put.results.length === 1 && put.results[0] && typeof put.results[0].id === 'string' && rev(put.results[0].rev));
      const confirmed = await read();
      requireTrue(confirmed.id === put.results[0].id && confirmed.revision === put.results[0].rev && JSON.stringify(confirmed.value) === body);
      response = done(confirmed.value);
    } catch (_) { response = failed(503,'No se pudo confirmar el guardado; vuelve a leer la política'); }
    finally { writing = false; }
    return m.respond(response);
  });
}
module.exports = {register, SERVICE};
