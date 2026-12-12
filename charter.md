---
# Sala Común charter / Carta del grupo
# The software reads the settings below and enforces them.
# El programa lee estos ajustes y los hace cumplir.

group: "Reunión de ejemplo / Sample meeting"

# Language people speak in the meeting, and the language of the second caption line.
# Idioma que se habla en la reunión, y el idioma de la segunda línea de subtítulos.
source_language: es
target_language: en
# Other languages a meeting can be in; the facilitator picks before starting. / Otros idiomas posibles.
languages: [en]
# What the group calls its languages, in its own words: {ood_Latn: "O'odham ñi'okĭ"}
# Cómo nombra el grupo sus lenguas, con sus propias palabras.
names: {}

audio:
  keep: false          # true = save a recording of the meeting / guardar una grabación

transcript:
  keep: false          # true = save the full word-for-word captions / guardar los subtítulos completos

minutes:
  keep: true           # true = save the approved minutes / guardar el acta aprobada
  retention_days: 90   # delete saved minutes after this many days / borrar el acta después de estos días

# How the group approves the minutes before anything is saved.
# Cómo aprueba el grupo el acta antes de guardar algo.
#   consensus   = at least one "support" and no "block" / al menos un "apoyo" y ningún "bloqueo"
#   majority    = more than half of the votes are "support" / más de la mitad de los votos son "apoyo"
#   facilitator = the facilitator decides alone / la persona facilitadora decide sola
decision: consensus

# Who can take a copy of saved minutes off this computer.
# Quién puede sacar una copia del acta de esta computadora.
#   anyone | facilitator | nobody   /   cualquiera | facilitador | nadie
export: facilitator

# Who can ask questions about saved minutes: anyone | facilitator | nobody
# Quién puede hacer preguntas sobre las actas guardadas.
records:
  ask: facilitator

# true = encrypt everything saved; the program asks for the group's passphrase at start.
# true = cifrar todo lo guardado; el programa pide la clave del grupo al iniciar.
storage:
  encrypt: false
  memory_only: false   # true = write nothing to disk / no escribir nada en el disco

# Security settings change only by editing this file at the computer, never from the page.
# Los ajustes de seguridad solo se cambian editando este archivo en la computadora.
# See THREAT-MODEL.md / Ver MODELO-DE-AMENAZAS.md
security:
  https: false                    # encrypt the connection to phones / cifrar la conexión con los teléfonos
  join_code: true                 # type the code shown in the room to join / escribir el código de la sala para entrar
  facilitator_from_phone: true    # false = control only from this computer / false = controlar solo desde esta computadora
  destroy_key: false              # allow destroying the key in an emergency / permitir destruir la clave en una emergencia
  auto_lock_minutes: 0            # forget the key after this many idle minutes; 0 = never / olvidar la clave tras estos minutos

# How the group changes these rules from the meeting page: consensus | majority
# Cómo cambia el grupo estas reglas desde la página: consenso | mayoría
amendments: consensus

# Samples may carry a translation into Spanish or English. With the person's consent, the pairs teach the
# text model the group's language (as examples, and to train an add-on): true | false
# Las muestras pueden llevar una traducción; con permiso, los pares enseñan la lengua del grupo al modelo de texto.
translations: false

# What members may carry to their own devices, in an encrypted package for Morral:
# nothing | words | minutes (words and approved minutes) | speech (words, speech models and translation add-ons) | all
# Qué se puede llevar a dispositivos personales, en un paquete cifrado para Morral.
carry: nothing

# The group's own words, spelled this way in captions. 'asamblea = assembly' sets a translation.
# Not encrypted; everyone sees it. / Palabras propias del grupo. No está cifrada; todos la ven.
words: []

# Who can use the workshop (translate and write; nothing saved): anyone | facilitator | nobody
# Quién puede usar el taller (traducir y escribir; nada se guarda).
workshop: anyone

# Keep short voice samples, with consent, to test how well the model hears a language: true | false
# Guardar muestras cortas de voz, con permiso, para probar el modelo.
samples: true

# Samples may also train the group's own model, if the person recorded agrees: true | false
# Las muestras pueden entrenar un modelo propio del grupo, si la persona lo permite.
training: false
---

# Carta del grupo

Esta computadora es del grupo. Lo que se dice en la reunión no sale de este cuarto.
No se guarda ninguna grabación. Los subtítulos se borran al terminar la reunión.
El acta se guarda solo si el grupo la aprueba por consenso, y se borra a los 90 días.
Solo la persona facilitadora puede sacar una copia del acta.

El grupo puede cambiar estas reglas en cualquier reunión, desde la página, por consenso.
La versión anterior de la carta se guarda en data/charters/.

# Group charter

This computer belongs to the group. What is said in the meeting stays in this room.
No recording is kept. Captions are erased when the meeting ends.
Minutes are saved only if the group approves them by consensus, and are deleted after 90 days.
Only the facilitator can take a copy of the minutes.

The group can change these rules at any meeting, from the meeting page, by consensus.
The previous version of the charter is kept in data/charters/.
