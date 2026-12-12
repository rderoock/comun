---
# Sala Común charter / Carta del grupo
# The software reads the settings below and enforces them.
# El programa lee estos ajustes y los hace cumplir.

group: "Archivo de la lengua / Language archive"

# Language people speak in the meeting, and the language of the second caption line.
# Idioma que se habla en la reunión, y el idioma de la segunda línea de subtítulos.
source_language: es
target_language: en
# Other languages a meeting can be in; the facilitator picks before starting. / Otros idiomas posibles.
languages: []

audio:
  keep: true          # true = save a recording of the meeting / guardar una grabación

transcript:
  keep: true          # true = save the full word-for-word captions / guardar los subtítulos completos

minutes:
  keep: true           # true = save the approved minutes / guardar el acta aprobada
  retention_days: 3650   # delete saved minutes after this many days / borrar el acta después de estos días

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
  ask: anyone

# true = encrypt everything saved; the program asks for the group's passphrase at start.
# true = cifrar todo lo guardado; el programa pide la clave del grupo al iniciar.
storage:
  encrypt: true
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

# What members may carry to their own devices, in an encrypted package for Morral:
# nothing | words | minutes (words and approved minutes) | speech (words, speech models and translation add-ons) | all
# Qué se puede llevar a dispositivos personales, en un paquete cifrado para Morral.
carry: words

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
training: true

# Samples may carry a translation into Spanish or English. With the person's consent, the pairs teach the
# text model the group's language (as examples, and to train an add-on): true | false
# Las muestras pueden llevar una traducción; con permiso, los pares enseñan la lengua del grupo al modelo de texto.
translations: true

# The group's own speech models, trained by Aprende and chosen by vote: {jmx_Latn: 20261211-031500-ab12}
# Modelos de voz propios del grupo, entrenados con Aprende y elegidos por votación.
speech_models: {}

# Translation add-ons for the text model, trained by Aprende and chosen by vote.
# Complementos de traducción para el modelo de texto, entrenados con Aprende y elegidos por votación.
text_addons: {}
---

# Archivo de la lengua

Este archivo guarda grabaciones y conversaciones en nuestra lengua, para nuestra comunidad.
Todo se guarda cifrado con la clave del grupo, hasta diez años. Nada sale de esta computadora.
Cualquier participante puede hacer preguntas sobre lo guardado, aquí, en la sala.
Las reglas solo cambian por consenso.

# Language archive

This archive keeps recordings and conversations in our language, for our community.
Everything is saved encrypted with the group's passphrase, for up to ten years. Nothing leaves this computer.
Any participant can ask questions about what is saved, here, in the room.
The rules change only by consensus.
