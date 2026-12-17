// Little "?" circles. Tap one (or focus it and press Enter or Space) and a short note opens under the
// heading or label; tap again, press Escape, or tap anywhere else to close it. Phones have no hover,
// so nothing here depends on hovering.
(function () {
  // [how to find the heading or label, Spanish, English]. One or two plain sentences each.
  const by = (sel) => () => document.querySelector(sel);
  const field = (name) => () => {
    const el = document.querySelector(`#rules-form [name="${name}"]`);
    return el && el.closest("label");
  };
  const HELP = [
    [by("#join h2"),
      "Escribe el número que se ve en la pantalla de la sala. Sirve para que solo entre la gente que está aquí.",
      "Type the number shown on the room's screen. It keeps out anyone who is not here."],
    [by("#charter summary h2"),
      "Estas son las reglas que el grupo eligió: qué se guarda, por cuánto tiempo y quién puede verlo. El programa las cumple siempre.",
      "These are the rules the group chose: what is kept, for how long, and who can see it. The program always follows them."],
    [by("#amendment h2"),
      "Alguien propone cambiar una regla y todos votan. Apoyo: estoy de acuerdo. Me hago a un lado: no me convence, pero no lo detengo. Bloqueo: no estoy de acuerdo y quiero detenerlo.",
      "Someone proposes changing a rule and everyone votes. Support: I agree. Stand aside: I am not sure, but I will not stop it. Block: I disagree and want to stop it."],
    [by("#controls h2"),
      "Solo quien facilita usa estos botones. Empezar enciende los subtítulos. Terminar escribe un borrador del acta. Cerrar guarda el acta como dicen las reglas. Descartar borra todo sin guardar.",
      "Only the facilitator uses these buttons. Start turns on the captions. End writes a draft of the minutes. Close keeps the minutes the way the rules say. Discard deletes everything without keeping it."],
    [by("#controls .danger h3"),
      "Olvidar todo ahora borra la reunión de la memoria de la computadora y bloquea el programa. Para volver a usarlo hay que reiniciarlo. Úsenlo si hay peligro.",
      "Forget everything now wipes the meeting from the computer's memory and locks the program. It has to be restarted to use it again. Use it if there is danger."],
    [by("#models-pick h3"),
      "El modelo de voz es lo que convierte el audio en texto. El más exacto tarda más. Puede descargar otro cuando la computadora tenga internet y cambiar entre ellos antes de empezar la reunión.",
      "The speech model is what turns audio into text. The more accurate one is slower. You can download another when the computer has internet and switch between them before the meeting starts."],
    [by("#speaker-pick h3"),
      "Toque el nombre de quien habla. El programa no distingue las voces: usa el nombre que usted puso cuando termina cada frase. Se queda solo en la memoria de la computadora.",
      "Tap the name of whoever is speaking. The program cannot tell voices apart: it uses the name you chose when each sentence ends. It stays only in the computer's memory."],
    [by("#captions-card h2"),
      "Aquí se escribe lo que se dice, con su traducción. Los botones A− y A+ cambian el tamaño de la letra. Todo se hace en esta computadora; nada se manda a internet.",
      "What is said appears here in writing, with its translation. The A− and A+ buttons change the size of the letters. It all happens on this computer; nothing is sent to the internet."],
    [by("#review h2"),
      "El programa escribió un borrador del acta. Léanlo y voten si está bien. Si algo está mal, usen «Corregir el acta»; después se vota otra vez.",
      "The program wrote a draft of the minutes. Read it and vote on whether it is right. If something is wrong, use \"Correct the minutes\"; then the group votes again."],
    [by("#receipt h2"),
      "Un resumen de lo que se guardó y de lo que se borró, según las reglas del grupo. Sirve para comprobar que se cumplieron.",
      "A summary of what was kept and what was deleted, under the group's rules. It lets everyone check that the rules were followed."],
    [by("#ask h2"),
      "Escriban una pregunta sobre las actas ya aprobadas. El programa busca en ellas y responde con lo que dicen. Puede equivocarse: revisen la fecha que cita.",
      "Write a question about minutes the group already approved. The program searches them and answers with what they say. It can be wrong: check the date it quotes."],
    [by("#workshop h2"),
      "Un lugar para traducir, escribir en palabras sencillas, resumir o redactar una carta. Todo se hace en esta computadora. El programa puede equivocarse: lean el resultado antes de usarlo.",
      "A place to translate, write in plain words, summarize, or draft a letter. It all happens on this computer. The program can be wrong: read the result before using it."],
    [by("#samples h2"),
      "Grabaciones cortas con lo que se dijo, para probar qué tan bien entiende el programa la lengua del grupo. Solo se guardan si la persona que habla está de acuerdo.",
      "Short recordings with what was said, to test how well the program understands the group's language. They are kept only if the person speaking agrees."],
    [by("#group-models h3"),
      "Modelos de voz hechos con las muestras del grupo. Antes de usar uno, el grupo vota.",
      "Speech models made from the group's samples. Before one is used, the group votes."],
    [by("#group-addons h3"),
      "Un complemento enseña al programa a traducir mejor la lengua del grupo. Primero hablantes comparan sus traducciones con las del programa sin complemento. Después el grupo vota si lo usa.",
      "An add-on teaches the program to translate the group's language better. First speakers compare its translations with the program's without it. Then the group votes on whether to use it."],
    [by("#package h2"),
      "Un archivo cifrado con lo que el grupo dejó llevar a Morral, para que una persona trabaje sola y sin internet. Se abre con una clave que se muestra aquí.",
      "An encrypted file with what the group allowed to go to Morral, so one person can work alone and offline. It opens with a key shown here."],
    [by("#rules-editor summary h2"),
      "Para cambiar una regla, llenen esto y propónganlo. Nada cambia hasta que el grupo vote.",
      "To change a rule, fill this in and propose it. Nothing changes until the group votes."],
    [field("keep_audio"), "Si se guarda la grabación de las voces. «no» es lo más privado.",
      "Whether the recording of the voices is kept. \"no\" is the most private."],
    [field("keep_transcript"), "Si se guarda todo lo que se dijo, palabra por palabra.",
      "Whether everything that was said is kept, word for word."],
    [field("keep_minutes"), "Si se guarda el acta, que es el resumen que el grupo aprobó.",
      "Whether the minutes, the summary the group approved, are kept."],
    [field("retention_days"), "Cuántos días se guarda el acta. Después se borra sola.",
      "How many days the minutes are kept. After that they delete themselves."],
    [field("decision"), "Cómo aprueba el grupo un acta: por consenso (nadie bloquea) o por mayoría.",
      "How the group approves minutes: by consensus (no one blocks) or by majority."],
    [field("export"), "Quién puede sacar una copia del acta.", "Who can take a copy of the minutes."],
    [field("ask_records"), "Quién puede hacer preguntas a las actas guardadas.",
      "Who can ask questions of the saved minutes."],
    [field("amendments"), "Cómo se aprueba un cambio de reglas: por consenso o por mayoría.",
      "How a change of rules is approved: by consensus or by majority."],
    [field("workshop"), "Quién puede usar el taller para traducir y redactar.",
      "Who can use the workshop to translate and draft."],
    [field("samples"), "Si se pueden guardar grabaciones cortas para probar la lengua del grupo.",
      "Whether short recordings can be kept to test the group's language."],
    [field("translations"), "Si una persona puede dejar una traducción junto a su grabación, con su permiso, para enseñar al programa.",
      "Whether a person can leave a translation with their recording, with their consent, to teach the program."],
    [field("training"), "Si las muestras con permiso se pueden usar para entrenar un modelo propio del grupo.",
      "Whether samples given with consent can be used to train a model of the group's own."],
    [field("carry"), "Qué puede llevarse cada persona a su propio Morral: nada, las palabras, o también las actas.",
      "What each person may take to their own Morral: nothing, the words, or the minutes too."],
    [field("words"), "Palabras propias del grupo, como nombres y términos, para que los subtítulos las escriban bien.",
      "The group's own words, such as names and terms, so the captions spell them correctly."],
  ];

  let open = null;                                   // { button, note }
  let counter = 0;

  function closeNote(returnFocus) {
    if (!open) return;
    open.button.setAttribute("aria-expanded", "false");
    open.note.remove();
    if (returnFocus) open.button.focus();
    open = null;
  }

  function fill(note, es, en) {
    const first = document.documentElement.lang === "en";
    const main = document.createElement("span");
    const other = document.createElement("span");
    main.textContent = first ? en : es;
    other.textContent = first ? es : en;
    other.className = "en";
    note.append(main, " ", other);
  }

  function attach(host, es, en) {
    const id = `help-${++counter}`;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "help";
    button.textContent = "?";
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", id);
    const name = (host.firstChild && host.firstChild.textContent || host.textContent).trim().slice(0, 50);
    button.setAttribute("aria-label", `Ayuda / Help: ${name}`);
    button.addEventListener("click", (ev) => {
      ev.preventDefault();                           // inside a label or a summary, do not toggle them
      ev.stopPropagation();
      if (open && open.button === button) return closeNote(false);
      closeNote(false);
      const note = document.createElement("p");
      note.id = id;
      note.className = "help-note";
      note.setAttribute("role", "note");
      fill(note, es, en);
      anchor.after(note);
      button.setAttribute("aria-expanded", "true");
      open = { button, note };
    });
    // A button inside a clickable heading (a <summary>) would be nested, so it goes on its own line below.
    let anchor = host;
    const summary = host.closest("summary");
    if (summary) {
      anchor = document.createElement("p");
      anchor.className = "help-line";
      const label = document.createElement("span");
      const first = document.documentElement.lang === "en";
      label.textContent = first ? "What is this?" : "¿Qué es esto?";
      const en = document.createElement("span");
      en.className = "en";
      en.textContent = first ? "¿Qué es esto?" : "What is this?";
      anchor.append(button, label, " ", en);
      summary.after(anchor);
    } else {
      host.append(button);                           // last, so the English half of a heading still swaps cleanly
    }
  }

  function start() {
    for (const [find, es, en] of HELP) {
      const host = find();
      if (host && !host.dataset.helped) { host.dataset.helped = "1"; attach(host, es, en); }
    }
  }

  document.addEventListener("click", (ev) => {
    if (open && !open.note.contains(ev.target)) closeNote(false);
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && open) closeNote(true);
  });
  window.comunHelp = { count: () => document.querySelectorAll("button.help").length };
  start();
})();
