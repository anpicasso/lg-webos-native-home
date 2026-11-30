# Verificación y límites

## Dispositivo de referencia

LG50UQ8050PSB, webOS7.6.0/webOS22, firmware04.60.90, aarch64 y Homebrew Channel0.7.3. La instalación se probó durante octubre de2026. Los datos de red, cuentas, claves, journals vivos y dumps se mantienen fuera del repositorio.

## Revisión de noviembre de 2026

- En el dispositivo de referencia, mediante eventos de mando enviados por software y capturas del compositor: doce apps en modo compacto; expansión a tres filas sin perder el fondo; Atrás desde una fila inferior y ↑ adicional desde la primera fila vuelven al modo compacto. La flecha inferior y el lápiz de «Editar apps» se comprobaron en la imagen renderizada.
- Se intercambiaron dos entradas en el editor nativo, se comprobó el nuevo orden en el Home y se restauró el orden original completo. La navegación de ↑ al editor desde las columnas 3–6 se comprobó en el dispositivo. El desplazamiento con seis filas se probó en una escena Qt con datos sintéticos, no instalando apps adicionales en la TV.
- Se reprodujo con pruebas de regresión el fallo de precarga parcial: una respuesta satisfactoria sin una entrada Home con `isEnabled` booleano no implica disponibilidad. La primera corrección se aplicó y se comprobó que el Home volvió a mostrarse. La revisión del controlador que se publica añade además una protección para una operación anterior interrumpida durante el mismo arranque. Esa protección adicional se verifica con pruebas locales; no se instaló en el dispositivo para esta publicación. **No se realizó un nuevo reinicio completo para certificar esta revisión.** No equivale a prometer recuperación bajo cualquier avería.
- Se añadieron los tres catálogos indicados en [la guía](homebrew-catalogs.md) y se comprobó su persistencia al cerrar y volver a abrir Homebrew Channel, sin instalar paquetes. La publicación no incluye una copia de la configuración del dispositivo.

## Observaciones históricas de octubre de 2026

- Ocho overrides readonly y hashes/ownership válidos del mismo Home, sin otra app/launcher.
- Compacto once apps+Todas12, ampliado14LaunchPoints permitidos, editor/Back/ThinQ y herramientas finales.
- Reloj libre gris azulado, segundos arriba, mitad de tamaño principal anterior. Comparación de límites tipográficos estable mientras cambiaban segundos.
- Gate final probado en tres reinicios por software sin abrir Homebrew, incluidos dos lanzamientos anticipados forzados de Home viejo. Ventana sin marca retenida; sólo la personalizada verificada liberada. Prueba histórica del gate, no un coldboot eléctrico de la última revisión del mando.
- Captura física confirmó GoogleVoice18874398 y USP18874413 con press/release y deviceId3. El usuario comprobó toggle, controles básicos, MOVIES→Crunchyroll y mantenimiento del bloqueo al abrir la app.
- La primera prueba con restauración automática de ocho segundos era temporal y fue sustituida por toggle sin caducidad.
- La primera política de powerState indicaba bloqueado, pero el cursor reaparecía físicamente al encender. Tras añadir observación de visibilidad nativa, el usuario repitió apagado/encendido con mando, dejando antes ON: volvió OFF y el toggle funcionó.
- Instalación permanente del mando, desactivación, reaplicación e idempotencia verificadas. Modelo, handler y QObject final cargados; `desiredEnabled=false`, expiry0 y Timer de restitución inactivo. Core/QML idénticos a la prueba física; loader final sin trazas.
- Cadena final de referencia:17handlers LG+gateHome+remapeo. Versiones de134apps, precargas persistentes, hook de Home y rollback conservados durante la fase del mando. Diagnósticos/temporales retirados después de guardar evidencia privada.

## Pruebas offline públicas

`python tools/test.py` ejecuta las suites incluidas sin acceder a una TV. Los fixtures son sintéticos. Diez pruebas de la cuadrícula usan directamente los fragmentos de `home/deltas.json`; tres adicionales necesitan el contexto original de LG. Para ejecutar las trece, configura `LG_GENERATED_HOME` con la ruta absoluta a los archivos reconstruidos por `home/build_home.py` y ejecuta `node --test home/tests/grid.test.cjs`. Los ocho archivos se reconstruyeron y compararon byte por byte con la versión desplegada. El resumen y los hashes están en `home/verification.json`; el firmware no se publica.

Los tests históricos que dependían de rutas personales fueron adaptados a fixtures locales portables; no se cambió el controlador instalado para ocultar datos. CI y pruebas locales no son lo mismo: este repositorio incluye el ejecutor local, sin afirmar una ejecución de GitHub Actions inexistente.

## No demostrado por esta revisión

- Compatibilidad con otro firmware/modelo/mando.
- Ausencia de todo frame stock bajo cualquier avería; el recovery puede retirar el gate.
- Retirada de corriente/coldboot eléctrico o nuevo reboot completo de la última versión del mando. Apagado/encendido físico observado es standby/resume.
- Ratón USB o touchpad de teléfono con la política global de puntero.
- Nueva reproducción AirPlay/HDMI/DRM, calidad de señal o encendido desde iPhone en esta última fase. Apertura de interfaces no equivale a reproducción.
- Ahorro causal de RAM/CPU. Se prioriza bajo coste y no se añaden servicios residentes, pero las mediciones anteriores no se extrapolan a cargas futuras.

No se publican los backups privados como evidencia descargable; contienen estado específico y materiales que no corresponden a una distribución pública.
