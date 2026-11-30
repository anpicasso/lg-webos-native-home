'use strict';
const Service = require('webos-service');
const api = require('./service');
if (typeof process.getuid !== 'function' || typeof process.geteuid !== 'function' ||
    process.getuid() === 0 || process.geteuid() === 0) throw new Error('Se requiere un servicio webOS sin privilegios');
api.register(new Service(api.SERVICE, undefined, {noBuiltinMethods:true}));
