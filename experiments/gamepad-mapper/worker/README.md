# Worker de DualSense (sin instalación)

Desde la raíz del proyecto:

```sh
python3 -I -B worker/worker.py --check
python3 -I -B -m unittest discover -s worker/tests -v
```

`--check` sólo comprueba importación y contratos locales. No abre dispositivos ni el bus. En Linux, `python3 -I -B worker/worker.py --probe-policy` hace **una sola lectura** a `getPolicy`, no abre ningún dispositivo ni muestra IDs de aplicaciones. Sale con 0 para una política válida (aunque esté apagada) y 1 si es inaccesible o inválida. No demuestra acceso a energía, foco ni teclado.

**Entrypoint del proceso:** `python3 -I -B worker/worker.py` sin argumentos. Un supervisor de confianza debe lanzar **una sola instancia**, desde una ubicación que la app, el servicio y sus usuarios no puedan modificar. Sólo `worker.py` se necesita en tiempo de ejecución. No carga módulos del directorio del proyecto, ajustes desde disco, plugins ni rutas indicadas por la aplicación. No instala nada, cambia permisos ni busca otros medios de acceso al bus.

## Contrato LS2

La única fuente de configuración es `luna-send -n 1 luna://org.homebrew.gamepadmapper.service/getPolicy '{}'`. El ejecutable está fijado a `/usr/bin/luna-send`. Sin shell, ambiente heredado, alias de identidad ni privilegios nuevos.

Ejemplo de respuesta **del servicio**, no archivo de ajustes:

```json
{"returnValue":true,"enabled":false,"excluded":["com.renjfk.hotaru"],"bindings":{"304":"SETTINGS"}}
```

`enabled` es booleano y `excluded` es obligatorio; como máximo 256 IDs válidos de hasta 128 caracteres. `bindings` es opcional: hasta 64 entradas con un código físico `EV_KEY` en decimal canónico entre `1` y `767` y una acción de la lista cerrada. Las entradas complementan o reemplazan los valores iniciales ✕=`305`→`OK`, ○=`306`→`BACK`. El número `304` de arriba es ilustrativo, no una identificación física. La cruceta es fija (`ABS_HAT0X=16`, `ABS_HAT0Y=17`, valores −1/0/+1). Se ignoran sticks, sensores, repeticiones y botones no asignados. El servicio controla las exclusiones: Hotaru está excluida en su política inicial; sólo una política válida y explícitamente habilitada permite entrada. Las apps nuevas son elegibles salvo exclusión.

Para cada **nueva pulsación candidata**, el worker lee el foco (`luna://com.webos.applicationManager/getForegroundAppInfo`), la política y la energía (`luna://com.webos.service.tvpower/power/getPowerState`); vuelve a leer el foco antes de emitir. Sólo se acepta `returnValue:true`, energía exactamente `Active` y el mismo `appId` válido y permitido. No hay caché de permisos ni suscripciones. Un timeout, datos ambiguos o una denegación descartan la pulsación; no se reintenta ese toque. Las lecturas tienen límite de tamaño y tiempo. No mantiene historiales de teclas o de apps ni abre puertos.

## Dispositivos y acciones

Encuentra por sysfs `DualSense Wireless Controller`, bus Bluetooth `0005`, `054c:0ce6`, sin número `eventN` fijo. Si no hay exactamente una coincidencia al conectar, no se conecta a ninguna. Abre el nodo de entrada **en sólo lectura y sin grab**, verifica en el descriptor la identidad/capacidades y toma una instantánea de botones y cruceta. Tras pérdida de sincronía descarta hasta `SYN_REPORT` y vuelve a tomar el estado. Si se desconecta, cierra teclado y entrada y vuelve a buscar con pausa de dos segundos; conectado, espera eventos sin sondear LS2 en reposo.

Sólo crea un teclado separado `Gamepad Mapper virtual keyboard` por `/dev/uinput` (carácter `10:223`, bus virtual, sin capacidades de repetición). Puede enumerarse al conectar el mando aunque la política esté OFF, pero en OFF no emite teclas. Nunca escribe en el mando, en un nodo RCU ni en el servicio. Cada toque se escribe completo: pulsar/sincronizar/soltar/sincronizar. No hay tecla virtual mantenida entre informes, no hay acción al soltar y no hay repetición por mantener. Se descartan eventos anteriores a la conexión, antiguos, llegados durante una autorización y en ráfagas; como máximo un toque por informe. Un fallo de escritura destruye el dispositivo, no reintenta una liberación tardía.

**Todos estos códigos de salida son candidatos Linux; ninguno se ha validado mediante este teclado virtual en LG.** `BACK=412` tiene evidencia previa por la ruta diferente del RCU, no por uinput. En particular `HOME`, `SETTINGS`, `INPUT` y `GUIDE` podrían no abrir la pantalla esperada. No hay acciones de encendido, voz, shell ni códigos de salida numéricos elegibles por la app.

| Acciones | Códigos evdev de salida en el mismo orden |
|---|---|
| UP, DOWN, LEFT, RIGHT | 103, 108, 105, 106 |
| OK, BACK, HOME, SETTINGS, INPUT | 28, 412, 172, 141, 241 |
| VOLUP, VOLDOWN, MUTE, CHUP, CHDOWN | 115, 114, 113, 402, 403 |
| PLAYPAUSE, PREVIOUS, NEXT, GUIDE | 164, 165, 163, 365 |
| RED, GREEN, YELLOW, BLUE | 398, 399, 400, 401 |
| DIGIT0 a DIGIT9 | 11, 2, 3, 4, 5, 6, 7, 8, 9, 10 |

## Límites pendientes

- Pruebas unitarias con fronteras simuladas. No demuestran que el kernel comercial acepte `UI_DEV_SETUP`, `EVIOCSCLOCKID` con `CLOCK_BOOTTIME`, que el compositor acepte este teclado, ni que LS2 permita al cliente leer el servicio normal. Sin esos requisitos se queda sin emitir; no hay fallback a RCU o bypass de permisos.
- La consulta de foco por LS2 y la entrega por uinput **no son atómicas**: un cambio después de la comprobación final no puede descartarse, y un overlay puede conservar el mismo `appId`. No es un aislamiento de foco a nivel compositor. Un juego con soporte nativo seguirá recibiendo el mando original: por eso conviene excluirlo.
- Los toques con más de 450 ms desde el evento no se reproducen. Las latencias y la aceptación por aplicación no se han medido en la TV. No se incluye calibración, autoinicio, supervisor ni política de despliegue en el worker.
