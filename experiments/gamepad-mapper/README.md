# Gamepad Mapper for webOS

## En pausa — 30 de noviembre de 2026

Por decisión del propietario se desinstalaron de la TV Gamepad Mapper, su servicio y el motor manual. No hay motor ni hook de arranque del proyecto activos. Se conservan el mando normal, el Home personalizado, Hotaru y el emparejamiento Bluetooth del DualSense. Este directorio conserva el trabajo pendiente; no es una versión terminada ni una instalación recomendada.

Últimas comprobaciones reales: DualSense Bluetooth detectado y preferencias OFF con Hotaru excluido; creación/destrucción de uinput aceptada por el kernel. Las pulsaciones del teclado virtual no movieron el foco del Home, ni añadiendo capacidades de teclado. El compositor no abrió el nodo virtual en esas pruebas. No se terminó la integración ni se verificó navegación física de extremo a extremo o persistencia tras reiniciar.

Se conservan fuentes, pruebas y el candidato de instalación administrativa integrada de UI 0.2.0 y supervisor. El IPK por sí solo no aprovisiona un motor privilegiado. Las instrucciones históricas siguientes no son prueba de funcionamiento en la TV ni autorización para volver a instalarlo.

## Pruebas del archivo

El icono fuente se conserva como `../../docs/images/gamepad-mapper-icon.png`. Para reconstruir el directorio original, copia ese archivo a `app/icon.png` antes de ejecutar las herramientas; no se cambió la imagen.

Las suites de entrega/actualización conservadas dependen del registro `dist/delivery.json` y del IPK histórico 0.1.0, guardados fuera de este repositorio. Se excluyen deliberadamente los binarios y productos generados. En este archivo sin esos artefactos fallan dos casos de `tools/test_unified_delivery.py` y los seis de `tools/test_unified_upgrade.py` por archivo ausente; no se presenta la exportación como una suite completa en verde. No se modificó el código para ocultar esas dependencias.

## Diseño previsto

Usa un mando de juego para navegar por webOS en una LG. La app aparece en el Home como **Gamepad Mapper**. El perfil disponible en esta versión es el del **DualSense por Bluetooth**.

El mapeo empieza apagado. Al activarlo se aplica a todas las apps, incluso a las que instales después, salvo las que excluyas. Hotaru viene excluido para que siga leyendo el mando directamente.

El IPK contiene la interfaz de ajustes y su servicio de preferencias. Para convertir las pulsaciones en comandos de navegación hace falta ejecutar el componente de entrada por separado. La navegación de extremo a extremo aún no se ha comprobado en la LG.

Consulta [Instalación local y retirada](docs/installation.md) para verificar el paquete, instalar sus componentes o retirarlos.
