# Sala Común: inicio rápido

[English](START-HERE.md)

Sala Común lleva una reunión en una sola laptop, sin internet. La gente se conecta desde sus teléfonos, ve subtítulos en vivo en español y en inglés, y al final el grupo vota el acta. Nada sale de la sala. Es un prototipo temprano. Solo se ha probado en la laptop con Linux y el teléfono Android de quien lo desarrolla, en reuniones de prueba, y ningún grupo lo ha usado en una reunión de verdad; pruébenlo primero con el grupo antes de depender de él. El LEEME dice qué se ha probado y qué no.

## Elijan cómo usarlo

| Quiero... | Usar | ¿Escribir comandos? | Tiempo |
|---|---|---|---|
| Verlo o mostrárselo a la gente | La demostración | Ninguno en una Mac. Unas líneas en otros equipos. | 5 minutos |
| Hacer una reunión de verdad sin comandos | La memoria USB de Sala | Ninguno para quien dirige la reunión. Alguien prepara la memoria una vez. | Con la memoria lista, 5 minutos para empezar |
| Hacer una reunión de verdad en una MacBook | `Sala.command` y un router de viaje | Una instalación, una vez, con internet. Después ninguno. | Instalación: cerca de una hora |
| Hacer una reunión de verdad en Linux | Terminal | Sí | Instalación: cerca de 30 minutos |

## 1. La demostración

Reproduce una reunión de padres inventada. No guarda nada y un letrero en cada pantalla dice que es una demostración.

**En una Mac:** descarguen esta carpeta (en GitHub: botón verde Code, Download ZIP, y abran el zip). Hagan doble clic en `Demo.command`. La primera vez, macOS puede decir que no puede abrir el archivo: den clic derecho al archivo, elijan Abrir y otra vez Abrir. La primera vez necesita internet por un minuto. Después, el navegador abre la demostración solo. Cierren la ventana de Terminal para detenerla.

**En Linux u otro equipo:** abran una terminal y escriban estas cinco líneas. Las dos primeras descargan la carpeta y entran en ella. Cada comando posterior debe correrse dentro de esa carpeta.

```
git clone https://github.com/rderoock/comun
cd comun
python3 -m venv .venv-demo && . .venv-demo/bin/activate
pip install -r requirements.txt
python -m comun --demo
```

La página imprime dos enlaces. Abran uno como facilitador y otro como participante. Cada parte de la página tiene un círculo con «?» que la explica con palabras sencillas.

## 2. La memoria USB de Sala (sin comandos en la reunión)

Una memoria USB de 8 GB o más arranca una laptop que el grupo ya tiene, con Windows o sin él, directo en Sala. No toca el disco de la laptop. Crea su propia red de Wi-Fi y muestra el nombre y la contraseña en la pantalla.

**Preparar la memoria** se hace una vez y es el único paso técnico. Alguien consigue el archivo, ya sea en GitHub (Actions, luego `stick`, luego Run workflow con «models» marcado; unos 30 a 40 minutos y una descarga de 6 GB) o generándolo en una computadora Linux con Docker (`live/build.sh`, vean el README), y lo escribe en la memoria con balenaEtcher o Rufus, que tienen botones y no piden comandos. La memoria todavía no se ha arrancado en una laptop real (CI solo ha arrancado una copia sin modelos en una máquina virtual), así que cuenten con resolver problemas la primera vez, y no arranca MacBooks con chip de Apple ni la mayoría de las Chromebooks.

**Hacer una reunión:**

1. Conecten la memoria a la laptop y préndanla. Al arrancar, pulsen la tecla del menú de arranque (casi siempre F12, F9 o Esc) y elijan la memoria.
2. Esperen unos minutos. Sala abre la página de facilitación y muestra el nombre del Wi-Fi, la contraseña, la dirección web y el código para los teléfonos.
3. Todos se conectan a ese Wi-Fi con su teléfono, abren la dirección y escriben el código.
4. Para guardar la carta y las actas entre reuniones, conecten la memoria USB propia del grupo. Sala ofrece prepararla la primera vez. Sin memoria, nada se guarda al apagar.

## 3. Una MacBook con un router de viaje

Una instalación, una vez, con internet. Descarguen la carpeta como arriba, abran Terminal (Aplicaciones, Utilidades), escriban `cd ` con un espacio, arrastren la carpeta a la ventana, pulsen Return y escriban:

```
scripts/install.sh
```

Tarda y descarga varios gigabytes. Después, sin comandos: doble clic en `Sala.command`. Pregunta qué reglas usar, arranca Sala y abre la página de facilitación.

En la reunión, una Mac no puede ser punto de acceso, así que usen un router de viaje pequeño sin nada conectado a su puerto de internet. Conecten la Mac al Wi-Fi del router, arranquen Sala y los teléfonos se conectan al mismo Wi-Fi. Si macOS pregunta si permitir el micrófono o las conexiones entrantes, digan que sí. Detalles: [MAC-es.md](MAC-es.md).

## 4. Linux

Vean [SETUP-fedora.md](SETUP-fedora.md). Esta ruta usa la terminal para instalar y para cada reunión.

## La reunión, paso a paso

1. **Preparen la sala.** Laptop conectada a la corriente, nada conectado a internet.
2. **Arranquen Sala** por una de las rutas de arriba y abran la página de facilitación. Mantengan ese enlace en privado.
3. **Los teléfonos se conectan** al Wi-Fi, abren la dirección y escriben el código. Un proyector o una segunda pantalla puede mostrar la página de la sala.
4. **Lean la carta en voz alta** (las reglas del grupo: qué se guarda, por cuánto tiempo, quién puede copiarlo) y pidan consentimiento. Paren si alguien se opone.
5. **Pulsen «Empezar» y hagan la reunión.** Los subtítulos aparecen en todos los teléfonos. Sala no distingue las voces y el micrófono es el de la laptop, así que pongan la laptop cerca de quien habla. Si quieren nombres en los subtítulos, quien facilita agrega nombres (o letras) en «Quién habla» y toca a quien tiene la palabra, o pulsa 1 a 9.
6. **Pulsen «Terminar y escribir el acta».** Sala escribe el acta en los dos idiomas. El grupo la lee y la vota.
7. **Lean el recibo** que muestra Sala: qué se guardó y qué no.
8. **Apaguen.** La memoria no guarda nada, salvo lo que la carta y una memoria del grupo permitan.

## Si algo sale mal

- **Los teléfonos no abren la dirección.** Revisen que estén en el mismo Wi-Fi que la laptop y no en sus datos móviles. En un router de viaje, apaguen la opción que suele llamarse aislamiento de clientes (AP isolation).
- **No hay subtítulos.** Revisen que el micrófono de la laptop esté permitido y sea el que quieren. En una Mac, macOS pregunta la primera vez.
- **Idioma equivocado.** Quien facilita elige el idioma de la reunión antes de empezar.
- **La memoria no arranca la laptop.** Prueben otra tecla de arranque y revisen que no sea una Chromebook ni una Mac con chip de Apple.
- **Cualquier otra cosa.** Abran un «issue» en GitHub, o usen la revisión desde una terminal: `.venv/bin/python -m comun doctor`.

## Palabras

- **Carta:** las reglas escritas del grupo sobre lo que Sala puede hacer. El grupo vota para cambiarla.
- **Facilitador o facilitadora:** quien dirige la reunión. Solo esa persona ve la página de control.
- **Recibo:** una lista sencilla, impresa después de cada reunión, de lo que se guardó y lo que no.

Antes de usar Sala donde haya personas en riesgo, lean [MODELO-DE-AMENAZAS.md](MODELO-DE-AMENAZAS.md). No ha sido auditado.
