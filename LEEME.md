# Sala Común

[English](README.md)

¿Es la primera vez? Empiecen con el [inicio rápido](EMPIEZA-AQUI.md) de una página. Incluye una forma de probar Sala sin comandos.

Sala Común lleva una reunión en una laptop que es del grupo. Los teléfonos de la sala se conectan al Wi-Fi de la laptop y ven subtítulos en vivo, en español con inglés debajo. Al final, la laptop escribe un borrador del acta en los dos idiomas y el grupo lo vota. Los modelos de voz y de lenguaje corren en la laptop, sin internet.

Las reglas del grupo están en `charter.md`: qué se guarda, por cuánto tiempo, cómo se aprueba el acta y quién puede sacar una copia. El programa las hace cumplir, muestra un recibo después de cada reunión y deja que el grupo cambie sus reglas votando.

Sala Común es la primera herramienta de Común: inteligencia artificial en manos de la comunidad, en aparatos que la gente ya tiene. La segunda, [Aprende Común](https://github.com/rderoock/aprende), entrena un modelo de voz propio del grupo con las muestras que guarda. La tercera, [Morral Común](https://github.com/rderoock/morral), es un asistente sin internet para una persona, en una segunda memoria USB para Tails.

## Probarlo

```
git clone https://github.com/rderoock/comun
cd comun
python3 -m venv .venv-demo && . .venv-demo/bin/activate
pip install -r requirements.txt
python -m comun --demo
```

El modo de demostración reproduce una reunión de padres inventada con modelos simulados, no guarda nada (su carpeta se borra al terminar) y pone un letrero en cada pantalla que lo dice. Sirve para mostrar cómo funciona. Abran los dos enlaces que imprime: uno para facilitar y otro como participante. Cada parte de la página tiene un círculo con «?»: tóquenlo (o pulsen Enter) para ver una nota corta en palabras sencillas; vuelvan a tocarlo o pulsen Escape para cerrarla. `--mock` es lo mismo sin el letrero, para las pruebas.

Las páginas se revisan con axe-core en un navegador real en cada cambio (`tests/test_accessibility.py`). Eso encuentra etiquetas que faltan, poco contraste y trampas de teclado. No reemplaza ver a la gente usarlas.

## Instalarlo

Una vez, con internet:

```
scripts/install.sh            # --omnilingual agrega el mixteco, el o'odham y más de 1,600 lenguas
```

En Fedora se instala dentro de un contenedor distrobox; en Ubuntu 24.04, directamente; en un Mac usa Homebrew y Metal (ver [MAC-es.md](MAC-es.md), todavía un prototipo).

El modelo de texto predeterminado es Qwen3 4B, de Alibaba, que evita temas delicados para el gobierno chino. `--text-model=ministral-3-3b` (Mistral), `olmo-3-7b` (Ai2, con sus datos de entrenamiento publicados) o `qwen3-4b-abliterated` (Qwen sin sus negativas) instalan otro. `scripts/politics.py` prueba si un modelo conserva lo que se dijo en reuniones sobre defensa del territorio, violencia policial, migración y más.

Después, sin internet:

```
.venv/bin/python -m comun up --charter charter.md
```

[SETUP-fedora.md](SETUP-fedora.md) explica el punto de acceso Wi-Fi y una primera reunión (en inglés).

## Una memoria que arranca cualquier laptop

`live/build.sh` hace una memoria USB que arranca una laptop que el grupo ya tiene, con Windows o no, directo en Sala, sin tocar su disco. Sala guarda la carta y las actas en la memoria USB del propio grupo, en una carpeta llamada `comun`, y la primera vez ofrece prepararla; «Copiar a otra memoria» la copia a una segunda memoria, cifrada igual. Sin esa memoria, nada se guarda al apagar. Al arrancar enciende un Wi-Fi con nombre y contraseña al azar, los muestra y abre la página de facilitación. Quien usa la laptop no puede volverse administrador.

Se hace en cualquier computadora con Linux, Docker e internet, y luego se graba `live/out/sala-comun.iso` en una memoria de 8 GB o más con balenaEtcher, Rufus (modo DD) o dd:

```
docker run --rm --privileged -v "$PWD":/src -w /src debian:trixie live/build.sh --models
```

La laptop necesita 8 GB de RAM y un procesador de 2013 en adelante, más o menos (AVX2). Se arranca desde la memoria con el menú de arranque, muchas veces F12, F9 o Esc al encender; el arranque seguro (Secure Boot) puede quedarse activado. Para un sitio en Estados Unidos, `--lang=en` deja el escritorio y el teclado en inglés (Sala siempre está en los dos idiomas), y `--timezone=America/Phoenix` sirve para Arizona. Cada vez que la memoria cambia, CI la hace y la arranca en una máquina virtual con arranque seguro. Todavía no se ha probado en una laptop real.

Las MacBook con chip de Apple no pueden arrancar la memoria, y en general las Chromebook tampoco. Está planeada una instalación nativa para macOS, pero no existe todavía: los motores corren bien en chips de Apple, un router de viaje pequeño haría la red Wi-Fi, y Sala grabaría con ffmpeg en vez de los programas de Linux que usa ahora. Falta comprobar si las herramientas de voz de Omnilingual se instalan en macOS.

## Otras lenguas

Con `--omnilingual`, Sala subtitula cualquiera de las más de 1,600 lenguas que cubren los modelos Omnilingual de Meta. En la carta, `source_language` lleva el código de la lengua (`python -m comun.omni_server --list mixtec` busca los del mixteco) y, para la mayoría de estas lenguas, `target_language: none`, porque el modelo de texto no las traduce. `names` le da a una lengua el nombre que usa el grupo. Antes de confiar en los subtítulos, conviene grabar unas muestras y correr la prueba de lengua de Sala; después, Aprende puede entrenar un modelo propio del grupo. Algunas lenguas no están cubiertas, entre ellas el navajo y el hopi.

## Qué más hace

- Guarda una lista de palabras propias del grupo (nombres, lugares, su lengua) para los subtítulos y la traducción.
- Un taller fuera de las reuniones: traducir, decir una carta en palabras sencillas, escribir una carta, resumir, o preguntar en una conversación seguida (los últimos doce turnos se quedan en la página, nada se guarda). Al recargar la página sigue en la sala; al cerrar la pestaña, no.
- Modelos de voz: en «Modelo de voz» quien facilita puede descargar el modelo Whisper más grande y exacto cuando la computadora tenga internet, y cambiar entre los modelos instalados antes de una reunión (el grande es más lento, unos 10 segundos por frase en una laptop sin tarjeta gráfica). Solo se pueden bajar los modelos de `scripts/models.txt`, por https y verificados con su huella. Las cartas de solo memoria apagan las descargas. Requiere `comun up`; con `comun run` los modelos se arrancan a mano y la lista no aparece.
- Quién habla: Sala no reconoce voces. Quien facilita lleva una lista corta de nombres o letras y toca a quien habla (o las teclas 1 a 9); cada subtítulo lleva la etiqueta vigente cuando terminó, y el acta y la transcripción guardada la usan. La lista vive solo en la memoria.
- Responde preguntas sobre las actas guardadas, con las fechas de las reuniones.
- La facilitación elige el idioma de cada reunión entre los que lista la carta, y puede grabar muestras cortas, con permiso, para medir qué tan bien escucha el modelo una lengua.
- Con la regla `training` de la carta y el permiso de cada persona, las muestras pueden entrenar un modelo propio del grupo con Aprende Común, en otra computadora, durante la noche. El grupo vota si lo usa.
- Mixteco, triqui, zapoteco y otras lenguas de Oaxaca con los modelos Omnilingual de Meta. Cada comunidad mide primero qué tan bien funcionan con sus propias grabaciones (`python -m comun.langtest`).
- Pares de traducción: con la regla `translations` de la carta, una muestra puede llevar su traducción al español o al inglés, y la persona decide si el par puede enseñar al modelo de texto. Al traducir, el taller le muestra al modelo las traducciones del propio grupo de oraciones parecidas. Aprende puede entrenar con los pares un complemento de traducción (desde 20 pares; vea su LEEME). Sala lo carga apagado. Quienes hablan la lengua comparan, frase por frase, las traducciones del modelo con y sin el complemento, y solo entonces el grupo puede votar usarlo, solo para traducir en el taller. Un complemento de unas decenas de frases aprende las palabras y la forma de decir del grupo, no la lengua; la comparación es la manera de saber qué aprendió.
- Un paquete para Morral: si la regla `carry` de la carta lo permite, la facilitación hace un archivo cifrado con las palabras del grupo, las actas aprobadas o los modelos de voz, para que cada quien lo abra en Morral en su propio Tails. Morral borra cada acta en la fecha que fijó la carta. El grupo vota `carry` como cualquier otra regla.

## Seguridad

La carta puede pedir un código para entrar, cifrar la conexión y lo guardado, trabajar solo en la memoria y permitir botones de emergencia que borran la reunión o destruyen la clave. No se anota quién se conecta. Lean [MODELO-DE-AMENAZAS.md](MODELO-DE-AMENAZAS.md) antes de usarlo donde hay personas en riesgo. No ha tenido una auditoría.

## Estado

Prototipo temprano. Las pruebas (`python -m pytest tests/`) corren en cada cambio con modelos simulados; una tarea en GitHub corre una reunión con los modelos reales cuando se pide. [Agregar aquí las reuniones reales.]

AGPL-3.0-or-later (ver LICENSE). Usa whisper.cpp y llama.cpp (MIT), Qwen3 (Apache 2.0), Omnilingual ASR de Meta (Apache 2.0) y la letra Atkinson Hyperlegible Next (SIL Open Font License, en `comun/static`).
