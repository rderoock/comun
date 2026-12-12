# Sala Común en un Mac

[English](MAC.md)

Sala funciona en una MacBook con macOS 14 o más nuevo. Lo mejor es Apple silicon (M1 o posterior): los modelos usan la GPU del Mac. Los Mac con Intel deberían correr español e inglés, más despacio y sin probar, pero no pueden correr los modelos Omnilingual (mixteco, o'odham y las demás lenguas).

Esta es una instalación nativa que por ahora solo se ha probado en la construcción automática de Mac en GitHub, todavía no en una reunión. Hasta que alguien haga una reunión real en un Mac, hay que tratarla como un prototipo.

## Instalar

Una vez, con internet, en Terminal:

```
xcode-select --install
git clone https://github.com/rderoock/comun && cd comun
scripts/install.sh            # con --omnilingual: mixteco, o'odham y más de 1,600 lenguas
```

El instalador usa [Homebrew](https://brew.sh) para cmake, ffmpeg y Python 3.12, compila whisper.cpp y llama.cpp con Metal y baja los modelos. Tarda un rato (los motores se compilan) y ocupa varios GB.

Si bajaste un zip en vez de clonar, macOS marca los archivos como bajados de internet y no abrirá `Sala.command`. Corre antes `xattr -dr com.apple.quarantine .` dentro de la carpeta.

## Hacer una reunión

Haz doble clic en `Sala.command`. Pide las reglas del grupo (o encuentra una memoria con una carpeta llamada `comun`), arranca Sala, abre la página de la persona facilitadora y muestra la dirección y el código para los teléfonos. Cierra la ventana de Terminal para terminar.

La primera vez, macOS pregunta si Terminal puede usar el micrófono y si Python puede aceptar conexiones entrantes. Di que sí a las dos, o los teléfonos y el micrófono no funcionarán.

## Wi-Fi para los teléfonos

Un Mac no puede estar en una red y ser a la vez el punto de acceso de esa red, como hace la memoria con Linux. Usa un router de viaje (sirve cualquiera barato) y no conectes nada a su puerto de internet.

1. Enciende el router y conecta el Mac a su Wi-Fi.
2. Arranca Sala. Muestra una dirección como `http://192.168.8.23:8001/`.
3. Los teléfonos se conectan al mismo Wi-Fi, abren esa dirección y escriben el código.

La reunión no necesita internet, y con el puerto de internet del router vacío nada puede salir. También sirve un router de una escuela u oficina que ya tenga internet, pero entonces cualquiera en esa red podría intentar abrir la dirección; deja el código de entrada activado.

Si los teléfonos no llegan a la dirección, revisa que el cortafuegos del Mac permita Python (Ajustes del Sistema, Red, Cortafuegos) y que el router no aísle a los dispositivos entre sí (el ajuste suele llamarse AP isolation).

## Diferencias con Linux

Las reuniones solo en memoria (cartas con `memory_only`) guardan sus datos en un disco de RAM de 256 MB que Sala crea y borra. Si no puede crearlo, usa una carpeta cifrada en los archivos temporales del sistema, que pueden llegar al disco. El comando doctor (`.venv/bin/python -m comun doctor`) dice si FileVault está activado; actívalo para cualquier reunión que importe.

Si Sala se cierra a la fuerza (se va la luz, `kill -9`), los motores de voz y de texto pueden seguir corriendo hasta que los cierres en el Monitor de Actividad. Linux los detiene junto con el programa; macOS no tiene algo equivalente.

Para otro micrófono usa `COMUN_MIC`, por ejemplo `COMUN_MIC=":1" ./Sala.command`. Para ver las entradas: `ffmpeg -f avfoundation -list_devices true -i ""`.
