# Sala Común

[English](README.md)

Sala es una herramienta de [Común](https://rderoock.github.io/proyecto-comun/), que se centra en que las comunidades documenten su propia lengua.

Sala Común lleva la reunión de un grupo en una laptop que es del grupo, sin internet. Las personas en la sala se conectan desde sus teléfonos y ven subtítulos en vivo, en español con inglés debajo. Al final, la laptop escribe un borrador del acta en los dos idiomas y el grupo lo vota. Nada sale de la sala.

El grupo escribe sus reglas en una carta: qué se guarda, por cuánto tiempo, cómo se aprueba el acta y quién puede sacar una copia. Sala cumple esas reglas, muestra después de cada reunión un recibo de lo que se guardó, y deja que el grupo cambie las reglas votando.

**Prototipo temprano.** Solo se ha probado en el equipo de quien lo desarrolla (varias laptops, computadoras de escritorio y teléfonos), y ningún grupo lo ha usado todavía en una reunión real. Vean [qué se ha probado](#qué-se-ha-probado).

## Por dónde empezar

El [inicio rápido](EMPIEZA-AQUI.md), de una página, muestra cada forma de usar Sala:

- **Para verlo**, abran la demostración: una reunión inventada que no guarda nada. En una Mac basta con doble clic.
- **Para llevar una reunión sin comandos**, usen la memoria de Sala: una memoria USB que arranca una laptop que el grupo ya tiene directo en Sala, sin tocar su disco.
- **Para usarlo en una MacBook**, usen un router de viaje pequeño para el Wi-Fi ([MAC-es.md](MAC-es.md)).
- **Para usarlo en Linux**, vean [SETUP-fedora.md](SETUP-fedora.md) (en inglés).

## Qué hace

- Subtítulos en vivo en cada teléfono, y etiquetas de quién habla, que la persona facilitadora pone con un toque. Sala no reconoce voces.
- Un borrador del acta al final, que el grupo aprueba, y que se guarda o se borra según diga la carta.
- Un taller privado fuera de las reuniones: traducir, poner un texto en palabras sencillas, redactar una carta, resumir o hacer preguntas. No se guarda nada.
- Respuestas a preguntas sobre las actas guardadas del grupo, citando la reunión.
- Una lista de las palabras propias del grupo (nombres, lugares, términos en su lengua) para que los subtítulos y las traducciones las respeten.
- Con el permiso de cada persona, grabaciones cortas de la lengua del grupo, para medir qué tan bien la oye Sala y, con [Aprende Común](https://github.com/rderoock/aprende), entrenar un modelo que la oiga mejor.
- Un paquete cifrado con lo que la carta deja llevar a cada miembro (las palabras del grupo, las actas aprobadas) para [Morral Común](https://github.com/rderoock/morral).

## Lenguas

Los subtítulos funcionan en español e inglés. Con la instalación de lenguas ampliada, Sala puede subtitular más de 1,600 lenguas con los modelos Omnilingual de Meta, entre ellas mixteco, triqui, zapoteco y o'odham. No incluyen navajo ni hopi. Para la mayoría de esas lenguas hay subtítulos pero no traducción. Prueben los subtítulos con grabaciones del propio grupo antes de confiar en ellos.

Un grupo también puede enseñarle al modelo de texto sus propias traducciones, con frases que las personas autorizan compartir. Las personas hablantes comparan, frase por frase, las traducciones con y sin lo aprendido, y solo entonces el grupo puede votar si lo usa. Unas cuantas docenas de frases enseñan las palabras y el modo de decir del grupo, no la lengua.

## Qué modelo de texto

El modelo de texto predeterminado, Qwen3 4B de Alibaba, evita temas sensibles para el gobierno chino. Se pueden instalar otros en su lugar: Ministral 3 3B (Mistral), Olmo 3 7B (Ai2, que publica sus datos de entrenamiento) o un Qwen3 4B al que le quitaron las negativas. Sala trae una prueba de qué tan bien un modelo conserva lo dicho en reuniones sobre defensa del territorio, violencia policial, migración y temas parecidos. En esa prueba todos los modelos suavizaron u omitieron algo, así que traten el acta como un borrador que hay que revisar.

## Seguridad

La carta puede pedir un código para entrar, cifrar la conexión y los archivos guardados, guardar todo solo en memoria, y permitir botones de emergencia que borran una reunión o destruyen la llave. Nada registra quién se conectó. Sala no ha sido auditado. Antes de usarlo donde la gente corre riesgo, lean el [MODELO-DE-AMENAZAS.md](MODELO-DE-AMENAZAS.md). Reporten los problemas de seguridad en privado ([SECURITY.md](SECURITY.md)).

## Qué se ha probado

Probado en el equipo de quien lo desarrolla, sobre todo una laptop con Bazzite Linux y un teléfono Android:
- La demostración, en la laptop y en el teléfono.
- Dos reuniones de prueba con los modelos reales, con teléfonos conectados por el Wi-Fi de la casa. Los subtítulos llegaron unos 5 segundos tarde con el modelo de voz pequeño y unos 10 con el grande. Los dos se equivocan con ruido de fondo o con alguien lejos del micrófono.
- El taller, las etiquetas de quién habla y el cambio de modelo de voz.

Probado solo por las pruebas automáticas:
- La memoria sin modelos, arrancada en una máquina virtual con Secure Boot.
- Una reunión con los modelos reales, y la instalación de Mac en una Mac de GitHub.
- Las reglas de la carta, el guardado, el cifrado y el modelo de amenazas.

Sin probar todavía:
- La memoria en una laptop real, incluidas las laptops con Windows, que es para lo que existe.
- Los puntos de acceso Wi-Fi, y una reunión con más de unos cuantos teléfonos.
- Una Mac real, y Android con Termux.
- Aprende y Morral a tamaño real.
- Que alguien que no sea quien lo desarrolla lo instale o lleve una reunión.

Si prueban alguna de estas cosas, abran un issue y cuenten qué funcionó y qué no.

## Común

Sala es una de las herramientas de Común, inteligencia artificial en manos de la comunidad, en aparatos que la gente ya tiene: [Aprende](https://github.com/rderoock/aprende) entrena un modelo de voz propio del grupo, [Morral](https://github.com/rderoock/morral) es un asistente sin internet para una persona en Tails, y Enseña ([Serambi](https://github.com/rderoock/serambi), un prototipo) es para aprender una lengua con quienes la hablan. Sitio del proyecto: https://rderoock.github.io/proyecto-comun/

## Para quien lo instala

Instalen una vez, con internet:

```
scripts/install.sh              # --omnilingual agrega las 1,600+ lenguas; --better-speech agrega el modelo de voz grande
```

En Fedora se construye dentro de un contenedor distrobox, en Ubuntu 24.04 se instala directo y en una Mac usa Homebrew. `--text-model=ministral-3-3b`, `olmo-3-7b` o `qwen3-4b-abliterated` elige otro modelo de texto. Después, sin internet, para cada reunión:

```
.venv/bin/python -m comun up --charter charter.md
```

**La memoria de Sala.** Bajen la imagen de GitHub (Actions, luego `stick`, luego Run workflow con «models» marcado; de 30 a 40 minutos, unos 6 GB, disponible 14 días) o constrúyanla en Linux con Docker:

```
docker run --rm --privileged -v "$PWD":/src -w /src debian:trixie live/build.sh --models
```

Graben `live/out/sala-comun.iso` en una memoria de 8 GB o más con balenaEtcher o Rufus (modo DD). La laptop necesita 8 GB de RAM y un procesador de 2013 en adelante, más o menos; Secure Boot puede quedarse prendido. No arranca MacBooks con chip de Apple ni la mayoría de las Chromebooks. `--lang=en` da un escritorio en inglés y `--timezone=America/Phoenix` sirve para Arizona. Con la memoria, la carta y las actas del grupo viven en la memoria USB propia del grupo, cifradas; sin esa memoria, nada se guarda al apagar.

En `charters/` hay cartas para empezar. Las notas técnicas para quien programa están en [CONTRIBUTING.md](CONTRIBUTING.md).

AGPL-3.0-or-later (ver LICENSE). Usa whisper.cpp y llama.cpp (MIT), Qwen3 (Apache 2.0), Omnilingual ASR de Meta (Apache 2.0) y la tipografía Atkinson Hyperlegible Next (SIL Open Font License).
