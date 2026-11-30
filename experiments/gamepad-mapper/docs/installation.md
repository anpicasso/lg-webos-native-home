# Instalación local y retirada de Gamepad Mapper for webOS

**El IPK no inicia ningún proceso root.** Instalar sólo el IPK permite abrir la interfaz y guardar la política; no autoriza al servicio JavaScript a escribir en `/dev/uinput`. Para traducir pulsaciones hace falta, además, el compañero manual. Está pensado para una TV propia **que ya administres como root**. Si no cuentas con ese acceso, instala sólo la interfaz o detente. No cambies permisos de dispositivos, grupos, roles LS2, Homebrew Channel ni Home para hacerlo funcionar.

## 1. Construir y comprobar en el PC

Desde la raíz del proyecto, con **Python 3.11** y la CLI de LG `@webos-tools/cli@3.2.6` ya disponible en la caché de npm:

```console
python --version
python -B tools/test_delivery.py -v
python -B tools/delivery.py build --root . --out dist
python -B tools/delivery.py verify --root . --out dist
```

`dist` debe estar ausente o vacío. Para conservar una entrega anterior, elige otro directorio vacío en **ambos** comandos. La prueba unitaria crea su propio proyecto ficticio temporal; nunca lo distribuyas. El `build` real toma únicamente los componentes permitidos de `app/`, `service/` y `worker/worker.py`, comprueba que el worker tenga entrada de script y no dependa de módulos locales, y llama a `ares-package --no-minify` desde un directorio temporal limpio. Usa npm en modo **offline**. No instala una CLI global, no publica ni busca/conecta una TV.

La entrega contiene:

| Archivo | Para qué sirve |
|---|---|
| `org.homebrew.gamepadmapper_<versión>_all.ipk` | UI web y servicio JS `org.homebrew.gamepadmapper.service`, ambos normales; `companion/worker.py` es una copia **inerte**, no un punto de arranque. |
| `delivery.json` | SHA-256 del IPK completo, archivos fuente, control, contenido real del tar de datos y los tres archivos del compañero. Guardar en el PC con las fuentes revisadas. |
| `companion/worker.py` | Copia exacta del worker para revisión. Nunca ejecutar la copia del directorio instalable/escribible de la app como root. |
| `companion/provision.py` | Aprovisionador de una sola entrega: contiene los bytes y hashes fijados de `worker.py` y `manager.py`. Sólo se usa manualmente desde el PC de administración. No va en el IPK. |
| `companion/manager.py` | Verifica, ejecuta en primer plano o retira **sólo** ese compañero. No instala hooks ni abre puertos. |

`verify` no se limita al manifiesto: lee `ar`, `control.tar.gz` y `data.tar.gz` sin extraer archivos a disco; compara cada miembro con las fuentes revisadas, los dos identificadores y la versión. Sólo admite `control` en el archivo de control: nada de `postinst`, `prerm` u otros scripts. Rechaza rutas/archivos no autorizados, enlaces, archivos de dispositivo, bits privilegiados y material PEM de clave privada. El archivo `packageinfo.json` generado por la CLI se valida aparte. Se excluyen pruebas, cachés, capturas, herramientas de calibración y material del televisor. El SHA comprueba integridad frente a una referencia de confianza; no es una firma de autor ni certifica el comportamiento del código. La CLI de Windows puede poner modos permisivos en su árbol de aplicaciones: **nunca** debe ser la fuente de código ejecutado con privilegios.

## 2. Instalar únicamente la interfaz, si se desea

En el PC del propietario, selecciona el televisor correcto en un instalador de IPK de confianza ya configurado y autenticado para el equipo; compara antes la identidad/huella del equipo con tu registro independiente. Selecciona sólo el IPK verificado del paso 1. No uses un instalador root, no extraigas manualmente el IPK sobre `/usr` y no marques el servicio para ejecución privilegiada. En Aplicaciones comprueba ID/versión y abre Gamepad Mapper. Inicialmente debe mostrar **OFF** y Hotaru (`com.renjfk.hotaru`) en las exclusiones. La UI guarda política, no lanza al compañero; el mando LG sigue siendo el medio de salida.

Si la interfaz abre pero no responde el servicio JS, no amplíes permisos. Comprueba si se registró el ID exacto del servicio. Puede ser necesario cerrar/reabrir la app o un reinicio consentido tras una instalación/actualización, **sólo si se confirma** que el ciclo de vida de ese servicio lo requiere en ese firmware. No reinicies servicios globales. No se ha validado el ciclo de vida en la TV.

## 3. Compañero opcional: alta explícita del administrador

**Nada de esta sección se ejecuta al compilar o al abrir la UI.** Requiere Linux aarch64, Python 3.8.2 de confianza con su biblioteca estándar, el dispositivo root existente `/dev/uinput` (0600) y una sesión administrativa del propietario ya autorizada. No uses ejecución remota de HBC ni obtengas permisos desde la app. El código instalado vive exclusivamente en `/var/lib/org.homebrew.gamepadmapper.admin`, nunca en el directorio del IPK. Todos los componentes de la ruta deben existir como directorios reales, propiedad de root y no escribibles por grupo/otros; el directorio privado final se crea nuevo con 0700. **Si algo no cumple, detente:** no modifiques permisos/rutas de la TV para salvar el chequeo.

Ejemplo opcional para **Git Bash en el PC** con un alias OpenSSH de administración **preexistente**. No es un script de despliegue: ejecuta cada instrucción por separado y comprueba su resultado. Sustituye `MI_TV_ADMIN` por el alias correcto del propietario; verifica por un canal independiente su clave de host, el alias/destino y que el usuario remoto **ya es root**. `StrictHostKeyChecking=yes` exige que esa clave conste ya en tu almacén de confianza; no acepta una huella nueva ni un cambio. No copies ni incluyas contraseñas o claves privadas. Rechaza cualquier aviso de identidad distinta. Comprueba que `/usr/bin/env` y `/usr/bin/python3` son herramientas del sistema de confianza y no escribibles por usuarios ordinarios; si no lo son, no continúes.

```bash
python -B tools/delivery.py verify --root . --out dist
python -c 'import json; print(json.load(open("dist/delivery.json"))["companion"])'
sha256sum dist/companion/provision.py dist/companion/manager.py dist/companion/worker.py
```

Compara las **tres** sumas con el registro local revisado. Conserva aparte el SHA-256 de `manager.py` de **esa entrega** (64 caracteres hexadecimales). Conserva los archivos en el PC. No tomes el hash del televisor ni aceptes una URL como fuente de código.

**Alta, una sola vez** desde el PC: el intérprete remoto lee por la entrada estándar los bytes locales verificados, a través de la sesión autenticada; no descarga nada, no usa `/tmp` y no lee fuentes del IPK.

```bash
ssh -T -o StrictHostKeyChecking=yes -o ForwardAgent=no MI_TV_ADMIN '/usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3 -I -S -B - install' < dist/companion/provision.py
```

El aprovisionador **rechaza cualquier destino preexistente**, incluidos enlaces o instalaciones antiguas. Crea sólo `worker.py` y `manager.py`, ambos propiedad de root, 0400, y verifica la relectura. No usa el bit inmutable del sistema de archivos: los archivos son de sólo lectura, están bajo un directorio privado y se verifican por bytes. El dueño root conserva la capacidad de retirarlos. Si se interrumpe el alta y quedan archivos incompletos, no vuelvas a ejecutar una limpieza recursiva ni adoptes ese directorio. Inspecciona en lectura los nombres, tipos, propietarios, modos y hashes; detente ante cualquier resto no identificado.

**Verificación independiente antes de cada arranque**: en el PC, define `M` con la suma local que ya contrastaste. Ejecuta el verificador **del PC** por entrada estándar, no uno hallado en la TV. Exige la ruta completa de confianza, inventario exacto, ficheros regulares con un único enlace, propietario root, 0400 y ambos hashes. Si aparece contenido distinto o ya hay un proceso con el bloqueo, no ejecutará ni eliminará nada.

```bash
M=$(python -c 'import json; print(json.load(open("dist/delivery.json"))["companion"]["manager.py"])')
[[ "$M" =~ ^[0-9a-f]{64}$ ]] || { printf '%s\n' 'SHA del gestor no válido; detener la sesión.'; exit 1; }
ssh -T -o StrictHostKeyChecking=yes -o ForwardAgent=no MI_TV_ADMIN "/usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3 -I -S -B - check $M" < dist/companion/manager.py
```

Sólo después de recibir **«Verificado»**, abre una terminal **interactiva** para el arranque manual. No uses `&`, `nohup`, cron, supervisores ni un hook de arranque. El gestor vuelve a verificar el directorio controlado, retiene un bloqueo exclusivo y ejecuta sólo los bytes del worker protegido. `-I -S -B` aísla Python, no incorpora el directorio de trabajo ni paquetes de usuario y no genera bytecode. El helper no acepta comandos, rutas ni nombres de dispositivos desde la UI.

```bash
ssh -t -o StrictHostKeyChecking=yes -o ForwardAgent=no MI_TV_ADMIN "/usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3 -I -S -B /var/lib/org.homebrew.gamepadmapper.admin/manager.py run $M"
```

No hay arranque automático: al reiniciar la TV, el administrador debe volver a verificar y arrancar manualmente si lo desea. La ruta de administración no se instala en unidades del sistema, firmware, Home, su puerta de presentación ni los filtros del mando original.

## 4. OFF, parada y retirada no son lo mismo

- **OFF en la app:** conserva el proceso manual y los ajustes, pero no debe emitir acciones del mando. Tampoco habilita el acceso de otros programas a `uinput`.
- **Parar:** pulsa **Ctrl+C** en la terminal de primer plano. Espera a que termine. Repite `check` desde el PC: si el bloqueo sigue ocupado, no ha quedado confirmada la parada. No mates procesos por nombre o por un PID copiado de otra sesión.
- **Retirar el compañero:** con el proceso parado y la misma entrega en el PC, ejecuta el siguiente comando. El verificador de confianza sólo borra los dos archivos exactos después de comprobar todo el conjunto, y quita el directorio sólo si queda vacío. Rechaza archivos, enlaces y estado ajenos. No hay hook que retirar.

```bash
ssh -T -o StrictHostKeyChecking=yes -o ForwardAgent=no MI_TV_ADMIN "/usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3 -I -S -B - uninstall $M" < dist/companion/manager.py
```

- **Retirar el IPK:** desinstala únicamente `org.homebrew.gamepadmapper` con el mismo gestor normal y comprueba que ya no figuran la app ni su servicio. El IPK y el compañero son independientes: retirar sólo uno no retira el otro. No borres directorios de otras apps ni cambies emparejamientos. Para cambiar de versión, retira primero el compañero anterior con su registro y verificador originales; la nueva entrega no sobrescribe la antigua.

## Qué falta aceptar en el equipo

No se ha instalado ni ejecutado esta entrega en la TV. No está demostrado que este firmware acepte ninguna tecla del teclado virtual (incluido Atrás), que el servicio se active en segundo plano ni que el compañero pueda leer las tres consultas LS2 desde esa sesión. Mantén el mando LG a mano. Con consentimiento del propietario, empieza en **OFF**, confirma que no hay duplicados; prueba una dirección y OK en una pantalla segura en **ON**; vuelve a OFF y verifica la parada. Confirma que Hotaru recibe el gamepad sin traducción y que Home, su puerta de presentación y el mando original se comportan igual. No pruebes encendido, suspensión o reinicio por defecto. Si la ruta virtual, la lectura de política o los permisos fallan, conserva OFF y detén el compañero; no otorgues privilegios a la app para investigar.
