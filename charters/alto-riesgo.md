---
# Sala Común charter / Carta del grupo
# The software reads the settings below and enforces them.
# El programa lee estos ajustes y los hace cumplir.

group: "Asamblea / Assembly"

# Language people speak in the meeting, and the language of the second caption line.
# Idioma que se habla en la reunión, y el idioma de la segunda línea de subtítulos.
source_language: es
target_language: en
# Other languages a meeting can be in; the facilitator picks before starting. / Otros idiomas posibles.
languages: []

audio:
  keep: false          # true = save a recording of the meeting / guardar una grabación

transcript:
  keep: false          # true = save the full word-for-word captions / guardar los subtítulos completos

minutes:
  keep: false           # true = save the approved minutes / guardar el acta aprobada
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
export: nobody

# Who can ask questions about saved minutes: anyone | facilitator | nobody
# Quién puede hacer preguntas sobre las actas guardadas.
records:
  ask: nobody

# true = encrypt everything saved; the program asks for the group's passphrase at start.
# true = cifrar todo lo guardado; el programa pide la clave del grupo al iniciar.
storage:
  encrypt: false      # not needed: memory-only mode uses a key that never touches disk / no hace falta en modo memoria
  memory_only: true    # true = write nothing to disk / no escribir nada en el disco

# Security settings change only by editing this file at the computer, never from the page.
# Los ajustes de seguridad solo se cambian editando este archivo en la computadora.
# See THREAT-MODEL.md / Ver MODELO-DE-AMENAZAS.md
security:
  https: true                     # encrypt the connection to phones / cifrar la conexión con los teléfonos
  join_code: true                 # type the code shown in the room to join / escribir el código de la sala para entrar
  facilitator_from_phone: false   # false = control only from this computer / false = controlar solo desde esta computadora
  destroy_key: true               # allow destroying the key in an emergency / permitir destruir la clave en una emergencia
  auto_lock_minutes: 15           # forget the key after this many idle minutes; 0 = never / olvidar la clave tras estos minutos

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
# On this computer only: phones keep what is typed. / Solo en esta computadora.
workshop: facilitator

# Keep short voice samples, with consent, to test how well the model hears a language: true | false
# Guardar muestras cortas de voz, con permiso, para probar el modelo.
samples: false

# Samples may also train the group's own model, if the person recorded agrees: true | false
# Las muestras pueden entrenar un modelo propio del grupo, si la persona lo permite.
training: false
---

# Asamblea

Esta computadora no guarda nada. Los subtítulos existen solo mientras dura la reunión
y desaparecen al terminar. No hay grabación ni acta. Nada se escribe en el disco.
La reunión se controla solo desde esta computadora. Para entrar hay que escribir el código
que se ve en la pantalla de la sala. La conexión va cifrada.
Mejor aún: usen la pantalla de la sala y dejen los teléfonos fuera.

# Assembly

This computer keeps nothing. Captions exist only while the meeting lasts and disappear
when it ends. There is no recording and no minutes. Nothing is written to disk.
The meeting is controlled only from this computer. To join, you type the code shown on
the room's screen. The connection is encrypted.
Better still: use the room's screen and leave phones outside.
