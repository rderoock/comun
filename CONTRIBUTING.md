# Contributing / Cómo contribuir

Común is a set of tools: Sala (this repo), [Aprende](https://github.com/rderoock/aprende), [Morral](https://github.com/rderoock/morral) and, as an early prototype, Enseña ([Serambi](https://github.com/rderoock/serambi)).

**Who decides.** Today one maintainer, Roberto de Roock, decides what is merged. As partner sites start using Común, each site's facilitators will review changes that affect their charters, and a change that weakens a site's charter or consent rules needs that site's agreement. This file will change as that happens.

**How.** Open an issue first for anything larger than a fix. Every change needs passing tests (`python -m pytest tests/`) and plain docs in Spanish and English. Security problems go through GitHub's private reporting, never a public issue (see SECURITY.md).

**What we won't merge.** Telemetry, accounts, cloud services, or anything that sends a group's words off its own computers.

### Technical notes

- **Demo and tests.** `python -m comun --demo` uses stand-in models, deletes its folder on exit and shows a banner; `--mock` is the same without the banner, for tests. The pages are checked with axe-core in a real browser on every change (`tests/test_accessibility.py`); that does not replace watching people use them.
- **Running.** `comun up` starts the engines and Sala together; with `comun run` the engines are started by hand. `python -m comun doctor` checks a setup.
- **Speech models.** Only models listed in `scripts/models.txt` can be downloaded from the facilitator page, over https, checked against their SHA-256. Memory-only charters turn downloading off. The list needs `comun up`.
- **Speaker labels** live in memory only. Each caption carries the label in force when it ended.
- **Other languages.** Set `source_language` in the charter to the Omnilingual code (`python -m comun.omni_server --list odham` finds `ood_Latn`), usually with `target_language: none`. `names` sets the name the group uses for the language. `python -m comun.langtest` scores the speech model on the group's samples.
- **Charter rules for other tools.** `training` lets samples train a speech model in Aprende; `translations` lets samples carry a translation that can train a text add-on; `carry` sets what goes into the package for Morral. Sala loads add-ons switched off, uses them only for translation in the workshop, and only after five comparisons and a vote.
- **The stick.** At start it turns on a hotspot with a random name and password and opens the facilitator page; the person at the laptop cannot become administrator. "Back up to another drive" copies the group's folder, still encrypted. Building with Podman on Fedora or Bazzite should work in place of Docker but has not been tried. CI builds the stick on every change and boots it in a virtual machine with Secure Boot on.
- **Text models.** `scripts/politics.py` runs the political test: each model summarizes invented meetings and the script counts the facts that survive.

---

**Quién decide.** Hoy decide una persona, Roberto de Roock. Cuando los sitios aliados usen Común, sus facilitadoras revisarán los cambios que toquen sus cartas, y un cambio que debilite la carta o los permisos de un sitio necesita su acuerdo.

**Cómo.** Para algo más grande que un arreglo, abran primero un issue. Cada cambio debe pasar las pruebas y tener documentación sencilla en español e inglés. Los problemas de seguridad van por el aviso privado de GitHub (ver SECURITY.md).

**Qué no aceptamos.** Telemetría, cuentas, servicios en la nube, o cualquier cosa que saque las palabras de un grupo de sus propias computadoras.

### Notas técnicas

- **Demostración y pruebas.** `python -m comun --demo` usa modelos simulados, borra su carpeta al salir y muestra un letrero; `--mock` es lo mismo sin letrero, para las pruebas. Las páginas se revisan con axe-core en un navegador real en cada cambio (`tests/test_accessibility.py`); eso no reemplaza ver a la gente usarlas.
- **Arranque.** `comun up` inicia los motores y Sala juntos; con `comun run` los motores se inician a mano. `python -m comun doctor` revisa una instalación.
- **Modelos de voz.** Desde la página de facilitación solo se pueden bajar los modelos de `scripts/models.txt`, por https y comprobados con su SHA-256. Las cartas de solo memoria apagan la descarga. La lista necesita `comun up`.
- **Etiquetas de quién habla** viven solo en memoria. Cada subtítulo lleva la etiqueta vigente cuando terminó.
- **Otras lenguas.** En la carta, `source_language` lleva el código de Omnilingual (`python -m comun.omni_server --list odham` encuentra `ood_Latn`), casi siempre con `target_language: none`. `names` da el nombre que el grupo usa para la lengua. `python -m comun.langtest` mide el modelo de voz con las muestras del grupo.
- **Reglas de la carta para otras herramientas.** `training` deja que las muestras entrenen un modelo de voz en Aprende; `translations` deja que lleven una traducción que puede entrenar un complemento de texto; `carry` define qué va en el paquete para Morral. Sala carga los complementos apagados, los usa solo para traducir en el taller, y solo después de cinco comparaciones y una votación.
- **La memoria de arranque.** Al iniciar prende un punto de acceso Wi-Fi con nombre y contraseña al azar y abre la página de facilitación; quien está en la laptop no puede volverse administrador. «Copiar a otra memoria» copia la carpeta del grupo, todavía cifrada. Con Podman en Fedora o Bazzite debería funcionar en lugar de Docker, pero no se ha probado. CI construye la memoria en cada cambio y la arranca en una máquina virtual con Secure Boot.
- **Modelos de texto.** `scripts/politics.py` hace la prueba política: cada modelo resume reuniones inventadas y el programa cuenta los hechos que sobreviven.
