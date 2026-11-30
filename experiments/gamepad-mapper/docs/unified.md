# Gamepad Mapper 0.2.0: entrega única, instalación administrada

**Para el propietario hay un solo archivo:** `gamepad-mapper-0.2.0.py`. Contiene el instalador legible y una copia exacta del único IPK. El IPK incluye la aplicación web, el servicio de preferencias y ambos programas Python en `companion/`. No se descarga nada ni hay un segundo paquete de motor.

**Instalar el IPK desde el icono de Homebrew Channel no instala el motor ni su arranque.** Sirve para la UI y el servicio normales. La instalación completa requiere una sesión administrativa Linux ya autorizada en el dispositivo y el soporte de arranque de webOSbrew ya habilitado. La app no obtiene root, ejecuta órdenes del administrador ni instala el hook. No intentar compensar un error cambiando roles LS2, permisos de dispositivos o archivos de Home.

## Construcción y comprobación en el PC

Desde la raíz del proyecto, con Python 3.11 y `@webos-tools/cli@3.2.6` **ya en caché**:

```console
python -B tools/test_unified_delivery.py -v
python -B tools/unified_delivery.py build --out dist-unified
python -B tools/unified_delivery.py verify --out dist-unified
```

La salida debe ser nueva o estar vacía; no usar el `dist/` histórico. Se crean el `.py` y `org.homebrew.gamepadmapper_0.2.0_all.ipk` para quien quiera auditarlo o instalar sólo la UI. `verify` comprueba ambas salidas contra las fuentes, incluidos los bloques JS/CSS y sus hashes CSP en `app/index.html`, y muestra los SHA-256 de ambos archivos. Guardar **los dos valores** por un canal independiente de confianza; SHA-256 no acredita al autor. Una compilación distinta puede tener otra suma aun con las mismas fuentes: usar siempre las de la entrega realmente enviada.

## Administración (no son comandos de instalación del PC)

1. Usar sólo un directorio y una sesión confiables del administrador, no el árbol de la app. Antes de ejecutar **ningún** `.py`, comprobar su SHA-256 con una herramienta del sistema y compararlo con el valor externo del **bundle**. No ejecutar el bundle para que él mismo certifique su procedencia. `IPK_SHA` en los ejemplos es el **otro valor**: los 64 caracteres hexadecimales, en minúsculas, de la suma externa del IPK.
2. Para una migración, guardar fuera de la TV el IPK anterior revisado y las preferencias necesarias; dejar la app en **OFF**. El instalador no escribe políticas ni toca `/var/lib/org.homebrew.gamepadmapper.admin`. Mantener OFF hasta que el administrador haya retirado por separado el motor manual antiguo, para evitar dos lectores. No se recuperan preferencias haciendo un uninstall/reinstall.
3. Inspeccionar y, sólo cuando se autorice, instalar con la **misma** copia verificada. No necesita sesión persistente tras terminar:

```sh
/usr/bin/python3 -I -S -B gamepad-mapper-0.2.0.py inspect "$IPK_SHA"
/usr/bin/python3 -I -S -B gamepad-mapper-0.2.0.py install "$IPK_SHA"
```

Alternativa para un administrador que ya ha revisado y verificado el instalador genérico: `/usr/bin/python3 -I -S -B unified_install.py install RUTA_AL_IPK "$IPK_SHA"`. El genérico y el bundle aceptan también `inspect` y `rollback`. `inspect` es de sólo lectura y no requiere root. El genérico no busca archivos vecinos ni lee un segundo paquete. El instalador comprueba el IPK antes de pasarlo a webOS: sólo `control` en el tar de control; inventario fijo de carga, identidad y versión; tamaños limitados; sin links, rutas externas, archivos especiales ni scripts de mantenimiento.

### Contrato del alta

- Si no existe registro se rechaza un árbol previo huérfano. Si ya existe 0.1.0, sólo se acepta la versión normal cuyo IPK histórico tiene SHA-256 `6e83ce94e3258a94b21e70692501bc2e9a04cbed2a8b4b9c61f0c4d6efcd5e9c`: se comparan los hashes de **todos** los miembros del paquete anterior en sus ubicaciones instaladas contra la referencia incluida en el instalador. El IPK histórico no se envía. No se reemplaza una variante con el mismo número de versión. Una UI 0.2.0 ya instalada puede aprovisionarse si todos sus bytes esperados coinciden.
- Para instalar/actualizar, `com.webos.appInstallService/dev/install` recibe una copia de sólo lectura bajo un directorio temporal protegido de `/run`, contrastada de nuevo por SHA. Se espera un estado terminal, no sólo el acuse LS2. Se comprueba ID/versión/carpeta en SAM y el hash de cada archivo empaquetado en la instalación; `getPolicy` debe responder desde el servicio normal. Si el firmware no admite el staging o altera bytes, **no se adapta la referencia a la TV**. Fallo de cualquiera de estas comprobaciones impide el alta del motor.
- Se publican únicamente `worker.py`, `runtime_supervisor.py` y `manifest.json` como `root:root 0400` en `/var/lib/gamepad-mapper-runtime` (`root:root 0700`). El manifiesto contiene `app_id`, `version`, `appinfo_sha256`, `worker_sha256`, `supervisor_sha256`. Los programas proceden del IPK recibido y no del árbol instalado, que puede ser escribible. Los bytes leídos del árbol de la app sólo se comparan. Los directorios administrativos deben ser reales, root y no escribibles por grupo/otros.
- Un único hook `root:root 0700`, `/var/lib/webosbrew/init.d/65-gamepad-mapper`, revalida en cada invocación los tres archivos privados. Se ejecuta esa misma ruta durante el alta. Pide a `/usr/bin/systemd-run` la unidad transitoria `gamepad-mapper-runtime.service`, con `KillMode=control-group`; no escribe una unidad en `/etc` ni `/usr`. El supervisor se ejecuta con `/usr/bin/python3 -I -S -B`; el identificador y la procedencia de la unidad se comprueban antes de reutilizarla o pararla. El alta sólo se confirma tras registro, hash de contenido, proceso principal activo y telemetría fresca coherente con la política. No se abre ningún puerto.
- OFF no desinstala: el supervisor permanece para observar la preferencia y el worker queda parado. Un ON posterior puede tardar un intervalo de sondeo. El estado `running` acredita que el supervisor observó un hijo, no un mando conectado, una pulsación traducida ni el funcionamiento tras una suspensión.

## Recuperación

```sh
/usr/bin/python3 -I -S -B gamepad-mapper-0.2.0.py rollback "$IPK_SHA"
```

Usar el mismo bundle/IPK revisado. Se desarma su hook, se detiene únicamente la unidad identificada y se espera a que systemd la recoja; después se retiran la telemetría reconocida y los archivos privados propios por hash. Un archivo, modo o servicio ajeno se conserva y se comunica como error; no usar `rm -rf`, `pkill` ni reiniciar servicios compartidos. Si un corte interrumpe la operación, volver a comprobar registro/versión y ejecutar `rollback` con esa misma entrega antes del siguiente intento. Inventariar por separado cualquier resto que el instalador no pueda atribuirse.

**El rollback del motor no es un downgrade de UI.** Si webOS ya confirmó la actualización de UI, se deja registrada para no borrar DB8 ni datos del usuario aunque falle el motor. Una notificación LS2 perdida también puede dejar una UI actualizada: comprobar el estado efectivo antes de repetir. Si la UI es la 0.2.0 exacta, corregir el motivo del fallo, mantener OFF y repetir `install`. Para volver a la UI anterior, usar por separado su IPK histórico verificado y el instalador normal sólo si el firmware admite la operación conservando datos. No se afirma que un downgrade esté garantizado. Para una desinstalación total, retirar primero el motor; la eliminación de la app y sus datos es otra decisión explícita en el gestor normal.

## Alcance comprobado

Las pruebas locales empaquetan con la CLI real en modo offline, inspeccionan el `ar` y ambos tar, comparan el bundle y ejecutan su `inspect`. Para la transacción usan archivos reales en una raíz temporal y simulan LS2, systemd, el reloj y las propiedades POSIX en Windows. Ejecutan el código Python del hook generado, reproducen pérdida de estado en `/run`, colisiones, corrupción y rollback. Esto no constituye una instalación en webOS ni una prueba del cargador de hooks, Python 3.8 del televisor, reinicio físico, Bluetooth, mando o aplicaciones externas. La CLI puede avisar de `requiredACG` y la versión de Node; esos avisos no constituyen autorización para ampliar permisos.
