# DualSense como mando LG: alternativas, botones y encendido

## ¿Ya existe?
Revisamos diez índices de Homebrew públicos y proyectos independientes. No encontramos una aplicación comprobada para el conjunto exacto: webOS 7.6, DualSense Bluetooth, navegación de sistema, interruptor y exclusión por app, sin reemplazar Home. Es un resultado de búsqueda, no una prueba de inexistencia. El catálogo principal ofrece **LG Input Hook**, para teclas del mando LG; no se recomienda interceptar procesos del sistema para esta función. LG Input Mapper trabaja sobre el mando virtual Magic Remote y deja sin reasignar varias teclas esenciales.[2] Luma acepta gamepads en su propio launcher, no aplica una política general a la TV.[3] Superd22 sirve para emparejar HID; aquí ese paso ya funciona.[4] evsieve es reutilizable como motor general Linux, pero no trae IPK/políticas por app de LG.[5] webOS Homebrew documenta navegación y volumen nativos desde 8.3; no asumirlos en 7.6 ni recomendar actualizar una TV rooteada para ello.[1]

CleanYourTV permite acciones distintas por aplicación para el mando LG, pero no documenta cómo convertir los ejes de este DualSense en navegación de sistema con paso transparente a Hotaru.[12] Magic Mapper permite condicionar acciones a la app activa, pero su alcance documentado es reasignar el Magic Remote.[13]

## Botones de referencia y perfil propuesto
La referencia LG es la familia de mando MR22 de 2022. Incluye encendido, números/acceso rápido, volumen, silencio, canales, Inicio, Atrás, rueda/OK, direcciones, entradas, ajustes, voz, colores y accesos a servicios (varían por país).[6] El DualSense tiene cruceta, cuatro botones frontales, PS, Create, Options, sticks y clics L3/R3, L1/R1 y gatillos L2/R2, panel táctil/clic, micrófono y mute.[7] Las equivalencias de abajo son una propuesta, no una especificación de Sony/LG.

| Entrada | Función TV sugerida | Evidencia o condición |
|---|---|---|
| Cruceta; ✕; ○ | Flechas; OK; Atrás | Pulsaciones y liberaciones físicas observadas con Hotaru cerrado, no confundir con resultado de navegación. |
| PS corto | Inicio | Verificar que el firmware exponga ese botón; si no, usar otro botón disponible, no encender/apagar. |
| Options; Create | Ajustes rápidos; entradas/HDMI | Acciones de interfaz, sin inventar un teclado según la posición de los botones. |
| L1 / R1 | Volumen − / + | Simétrico y accesible. Probar también con audio externo si se usa. |
| L2 / R2 | Canal − / + | En TV en vivo. Si sólo informan eje analógico, dejar sin asignar en la versión digital; umbral con histéresis sería mejora aparte. |
| □; △ | Reproducir/pausar; guía de TV | Función dependiente de la aplicación. |
| R3 o tecla mute, si aparece | Silenciar el audio de la TV | El botón mute del DualSense silencia su propio micrófono de origen: es una propuesta independiente para el audio del TV, no equipararlos. |
| L3 / clic del panel | Botón libre (p. ej., guía/pista siguiente si se detecta) | No prometer movimiento táctil, desplazamiento o giroscopio; respetar el Magic Remote apagado por defecto. |
| Colores, 0–9, anterior/siguiente, atajos de apps | Acciones opcionales donde se reconozcan; pensar en segunda capa o teclado en pantalla a futuro | No hay una equivalencia directa para todas en un solo nivel. Ni las combinaciones ni una paleta están comprobadas. |
| Voz, puntero, encendido/apagado | Sin asignar por defecto | Un botón no reemplaza micrófono, acelerómetro, puntero ni radio de standby. No confundir display apagado con suspensión. |

En esta unidad el perfil Bluetooth 054c:0ce6 anuncia EV_KEY **304–317** y EV_ABS **0–5,16,17**. Observados de forma individual: ejes de cruceta 16/17, ✕=305, ○=306. Los demás códigos anunciados no establecen qué botón físico los genera. El lector opcional `extras/calibrate_once.py` es de sólo lectura y se ejecuta en el Linux de la tele, no abre el Magic Remote, no graba ni traduce botones y no persiste.

## ¿Puede el botón PS encender esta LG?
No verificamos ni encontramos soporte para que **este DualSense emparejado directamente a esta TV** sea una fuente de despertado. Una app que corre con la tele encendida no crea esa capacidad en suspensión profunda: la plataforma/bus debe admitirla.[9] LG documenta *TV On With Mobile* para ThinQ (Wi-Fi o Bluetooth en Android; Wi-Fi en iPhone); no es una promesa para cualquier periférico Bluetooth.[8] En esta tele no vimos un control estándar de wake de HCI en sysfs: tampoco prueba que no exista un circuito propietario. No hubo apagados, pruebas de encendido, ni cambios en Quick Start+, emparejamientos o firmware.

Con una PS5 **real por HDMI**, el botón PS de un mando emparejado a la consola puede encender la consola.[10] Con enlace HDMI activado en la fuente y SIMPLINK en la TV, habilitar «One-Touch Play» y comprobar el encendido coordinado.[11][14] Es otra ruta: arrancaría la consola y podría cambiar a su entrada; no sustituye al DualSense conectado a la TV para jugar vía Hotaru. Para jugar con el mando conectado directamente a la LG y sin activar otra consola, mantener el mando LG o ThinQ como encendido. Un PC/domótica ya activo con mando conectado podría originar Wake-on-LAN sólo si la TV lo admite y tras una prueba específica; no se requiere para el uso normal y no forma parte del paquete.

## Sources

[1] https://www.webosbrew.org/develop/guides/native/gamepad
[2] https://github.com/fivefold3/lginputmapper
[3] https://github.com/ecklf/lg-luma
[4] https://github.com/Superd22/webos-gamepad
[5] https://github.com/KarsMulder/evsieve
[6] https://www.lg.com/content/dam/channel/wcms/mx/download/mr22_manual.pdf
[7] https://www.playstation.com/content/dam/global_pdc/en/corporate/support/manuals/accessories/ps5-accessories/dualsense-wireless-controller-cfi-zct1w/CFI-ZCT1W_Wireless_Controller_Instruction_Man_EN_EXPMED.pdf
[8] https://www.lg.com/us/support/help-library/lg-tv-how-to-set-up-the-lg-thinq-app-on-your-lg-smart-tv--20152745625356
[9] https://www.kernel.org/doc/html/v5.13/admin-guide/pm/suspend-flows.html
[10] https://www.playstation.com/en-us/support/hardware/ps5
[11] https://www.lg.com/us/support/help-library/lg-tv-how-to-enable-hdmi-cec-CT10000018-20153164607551
[12] https://lasharor.github.io/cleanyourtv-WebOS/key-remap
[13] https://github.com/andrewfraley/magic_mapper
[14] https://blog.ja.playstation.com/2022/06/27/20220627-ps5
