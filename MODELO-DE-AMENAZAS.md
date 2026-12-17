# Modelo de amenazas

[English](THREAT-MODEL.md)

Para grupos cuyas palabras no están seguras en servidores de empresas, entre ellos personas organizadoras que enfrentan vigilancia o violencia. Ningún programa protege a nadie de un Estado decidido. Común mantiene las palabras del grupo fuera de servidores ajenos, reduce lo que hay para llevarse y hace cumplir las reglas del grupo sobre sus datos. No ha tenido una auditoría.

## De quién protege

| Quién | ¿Protege? |
| --- | --- |
| Empresas de IA y de nube, vendedores de datos | Sí. Nada sale de la laptop. Sin cuentas, sin estadísticas. |
| Órdenes judiciales o pedidos del gobierno a una empresa | Sí. Ninguna empresa tiene una copia. |
| Quien se lleva la laptop o la USB apagada | Sí, con `encrypt: true` (AES-256-GCM, clave hecha con la frase del grupo). En modo solo memoria no hay nada que llevarse. |
| Quien obliga a alguien a dar la clave | En parte. Si la carta lo permite, la facilitación puede destruir la clave antes. Puede contar como destruir pruebas; decídanlo antes con una abogada o abogado. |
| Alguien en el Wi-Fi | Sí, con código para entrar, `https: true` y control solo desde la laptop. |
| Quien se lleva la laptop encendida | En parte. "Olvidar todo ahora" y el bloqueo automático borran la reunión y la clave de la memoria. Un laboratorio podría recuperar rastros. |
| Programas espía en teléfonos (Pegasus se ha usado en México) | No. Un teléfono infectado escucha la reunión de todas formas. Es el riesgo más grande. |
| Una persona participante que filtra | No. |
| Quien busca dónde es la reunión | No. El nombre del Wi-Fi se ve de cerca. En el riesgo más alto, usen la pantalla de la sala y nada de Wi-Fi. |

## Ajustes para alto riesgo

Empiecen con `charters/alto-riesgo.md`: solo memoria, nada se guarda, conexión cifrada, código para entrar, control solo desde la laptop, destruir la clave permitido, bloqueo tras 15 minutos, taller solo en la laptop.

## Además del programa

- Teléfonos fuera del cuarto, con la pantalla de la sala (`/screen`) en un proyector. Si hacen falta teléfonos: GrapheneOS en un Pixel si se puede, actualizados, en modo avión solo con Wi-Fi, en una pestaña privada.
- Una laptop que no se usa para nada más, con el disco cifrado y sin swap, en manos de alguien de confianza.
- Una frase larga de palabras al azar, memorizada. Decidan antes quién la sabe y qué pasa si detienen a alguien que la sabe.
- Cargos, no nombres, en reuniones de alto riesgo. La voz también identifica.
- Signal con mensajes temporales fuera de las reuniones.
- Ayuda: Línea de Ayuda en Seguridad Digital de Access Now (24 horas, en español), Front Line Defenders, SocialTIC, R3D, Artículo 19 México y Centroamérica. La guía Seguridad Holística de Tactical Tech ayuda a un grupo a valorar sus propios riesgos.

## Lo que falta

- Todavía no hay auditoría independiente.
- La laptop usa un Linux común, o la memoria de Sala, que es Debian sin el blindaje de Tails.
- Python y los modelos pueden dejar texto en la memoria hasta que se reutiliza.
- «Descargar» en la lista de modelos de voz hace que esta computadora se conecte a internet, solo a las direcciones fijas de Hugging Face de `scripts/models.txt`. No se envía nada de la reunión, pero la conexión muestra que la computadora usa Sala. Las cartas de solo memoria la apagan; antes de una reunión de alto riesgo, descarguen antes y en un lugar seguro.
- Los archivos borrados en memorias flash se pueden recuperar. Lo que protege lo guardado es el cifrado.
- Todavía no se ha publicado una versión firmada; `scripts/sign-release.sh` está listo para la primera. El instalador revisa los modelos contra huellas SHA-256 fijas.
- Un paquete para Morral sale de la sala. La clave protege el archivo, pero cuando alguien lo abre en su propio dispositivo el grupo confía en esa persona. Morral borra cada acta en su fecha, pero cualquiera puede copiarla antes. El ajuste `carry` empieza en `nothing`.
- Los teléfonos avisan sobre el certificado de la laptop, y la gente necesita práctica para comparar la huella con la pantalla de la sala.
- La lista de palabras del grupo no está cifrada y todos la ven. No pongan nombres de personas en riesgo.
- Los pares de traducción son lo que alguien dijo y lo que quiere decir. Se cifran con las muestras, solo van al modelo de esta computadora y se borran con la muestra.
- Un complemento de traducción se entrena con esos pares en la computadora que corre Aprende, que los ve en memoria mientras entrena. En la unidad está cifrado y solo se descifra en memoria al iniciar Sala. No puede olvidar un par: si alguien retira uno, Sala marca el complemento y no deja que el grupo vote por él. Guarda patrones de la lengua del grupo; si va en un paquete para Morral, es tan delicado como aquello con lo que se entrenó.
- Las muestras de idioma son grabaciones de voz. Se cifran con `encrypt: true`, y la carta de alto riesgo las apaga.
- Entrenar un modelo del grupo (Aprende) significa que la computadora que entrena ve las muestras descifradas en su memoria durante una noche. Usen una de confianza, con el swap apagado; una comprometida podría copiarlas. El modelo que escribe se puede comparar con su informe en Sala, pero no revisar qué aprendió.
- La página guarda la clave de quien facilita o el código de entrada en el almacenamiento de sesión de la pestaña, para que recargar no deje afuera a nadie. Desaparece al cerrar la pestaña, pero quien use esa pestaña abierta puede actuar como esa persona. Cierren la pestaña en un aparato compartido. La conversación del taller vive solo en la página y se envía de nuevo a la laptop con cada pregunta.
- Las etiquetas de quién habla son lo que escribió quien facilita. Salen en los subtítulos, en el acta y en la transcripción guardada, y la lista queda en memoria hasta que se detenga el programa o se use «Olvidar todo ahora». Usen letras, no nombres, donde nombrar a alguien sea un riesgo.
- Los teclados y el portapapeles del teléfono pueden guardar el texto del taller. Para algo delicado, usen el taller en la laptop.
- Los modelos de voz para lenguas indígenas pueden equivocarse con mucha seguridad. Cada comunidad los prueba primero.

## Cómo reportar un problema

Reporten problemas en privado por GitHub (pestaña Security, "Report a vulnerability"), no en un issue público.
