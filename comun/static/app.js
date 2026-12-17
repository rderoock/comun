// Sala Común: one page for participants and the facilitator.
(() => {
  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  let key = params.get("key") || "";
  // Strip the key from the URL and history. This tab keeps it (and a join code) only until the tab
  // closes, so reloading the page does not send the person back to the start.
  if (key) history.replaceState(null, "", location.pathname);
  const remember = (name, value) => {
    try { value ? sessionStorage.setItem(name, value) : sessionStorage.removeItem(name); } catch (_) { /* private mode */ }
  };
  const recall = (name) => { try { return sessionStorage.getItem(name) || ""; } catch (_) { return ""; } };
  if (key) remember("sala-key", key); else key = recall("sala-key");
  const isScreen = location.pathname === "/screen";
  if (isScreen) document.body.classList.add("screen");
  let code = recall("sala-code");
  let waitingForCode = false;
  let role = "participant";
  let myVote = null;
  let myAmendVote = null;
  let state = null;
  let socket = null;
  let lastStatus = null;
  let lastVersion = null;
  let formDirty = false;

  const STATUS = {
    idle: ["Sin empezar", "Not started"],
    live: ["En vivo", "Live"],
    drafting: ["Escribiendo el acta", "Drafting minutes"],
    reviewing: ["Votación", "Voting"],
    closed: ["Cerrada", "Closed"],
  };

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // Minimal Markdown: headings, bold, italics, lists.
  function md(text) {
    const out = [];
    let inList = false;
    for (const raw of String(text).split("\n")) {
      let line = esc(raw.trim());
      line = line.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/(^|\s)_(.+?)_(?=\s|$)/g, "$1<em>$2</em>");
      if (/^[-*] /.test(line)) {
        if (!inList) { out.push("<ul>"); inList = true; }
        out.push(`<li>${line.slice(2)}</li>`);
        continue;
      }
      if (inList) { out.push("</ul>"); inList = false; }
      if (/^#{1,4} /.test(line)) out.push(`<h3>${line.replace(/^#+ /, "")}</h3>`);
      else if (line) out.push(`<p>${line}</p>`);
    }
    if (inList) out.push("</ul>");
    return out.join("");
  }

  $("notice").onclick = () => $("notice").classList.add("hidden");

  function notice(es, en) {
    const box = $("notice");
    box.textContent = en ? `${es} / ${en}` : es;
    box.classList.remove("hidden");
    clearTimeout(box._t);
    box._t = setTimeout(() => box.classList.add("hidden"), 6000);
  }

  function addCaption(src, tgt, who) {
    const div = document.createElement("div");
    div.className = "cap";
    div.innerHTML = (who ? `<div class="who">${esc(who)}</div>` : "") +
      `<div class="src">${esc(src)}</div><div class="tgt">${esc(tgt)}</div>`;
    const box = $("captions");
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    box.appendChild(div);
    // Cap DOM size on long meetings.
    while (box.childElementCount > 300) box.firstElementChild.remove();
    if (atBottom) box.scrollTop = box.scrollHeight;
    $("waiting").classList.add("hidden");
  }

  const tallyHTML = (t) =>
    `<span><b>${t.support}</b>Apoyo <span class="en">Support</span></span>` +
    `<span><b>${t.stand_aside}</b>Me hago a un lado <span class="en">Stand aside</span></span>` +
    `<span><b>${t.block}</b>Bloqueo <span class="en">Block</span></span>`;

  const when = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? iso : d.toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short" });
  };

  // 482913 -> 482 913
  const groupCode = (c) => String(c || "").replace(/^(\d{3})(\d{3})$/, "$1 $2");

  // Text size, per page load; not persisted.
  let textSize = 1;
  const setTextSize = (n) => {
    textSize = Math.max(0, Math.min(5, n));
    document.body.dataset.size = String(textSize);
    $("btn-smaller").disabled = textSize === 0;
    $("btn-larger").disabled = textSize === 5;
    $("captions").scrollTop = $("captions").scrollHeight;   // keep the newest line in view
  };

  const diffList = (diff) => diff.map((d) =>
    `<li><span class="old">${esc(d.old.es)} <span class="en">${esc(d.old.en)}</span></span>
         <span class="new">${esc(d.new.es)} <span class="en">${esc(d.new.en)}</span></span></li>`).join("");

  function renderReceipt(r) {
    if (!r) { $("receipt").classList.add("hidden"); return; }
    // es/en pairs
    const list = (pair) => pair.es.length
      ? `<ul class="pairs">${pair.es.map((t, i) => `<li>${esc(t)} <span class="en">${esc(pair.en[i] || "")}</span></li>`).join("")}</ul>`
      : "";
    const head = r.approved
      ? `<p class="ok">Aprobada. ${esc(r.reason.es)} <span class="en">Approved. ${esc(r.reason.en)}</span></p>`
      : `<p class="no">No se aprobó. ${esc(r.reason.es)} <span class="en">Not approved. ${esc(r.reason.en)}</span></p>`;
    let download = "";
    if (r.approved && (r.downloadable || role === "facilitator")) {
      const k = role === "facilitator" ? `?key=${encodeURIComponent(key)}` : `?code=${encodeURIComponent(code)}`;
      download = `<p><a href="/export/${encodeURIComponent(r.session_id)}${k}">Descargar el acta <span class="en">/ Download the minutes</span></a></p>`;
    }
    $("receipt-body").innerHTML = `${head}
      <p class="tally">${tallyHTML(r.votes)}</p>
      <p class="small">${esc(when(r.time))}<br>Carta <span class="en">/ Charter</span> ${esc(r.charter_version || "")}</p>
      ${role === "facilitator" && r.files && r.files.length ? `<p class="small">Archivos <span class="en">/ Files</span>: ${r.files.map(esc).join(", ")}</p>` : ""}
      <strong>Se guardó <span class="en">/ Saved</span></strong>${list(r.saved)}
      ${r.saved.es.length ? "" : "<p>Nada. <span class='en'>Nothing.</span></p>"}
      <strong>No se guardó <span class="en">/ Not saved</span></strong>${list(r.not_saved)}
      ${r.export.es ? `<p>${esc(r.export.es)} <span class="en">${esc(r.export.en)}</span></p>` : ""}${download}`;
    $("receipt").classList.remove("hidden");
  }

  function renderAmendment(s) {
    const a = s.amendment;
    $("amendment").classList.toggle("hidden", !a);
    if (!a) { myAmendVote = null; return; }
    $("amend-diff").innerHTML = diffList(a.diff);
    $("amend-tally").innerHTML = tallyHTML(a.tally);
    if (Object.values(a.tally).every((n) => n === 0)) myAmendVote = null;
    document.querySelectorAll("#amend-vote button").forEach((b) => b.classList.toggle("chosen", b.dataset.vote === myAmendVote));
    $("amend-controls").classList.toggle("hidden", role !== "facilitator");
  }

  function renderCharterNotice(n) {
    $("charter-notice").classList.toggle("hidden", !n);
    if (!n) return;
    const head = n.approved
      ? `<p class="ok">Las reglas cambiaron. ${esc(n.reason.es)} <span class="en">The rules changed. ${esc(n.reason.en)}</span></p>`
      : `<p class="no">Las reglas no cambiaron. ${esc(n.reason.es)} <span class="en">The rules did not change. ${esc(n.reason.en)}</span></p>`;
    $("charter-notice-body").innerHTML = `${head}<ul class="diff">${diffList(n.diff)}</ul>
      <p class="tally">${tallyHTML(n.tally)}</p>
      <p class="small">Carta <span class="en">/ Charter</span> ${esc(n.version)}</p>`;
  }

  function fillRulesForm(settings) {
    if (formDirty) return;
    const form = $("rules-form");
    for (const [name, value] of Object.entries(settings)) {
      const field = form.elements[name];
      if (field) field.value = Array.isArray(value) ? value.join("\n") : String(value);
    }
  }

  function showJoin(msg) {
    waitingForCode = true;
    document.querySelectorAll("body > section, body > details").forEach((el) => {
      if (el.id !== "join") el.classList.add("hidden");
    });
    $("join").classList.remove("hidden");
    $("join-msg").innerHTML = msg || "";
    $("join-input").focus();
  }

  // Meeting languages: the facilitator picks from the charter's list before starting.
  function fillSelect(select, options, value) {
    const html = options.map((o) => `<option value="${esc(o.code)}">${esc(o.es)} / ${esc(o.en)}</option>`).join("");
    if (select.dataset.html !== html) { select.innerHTML = html; select.dataset.html = html; }
    select.value = value;
  }

  // Who is speaking: the facilitator's labels, one tap to switch.
  let speakerNames = [];
  function renderSpeakers(sp) {
    $("speaker-pick").classList.toggle("hidden", role !== "facilitator" || !sp);
    if (!sp) return;
    speakerNames = sp.names;
    const box = $("speaker-buttons");
    const on = (name) => (sp.current === name ? "true" : "false");
    const html = `<button type="button" data-speaker="" aria-pressed="${on("")}">Nadie <span class="en">/ Nobody</span></button>` +
      sp.names.map((n, i) =>
        `<span class="speaker-item"><button type="button" data-speaker="${esc(n)}" aria-pressed="${on(n)}">${i < 9 ? `${i + 1} ` : ""}${esc(n)}</button>` +
        `<button type="button" class="quiet small-btn" data-remove="${esc(n)}" aria-label="Quitar ${esc(n)} / Remove ${esc(n)}">×</button></span>`).join("");
    if (box.dataset.html !== html) {
      const hadFocus = box.contains(document.activeElement) ? document.activeElement.dataset.speaker : null;
      box.innerHTML = html; box.dataset.html = html;
      if (hadFocus !== null && hadFocus !== undefined) {
        const again = [...box.querySelectorAll("[data-speaker]")].find((b) => b.dataset.speaker === hadFocus);
        if (again) again.focus();
      }
    }
  }

  // Speech models: download one while there is internet, switch between the ones on this computer.
  const MODEL_NAMES = { "whisper-small": ["Estándar", "Standard"], "whisper-turbo": ["Más exacto", "More accurate"] };
  function renderModels(sm) {
    const running = state && ["live", "drafting"].includes(state.status);
    $("models-pick").classList.toggle("hidden", role !== "facilitator" || !sm || running);
    if (!sm) return;
    const busy = !!sm.working;
    $("models-list").innerHTML = sm.models.map((m) => {
      const [es, en] = MODEL_NAMES[m.name] || [m.name, m.name];
      const mine = busy && sm.working.name === m.name;
      let action;
      if (m.active) action = `<span class="state">En uso <span class="en">/ In use</span></span>`;
      else if (mine && sm.working.what === "download")
        action = `<progress max="100" value="${sm.working.percent || 0}" aria-label="Descarga / Download"></progress>` +
          `<span class="state">${sm.working.percent || 0} %</span> <button type="button" class="quiet small-btn" data-model-cancel>Cancelar <span class="en">/ Cancel</span></button>`;
      else if (mine) action = `<span class="state">Cambiando de modelo; puede tardar un minuto… <span class="en">Switching; this can take a minute…</span></span>`;
      else if (m.installed) action = `<button type="button" class="small-btn" data-model-use="${esc(m.name)}" ${busy ? "disabled" : ""}>Usar <span class="en">/ Use</span></button>`;
      else action = `<button type="button" class="small-btn" data-model-get="${esc(m.name)}" ${busy || !sm.can_download ? "disabled" : ""}>Descargar, unos ${m.size_mb} MB <span class="en">/ Download, about ${m.size_mb} MB</span></button>`;
      return `<div class="model"><div class="about"><b>${esc(es)} <span class="en">/ ${esc(en)}</span></b>` +
        `${esc(m.es)} <span class="en">${esc(m.en)}</span></div><div>${action}</div></div>`;
    }).join("");
    const bits = [];
    if (sm.message) bits.push(`${esc(sm.message.es)} <span class="en">${esc(sm.message.en)}</span>`);
    if (!sm.can_download) bits.push(`${esc(sm.why_not.es)} <span class="en">${esc(sm.why_not.en)}</span>`);
    else if (sm.models.some((m) => !m.installed))
      bits.push(`Para descargar, la computadora necesita internet; después puede volver a quedar sin conexión. Nada de la reunión se envía. <span class="en">To download, the computer needs internet; afterwards it can go offline again. Nothing from the meeting is sent.</span>`);
    if (!sm.remembered) bits.push(`El cambio vale hasta que se apague el programa. <span class="en">The change lasts until the program stops.</span>`);
    $("models-note").innerHTML = bits.join(" ");
  }

  function renderLanguages(L, meetingRunning) {
    if (!L) return;
    const none = { code: "none", es: "sin traducción", en: "none" };
    fillSelect($("speech-lang"), L.speech_choices, L.speech.code);
    fillSelect($("caption-lang"), [none, ...L.caption_choices], L.captions ? L.captions.code : "none");
    const choice = L.speech_choices.length > 1 || L.caption_choices.length > 0;
    $("lang-pick").classList.toggle("hidden", role !== "facilitator" || meetingRunning || !choice);
    $("lang-now").innerHTML = L.captions
      ? `En ${esc(L.speech.es)}, con ${esc(L.captions.es)} debajo. <span class="en">In ${esc(L.speech.en)}, with ${esc(L.captions.en)} underneath.</span>`
      : `En ${esc(L.speech.es)}, sin traducción. <span class="en">In ${esc(L.speech.en)}, no translation.</span>`;
  }

  function render(s) {
    state = s;
    if (s.languages) setEnglishFirst(s.languages.speech.code === "en");
    $("join").classList.add("hidden");
    $("charter").classList.remove("hidden");
    $("locked").classList.toggle("hidden", !s.locked);
    $("demo-banner").classList.toggle("hidden", !s.demo);
    if (isScreen) {
      $("screen-code").classList.toggle("hidden", !s.join_code);
      $("screen-code-value").textContent = groupCode(s.join_code);
      $("screen-fp").textContent = s.fingerprint ? `Huella / Fingerprint: ${s.fingerprint}` : "";
    }
    $("group").textContent = s.charter.group;
    $("version").textContent = s.charter.version;
    $("rules").innerHTML = s.charter.rules
      .map((r) => `<li>${esc(r.es)} <span class="en">${esc(r.en)}</span></li>`).join("");
    if (s.charter.version !== lastVersion) { formDirty = false; lastVersion = s.charter.version; }

    // Rules open only before the meeting.
    if (s.status !== lastStatus) $("charter").open = s.status === "idle";
    lastStatus = s.status;
    document.body.dataset.status = s.status;
    $("charter-link").href = role === "facilitator" ? `/charter?key=${encodeURIComponent(key)}` : `/charter?code=${encodeURIComponent(code)}`;
    keepScreenOn(s.status === "live");
    // Minutes above captions during review.
    const reviewFirst = ["drafting", "reviewing"].includes(s.status);
    const capCard = $("captions-card"), review = $("review");
    if (reviewFirst && capCard.previousElementSibling !== review) capCard.before(review);
    if (!reviewFirst && capCard.nextElementSibling !== review) capCard.after(review);
    const st = STATUS[s.status] || [s.status, s.status];
    $("status").textContent = englishFirst ? `${st[1]} / ${st[0]}` : `${st[0]} / ${st[1]}`;
    $("status").classList.toggle("live", s.status === "live");
    $("connected").textContent = `${englishFirst ? "Connected / Conectados" : "Conectados / Connected"}: ${s.connected}`;

    $("captions").innerHTML = "";
    s.captions.forEach((c) => addCaption(c.src, c.tgt, c.who));
    renderSpeakers(s.speakers);
    $("waiting").classList.toggle("hidden", s.captions.length > 0 || s.status !== "idle");
    $("captions-card").classList.toggle("hidden", s.status === "closed" || (s.status === "idle" && (s.amendment || s.charter_notice)));

    const reviewing = s.status === "reviewing" || s.status === "drafting";
    $("review").classList.toggle("hidden", !reviewing);
    $("drafting").classList.toggle("hidden", s.status !== "drafting");
    $("minutes").innerHTML = s.status === "reviewing" ? md(s.minutes) : "";
    $("vote").classList.toggle("hidden", s.status !== "reviewing");
    if (s.status !== "reviewing") myVote = null;
    if (Object.values(s.tally).every((n) => n === 0)) myVote = null;   // votes reset after an edit
    document.querySelectorAll("#vote button").forEach((b) => b.classList.toggle("chosen", b.dataset.vote === myVote));
    $("tally").innerHTML = tallyHTML(s.tally);

    const meetingRunning = ["live", "drafting", "reviewing"].includes(s.status);
    renderLanguages(s.languages, meetingRunning);
    renderModels(s.speech_models);
    const showSamples = role === "facilitator" && !meetingRunning && s.samples && !s.locked;
    if (showSamples && s.languages) fillSelect($("sample-lang"), s.languages.speech_choices, $("sample-lang").value || s.languages.speech.code);
    if (showSamples && $("samples").classList.contains("hidden")) refreshSamples();
    $("train-line").classList.toggle("hidden", !s.training);
    $("translation-lines").classList.toggle("hidden", !s.translations);
    $("teach-line").classList.toggle("hidden", !s.translations);
    $("samples").classList.toggle("hidden", !showSamples);
    const mayAsk = s.can_ask === "anyone" || (s.can_ask === "facilitator" && role === "facilitator");
    $("ask").classList.toggle("hidden", !mayAsk || meetingRunning || s.saved_count === 0);
    const mayWorkshop = s.can_workshop === "anyone" || (s.can_workshop === "facilitator" && role === "facilitator");
    $("workshop").classList.toggle("hidden", !mayWorkshop || meetingRunning || s.locked || isScreen);
    workshopLanguages(s.addons || []);
    $("package").classList.toggle("hidden", role !== "facilitator" || !s.carry || s.carry === "nothing"
      || meetingRunning || s.locked || isScreen);

    if (role === "facilitator") {
      $("controls").classList.remove("hidden");
      $("btn-start").disabled = meetingRunning || !!s.amendment;
      $("btn-stop").disabled = s.status !== "live";
      $("btn-finalize").disabled = s.status !== "reviewing";
      $("btn-discard").disabled = !meetingRunning;
      $("editor").classList.toggle("hidden", s.status !== "reviewing");
      if (s.status === "reviewing" && document.activeElement !== $("minutes-text")) $("minutes-text").value = s.minutes;
      $("rules-editor").classList.toggle("hidden", meetingRunning || !!s.amendment || s.locked);
      fillRulesForm(s.settings);
      $("code-line").classList.toggle("hidden", !s.join_code);
      $("join-code").textContent = groupCode(s.join_code);
      $("fp-line").classList.toggle("hidden", !s.fingerprint);
      $("fp-line").textContent = s.fingerprint ? `Huella del certificado / Certificate fingerprint: ${s.fingerprint}` : "";
      $("btn-destroy").classList.toggle("hidden", !s.can_destroy);
      $("btn-start").disabled = $("btn-start").disabled || s.locked;
    }
    renderAmendment(s);
    renderCharterNotice(s.charter_notice);
    renderReceipt(s.status === "closed" ? s.receipt : null);
  }

  function showAnswer(m) {
    const box = $("ask-answer");
    if (!m.ok) { box.innerHTML = `<p class="no">${esc(m.es)} <span class="en">${esc(m.en)}</span></p>`; return; }
    const sources = m.sources.length ? `<p class="small">Actas consultadas / Minutes consulted: ${m.sources.map(esc).join(", ")}</p>` : "";
    box.innerHTML = `<div class="answer"><p><strong>${esc(m.question)}</strong></p><p>${esc(m.text)}</p>${sources}</div>`;
  }

  // Wake lock while live (https only).
  let wakeLock = null;
  async function keepScreenOn(on) {
    try {
      if (on && !wakeLock && navigator.wakeLock && document.visibilityState === "visible") {
        wakeLock = await navigator.wakeLock.request("screen");
        wakeLock.addEventListener("release", () => { wakeLock = null; });
      } else if (!on && wakeLock) {
        await wakeLock.release();
        wakeLock = null;
      }
    } catch (_) { wakeLock = null; }
  }
  document.addEventListener("visibilitychange", () => keepScreenOn(state && state.status === "live"));

  // Language samples (facilitator): record or upload, type what was said, score the speech model.
  let recorder = null;
  let recorded = null;
  const api = (path) => `${path}${path.includes("?") ? "&" : "?"}key=${encodeURIComponent(key)}`;

  $("btn-package").onclick = async () => {
    const out = $("package-result");
    $("btn-package").disabled = true;
    out.textContent = "Cifrando… / Encrypting…";
    const r = await fetch(api("/api/package"), { method: "POST" });
    $("btn-package").disabled = false;
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { out.textContent = d.detail || `Error ${r.status}`; return; }
    const what = [d.words ? "palabras / words" : "", d.documents ? `${d.documents} actas / minutes` : "",
      d.speech ? `${d.speech} modelos de voz / speech models` : "",
      d.addons ? `${d.addons} complementos de traducción / translation add-ons` : ""].filter(Boolean).join(", ") || "solo la carta / only the charter";
    out.innerHTML = `<p>Clave <span class="en">/ Passphrase</span>: <b class="passphrase">${esc(d.passphrase)}</b></p>
      <p class="small">${esc(what)}. ${Math.ceil(d.size / 1e6)} MB.</p>
      <div class="buttons"><a class="button" href="${api(`/package/${encodeURIComponent(d.name)}`)}" download>Descargar <span class="en">/ Download</span> ${esc(d.name)}</a></div>`;
  };

  async function refreshSamples() {
    const r = await fetch(api("/api/samples"));
    if (!r.ok) return;
    const lang = $("sample-lang").value;
    const n = (await r.json()).filter((x) => x.language === lang).length;
    $("sample-count").innerHTML = `Muestras en este idioma: ${n}. <span class="en">Samples in this language: ${n}.</span>`;
    $("btn-test-samples").disabled = n === 0;
    refreshModels();
    refreshAddons();
  }

  async function refreshAddons() {
    const r = await fetch(api("/api/addons"));
    if (!r.ok) return;
    const d = await r.json();
    const lang = $("sample-lang").value;
    const mine = d.addons.filter((m) => m.language === lang);
    $("group-addons").classList.toggle("hidden", !mine.length);
    const chosen = d.chosen[lang];
    $("addon-list").innerHTML = mine.map((m) => {
      const day = esc((m.created || m.id).slice(0, 10));
      const n = Object.values(m.rated).reduce((a, b) => a + b, 0);
      const t = m.rated;
      const said = n
        ? `<br>${n} frases comparadas: complemento mejor ${t.addon || 0}, modelo base mejor ${t.base || 0}, igual ${t.same || 0}, ninguna sirve ${t.neither || 0}.
           <span class="en">${n} sentences compared: add-on better ${t.addon || 0}, base better ${t.base || 0}, same ${t.same || 0}, neither ${t.neither || 0}.</span>`
        : "";
      const score = m.after != null
        ? `Parecido a sus traducciones, en frases apartadas: ${m.before} → ${m.after} de 100 (automático y aproximado).
           <span class="en">Likeness to your translations, on held-out sentences: ${m.before} → ${m.after} of 100 (automatic, rough).</span>`
        : "";
      const gone = m.withdrawn
        ? `<br><strong>Se entrenó con ${m.withdrawn} par(es) que ya se borraron. No puede olvidarlos: hay que entrenar otro sin ellos.</strong>
           <span class="en">Trained on ${m.withdrawn} pair(s) since deleted. It can't forget them; train another without them.</span>`
        : "";
      let action = "";
      if (!d.loaded.includes(m.id)) {
        action = `<span class="small">No está cargado: es para otro modelo de texto, o se agregó después de iniciar Sala. <span class="en">Not loaded: it is for another text model, or was added after Sala started.</span></span>`;
      } else {
        action = `<button class="quiet small-btn" data-compare="${esc(m.id)}">Comparar con el modelo base <span class="en">/ Compare with the base model</span></button> `;
        if (m.id === chosen) {
          action += `<strong>En uso <span class="en">/ In use</span></strong>
            <button class="quiet small-btn" data-addon="">Proponer dejar de usarlo <span class="en">/ Propose stopping</span></button>`;
        } else if (!m.withdrawn) {
          action += n >= d.need
            ? `<button class="quiet small-btn" data-addon="${esc(m.id)}">Proponer usarlo <span class="en">/ Propose using it</span></button>`
            : `<span class="small">Comparen ${d.need - n} frases más para poder proponerlo. <span class="en">Compare ${d.need - n} more sentences to propose it.</span></span>`;
        }
      }
      return `<div class="result"><b>${day}</b> · ${m.pairs} pares <span class="en">/ pairs</span>, ${m.held_out} apartados <span class="en">/ held out</span>
        <br>${score}${said}${gone}<br>${action}</div>`;
    }).join("");
    $("addon-list").dataset.chosen = JSON.stringify(d.chosen);
  }

  async function nextTrial(lang, id) {
    const box = $("addon-trial");
    box.classList.remove("hidden");
    box.innerHTML = `<p class="small">Traduciendo con los dos… <span class="en">Translating both ways…</span></p>`;
    const r = await fetch(api(`/api/addons/${lang}/${id}/next`), { method: "POST" });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { box.innerHTML = `<p>${esc(d.detail || r.status)}</p>`; return; }
    if (d.done) {
      box.innerHTML = `<p>Ya compararon todas las frases apartadas. <span class="en">All the held-out sentences are compared.</span></p>`;
      refreshAddons();
      return;
    }
    box.dataset.token = d.token;
    box.dataset.lang = lang;
    box.dataset.id = id;
    box.innerHTML = `<p class="small">Frase ${d.rated + 1}; quedan ${d.left}. Traducir a ${esc(d.target.es)}. <span class="en">Sentence ${d.rated + 1}; ${d.left} left. Translate into ${esc(d.target.en)}.</span></p>
      <p><b>${esc(d.source)}</b></p>
      <p class="small">Como lo tradujo el grupo <span class="en">/ As the group translated it</span>: ${esc(d.reference)}</p>
      <div class="result"><b>A</b> ${esc(d.a) || "…"}</div>
      <div class="result"><b>B</b> ${esc(d.b) || "…"}</div>
      <div class="buttons">
        <button class="quiet small-btn" data-verdict="a">A es mejor <span class="en">/ A is better</span></button>
        <button class="quiet small-btn" data-verdict="b">B es mejor <span class="en">/ B is better</span></button>
        <button class="quiet small-btn" data-verdict="same">Igual de buenas <span class="en">/ Equally good</span></button>
        <button class="quiet small-btn" data-verdict="neither">Ninguna sirve <span class="en">/ Neither works</span></button>
      </div>`;
  }

  async function refreshModels() {
    const r = await fetch(api("/api/models"));
    if (!r.ok) return;
    const d = await r.json();
    const lang = $("sample-lang").value;
    const mine = d.models.filter((m) => m.language === lang);
    $("group-models").classList.toggle("hidden", !mine.length);
    const chosen = d.chosen[lang];
    $("model-list").innerHTML = mine.map((m) => {
      const day = esc((m.created || m.id).slice(0, 10));
      const scores = `${m.before}% → ${m.after}%`;
      const gone = m.withdrawn
        ? `<br><strong>Se entrenó con ${m.withdrawn} muestra(s) que ya se borraron. No puede olvidarlas: hay que entrenar
           otro sin ellas.</strong> <span class="en">Trained on ${m.withdrawn} sample(s) since deleted. It can't forget them;
           train another without them.</span>`
        : "";
      const action = m.id === chosen
        ? `<strong>En uso <span class="en">/ In use</span></strong>
           <button class="quiet small-btn" data-model="">Proponer volver al de Meta <span class="en">/ Propose going back to Meta's</span></button>`
        : m.withdrawn ? ""
        : `<button class="quiet small-btn" data-model="${esc(m.id)}">Proponer usarlo <span class="en">/ Propose using it</span></button>`;
      return `<div class="result"><b>${esc(scores)}</b> ${day} · ${m.samples} muestras <span class="en">/ samples</span>,
        ${m.held_out} apartadas para calificar <span class="en">/ held out to score</span>${gone}<br>${action}</div>`;
    }).join("");
    $("model-list").dataset.chosen = JSON.stringify(d.chosen);
  }

  function useRecording(blob) {
    recorded = blob;
    $("sample-preview").src = URL.createObjectURL(blob);
    $("sample-preview").classList.remove("hidden");
  }

  async function failure(r) {
    const body = await r.json().catch(() => ({}));
    notice(String(body.detail || r.status), "");
  }

  // Workshop
  const WORKSHOP_VERB = {
    translate: ["Traducir", "Translate"], plain: ["Decirlo sencillo", "Put it plainly"],
    letter: ["Escribir la carta", "Write the letter"], summary: ["Resumir", "Summarize"], ask: ["Preguntar", "Ask"],
  };
  let workshopBusy = false;
  let chat = [];            // earlier turns of the conversation, kept only in this page
  let chatTurn = null;      // the turn being written: { ask, box }

  function workshopTask() {
    const task = $("workshop-task").value;
    showChatMode();
    const [es, en] = WORKSHOP_VERB[task];
    $("btn-workshop").innerHTML = `${es} <span class="en">/ ${en}</span>`;
    $("workshop-target").classList.toggle("hidden", task !== "translate");
    $("workshop-source").classList.toggle("hidden", task !== "translate" || !workshopAddons.length);
  }

  let workshopAddons = [];
  function workshopLanguages(addons) {
    // Languages with a chosen add-on can be named as the text's language, or translated into.
    const key = JSON.stringify(addons);
    if (key === JSON.stringify(workshopAddons)) return;
    workshopAddons = addons;
    fillSelect($("workshop-source"), [{ code: "", es: "El texto está en: cualquiera", en: "text is in: any" },
      ...addons.map((a) => ({ code: a.code, es: `El texto está en ${a.es}`, en: `text is in ${a.en}` }))], "");
    $("workshop-target").querySelectorAll("[data-addon]").forEach((o) => o.remove());
    for (const a of addons) {
      const o = document.createElement("option");
      o.value = a.code; o.dataset.addon = "1"; o.textContent = `al ${a.es} / into ${a.en}`;
      $("workshop-target").append(o);
    }
    workshopTask();
  }

  function setWorkshopBusy(busy) {
    workshopBusy = busy;
    $("btn-workshop").disabled = busy;
    $("btn-workshop-stop").classList.toggle("hidden", !busy);
  }

  function workshopMessage(m) {
    const status = $("workshop-status");
    $("workshop-out").classList.remove("hidden");
    if (m.state === "waiting") {
      status.innerHTML = `Esperando turno: otra persona está usando el modelo. <span class="en">Waiting: someone else is using the model.</span>`;
    } else if (m.state === "start") {
      status.innerHTML = `Escribiendo en esta computadora… <span class="en">Writing on this computer…</span>`;
      $("workshop-result").value = "";
    } else if (m.state === "chunk") {
      if (chatTurn) {
        chatTurn.box.textContent += m.text;
        $("workshop-chat").scrollTop = $("workshop-chat").scrollHeight;
      } else {
        const out = $("workshop-result");
        out.value += m.text;
        out.scrollTop = out.scrollHeight;
      }
    } else if (m.state === "done") {
      if (chatTurn) {
        chat.push({ role: "user", content: chatTurn.ask }, { role: "assistant", content: chatTurn.box.textContent });
        chatTurn = null;
      }
      status.innerHTML = `Listo. No se guardó. <span class="en">Done. Not saved.</span>`;
      setWorkshopBusy(false);
    } else {   // refused or stopped
      if (chatTurn) {          // take the unfinished turn back, so the question can be sent again
        chatTurn.box.closest(".turn").previousElementSibling?.remove();
        chatTurn.box.closest(".turn").remove();
        $("workshop-text").value = chatTurn.ask;
        chatTurn = null;
      }
      status.innerHTML = `${esc(m.es)} <span class="en">${esc(m.en)}</span>`;
      setWorkshopBusy(false);
    }
  }

  function addTurn(me, text) {
    const turn = document.createElement("div");
    turn.className = `turn ${me ? "me" : "model"}`;
    turn.innerHTML = me ? `<span class="who">Usted <span class="en">/ You</span></span>`
                        : `<span class="who">Modelo <span class="en">/ Model</span></span>`;
    const box = document.createElement("span");
    box.textContent = text;
    turn.append(box);
    $("workshop-chat").append(turn);
    $("workshop-chat").scrollTop = $("workshop-chat").scrollHeight;
    return box;
  }

  function resetChat() {
    chat = [];
    chatTurn = null;
    $("workshop-chat").replaceChildren();
  }

  function showChatMode() {
    const ask = $("workshop-task").value === "ask";
    $("workshop-chat").classList.toggle("hidden", !ask);
    $("workshop-result").classList.toggle("hidden", ask);
  }

  function send(msg) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(msg));
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const q = new URLSearchParams();
    if (key) q.set("key", key);
    if (code) q.set("code", code);
    if (isScreen) q.set("view", "screen");
    waitingForCode = false;
    socket = new WebSocket(`${proto}://${location.host}/ws?${q.toString()}`);
    socket.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.type === "hello") {
        role = m.role;
        if (role === "participant" && code) remember("sala-code", code);
        document.body.classList.toggle("facilitator", role === "facilitator");
        if (location.pathname.startsWith("/facilitator") && role !== "facilitator") {
          notice("El enlace de facilitación no es válido.", "The facilitator link is not valid.");
        }
      } else if (m.type === "state") render(m);
      else if (m.type === "speech_models") renderModels(m.speech_models);
      else if (m.type === "caption") addCaption(m.src, m.tgt, m.who);
      else if (m.type === "tally") $("tally").innerHTML = tallyHTML(m.tally);
      else if (m.type === "amend_tally") $("amend-tally").innerHTML = tallyHTML(m.tally);
      else if (m.type === "answer") showAnswer(m);
      else if (m.type === "workshop") workshopMessage(m);
      else if (m.type === "notice") notice(m.es, m.en);
      else if (m.type === "need_code") {
        code = "";
        key = "";            // a key the room no longer accepts (the program was restarted)
        remember("sala-code", ""); remember("sala-key", "");
        showJoin(m.blocked
          ? "Demasiados intentos. Esperen unos minutos. <span class='en'>Too many tries. Wait a few minutes.</span>"
          : m.wrong ? "Ese código no es. <span class='en'>That code is not right.</span>" : "");
      } else if (m.type === "gone") {
        code = "";
        remember("sala-code", ""); remember("sala-key", "");
        notice(m.es, m.en);
      }
    };
    // Reconnect unless waiting for a join code.
    socket.onclose = () => {
      if (workshopBusy) workshopMessage({ state: "stopped", es: "Se cortó la conexión.", en: "The connection dropped." });
      if (!waitingForCode) setTimeout(connect, 1500);
    };
  }

  $("btn-start").onclick = () => send({ action: "start" });
  $("btn-stop").onclick = () => send({ action: "stop" });
  $("btn-finalize").onclick = () => send({ action: "finalize" });
  $("btn-discard").onclick = () => {
    if (confirm("¿Descartar todo? Nada se guardará. / Discard everything? Nothing will be saved.")) send({ action: "discard" });
  };
  $("btn-save-edit").onclick = () => send({ action: "edit", text: $("minutes-text").value });
  document.querySelectorAll("#vote button").forEach((b) => {
    b.onclick = () => { myVote = b.dataset.vote; send({ action: "vote", vote: myVote }); if (state) render(state); };
  });
  document.querySelectorAll("#amend-vote button").forEach((b) => {
    b.onclick = () => { myAmendVote = b.dataset.vote; send({ action: "amend_vote", vote: myAmendVote }); if (state) render(state); };
  });
  $("btn-amend-decide").onclick = () => send({ action: "decide_amendment" });
  $("btn-amend-withdraw").onclick = () => send({ action: "withdraw_amendment" });
  $("rules-form").addEventListener("input", () => { formDirty = true; });
  $("btn-propose").onclick = () => {
    const form = $("rules-form");
    const changes = {};
    for (const [name, value] of Object.entries(state.settings)) {
      const field = form.elements[name];
      if (!field) continue;
      let v = field.value;
      if (typeof value === "boolean") v = v === "true";
      if (typeof value === "number") v = parseInt(v, 10);
      if (Array.isArray(value)) {
        v = v.split("\n").map((t) => t.trim()).filter(Boolean);
        if (JSON.stringify(v) !== JSON.stringify(value)) changes[name] = v;
        continue;
      }
      if (v !== value) changes[name] = v;
    }
    if (!Object.keys(changes).length) { notice("No cambiaste ninguna regla.", "You did not change any rule."); return; }
    send({ action: "propose", changes });
    formDirty = false;
    $("rules-editor").open = false;
  };
  $("join-form").onsubmit = (ev) => {
    ev.preventDefault();
    code = $("join-input").value.replace(/\D/g, "");
    $("join-input").value = "";
    if (code) connect();
  };
  $("btn-new-code").onclick = () => send({ action: "new_code" });
  $("models-list").onclick = (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.dataset.modelGet) send({ action: "model_download", name: b.dataset.modelGet });
    else if (b.dataset.modelUse) send({ action: "model_use", name: b.dataset.modelUse });
    else if ("modelCancel" in b.dataset) send({ action: "model_cancel" });
  };
  $("speaker-buttons").onclick = (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.dataset.remove !== undefined) send({ action: "remove_speaker", name: b.dataset.remove });
    else if (b.dataset.speaker !== undefined) send({ action: "set_speaker", name: b.dataset.speaker });
  };
  $("speaker-form").onsubmit = (ev) => {
    ev.preventDefault();
    const name = $("speaker-input").value.trim();
    if (!name) return;
    send({ action: "set_speaker", name });
    $("speaker-input").value = "";
  };
  document.addEventListener("keydown", (ev) => {
    if (role !== "facilitator" || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName) || ev.target.isContentEditable) return;
    const n = Number(ev.key);
    if (n >= 1 && n <= 9 && speakerNames[n - 1]) send({ action: "set_speaker", name: speakerNames[n - 1] });
  });
  const pickLanguages = () => send({ action: "set_languages", speech: $("speech-lang").value, captions: $("caption-lang").value });
  $("speech-lang").onchange = pickLanguages;
  $("caption-lang").onchange = pickLanguages;
  $("btn-smaller").onclick = () => setTextSize(textSize - 1);
  $("btn-larger").onclick = () => setTextSize(textSize + 1);
  $("btn-forget").onclick = () => {
    if (confirm("¿Olvidar todo ahora? Se borra la reunión de la memoria, se olvida la clave y salen todos los teléfonos. / " +
                "Forget everything now? The meeting is erased from memory, the key is forgotten, and every phone is sent away.")) {
      remember("sala-code", ""); remember("sala-key", "");
      send({ action: "forget_now" });
    }
  };
  $("btn-destroy").onclick = () => {
    const typed = prompt("Esto borra todo lo guardado y destruye la clave. No se puede deshacer. Escriban DESTRUIR para confirmar. / " +
                         "This deletes everything saved and destroys the key. It cannot be undone. Type DESTROY to confirm.");
    if (typed) send({ action: "destroy_key", confirm: typed });
  };
  $("sample-lang").onchange = refreshSamples;
  $("sample-file").onchange = () => { if ($("sample-file").files[0]) useRecording($("sample-file").files[0]); };
  $("btn-record").onclick = async () => {
    if (recorder) { recorder.stop(); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = (e) => chunks.push(e.data);
      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        useRecording(new Blob(chunks, { type: recorder.mimeType }));
        recorder = null;
        $("btn-record").innerHTML = `Grabar otra vez <span class="en">/ Record again</span>`;
      };
      recorder.start();
      $("btn-record").innerHTML = `Detener <span class="en">/ Stop</span>`;
      setTimeout(() => { if (recorder) recorder.stop(); }, 40000);      // the speech model hears 40 s at most
    } catch (_) {
      notice("No se pudo usar el micrófono aquí. Usen un archivo.", "The microphone can't be used here. Use a file.");
    }
  };
  $("sample-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const text = $("sample-text").value.trim();
    if (!recorded || !text) return notice("Falta la grabación o el texto.", "The recording or the text is missing.");
    if (!$("sample-consent").checked) return notice("Hace falta el permiso de la persona grabada.", "The person recorded must agree.");
    const bytes = new Uint8Array(await recorded.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    const r = await fetch(api("/api/samples"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: $("sample-lang").value, text, consent: "yes", audio: btoa(binary),
                             train: state && state.training && $("sample-train").checked ? "yes" : "no",
                             translation: state && state.translations ? $("sample-translation").value.trim() : "",
                             translation_language: $("sample-tr-lang").value,
                             teach: state && state.translations && $("sample-teach").checked ? "yes" : "no" }),
    });
    if (!r.ok) return failure(r);
    recorded = null;
    $("sample-form").reset();
    $("sample-preview").classList.add("hidden");
    $("btn-record").innerHTML = `Grabar <span class="en">/ Record</span>`;
    notice("Muestra guardada.", "Sample saved.");
    refreshSamples();
  };
  $("btn-test-samples").onclick = async () => {
    $("notice").classList.add("hidden");
    const lang = $("sample-lang").value;
    $("sample-results").innerHTML = `<p class="small">Probando… <span class="en">Testing…</span></p>`;
    const r = await fetch(api(`/api/samples/test?language=${encodeURIComponent(lang)}`), { method: "POST" });
    if (!r.ok) { $("sample-results").innerHTML = ""; return failure(r); }
    const d = await r.json();
    const verdict = d.cer <= 10 ? ["Sirve para subtítulos.", "Good enough for captions."]
      : d.cer <= 30 ? ["Se entiende, con muchos errores.", "Readable, with many errors."]
      : ["Todavía no sirve para subtítulos.", "Not good enough for captions yet."];
    const which = d.group_model ? `Con el modelo propio del grupo. <span class="en">With the group's own model.</span> ` : "";
    $("sample-results").innerHTML =
      `<p class="small">${which}</p><p><strong>${d.cer}%</strong> de letras con error (${d.cer_plain}% sin acentos ni tonos). ${verdict[0]}
       <span class="en">${d.cer}% of letters wrong (${d.cer_plain}% ignoring accents and tones). ${verdict[1]}</span></p>` +
      d.samples.map((x) => `<div class="result"><b>${x.cer}%</b> ${esc(x.said)}
        <span class="heard">Oyó <span class="en">/ Heard</span>: ${esc(x.heard) || "…"}</span>
        <button class="quiet small-btn" data-delete="${esc(lang)}/${esc(x.id)}">Borrar <span class="en">/ Delete</span></button></div>`).join("");
  };
  $("model-list").onclick = (ev) => {
    const target = ev.target.closest("[data-model]");
    if (!target) return;
    const chosen = JSON.parse($("model-list").dataset.chosen || "{}");
    const lang = $("sample-lang").value;
    if (target.dataset.model) chosen[lang] = target.dataset.model;
    else delete chosen[lang];
    send({ action: "propose", changes: { speech_models: chosen } });
  };
  $("addon-list").onclick = (ev) => {
    const compare = ev.target.closest("[data-compare]");
    if (compare) return nextTrial($("sample-lang").value, compare.dataset.compare);
    const target = ev.target.closest("[data-addon]");
    if (!target) return;
    const chosen = JSON.parse($("addon-list").dataset.chosen || "{}");
    const lang = $("sample-lang").value;
    if (target.dataset.addon) chosen[lang] = target.dataset.addon;
    else delete chosen[lang];
    send({ action: "propose", changes: { text_addons: chosen } });
  };
  $("addon-trial").onclick = async (ev) => {
    const target = ev.target.closest("[data-verdict]");
    if (!target) return;
    const box = $("addon-trial");
    const { lang, id, token } = box.dataset;
    box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    const r = await fetch(api(`/api/addons/${lang}/${id}/rate`), {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ token, verdict: target.dataset.verdict }),
    });
    if (!r.ok) return failure(r);
    refreshAddons();
    nextTrial(lang, id);
  };
  $("sample-results").onclick = async (ev) => {
    const target = ev.target.closest("[data-delete]");
    if (!target) return;
    const r = await fetch(api(`/api/samples/${target.dataset.delete}`), { method: "DELETE" });
    if (!r.ok) return failure(r);
    target.closest(".result").remove();
    refreshSamples();
  };
  $("workshop-task").onchange = workshopTask;
  $("workshop-form").onsubmit = (ev) => {
    ev.preventDefault();
    const text = $("workshop-text").value.trim();
    if (!text || workshopBusy) return;
    setWorkshopBusy(true);
    $("workshop-out").classList.remove("hidden");
    $("workshop-status").innerHTML = `Enviando… <span class="en">Sending…</span>`;
    const task = $("workshop-task").value;
    const msg = { action: "workshop", task, target: $("workshop-target").value, source: $("workshop-source").value, text };
    if (task === "ask") {
      msg.history = chat;
      addTurn(true, text);
      chatTurn = { ask: text, box: addTurn(false, "") };
      $("workshop-text").value = "";
    }
    send(msg);
  };
  $("btn-workshop-stop").onclick = () => send({ action: "workshop_stop" });
  $("btn-workshop-clear").onclick = () => {
    if (workshopBusy) send({ action: "workshop_stop" });
    $("workshop-text").value = "";
    $("workshop-result").value = "";
    resetChat();
    $("workshop-out").classList.add("hidden");
  };
  $("btn-workshop-copy").onclick = async () => {
    const chatMode = $("workshop-task").value === "ask";
    const out = $("workshop-result");
    if (chatMode) out.value = chat.map((t) => `${t.role === "user" ? "Usted / You" : "Modelo / Model"}: ${t.content}`).join("\n\n");
    try {
      await navigator.clipboard.writeText(out.value);
    } catch (_) {          // without https, phones only allow copying a selection
      out.classList.remove("hidden");
      out.focus();
      out.select();
      document.execCommand("copy");
      showChatMode();
    }
    notice("Copiado.", "Copied.");
  };

  $("ask-form").onsubmit = (ev) => {
    ev.preventDefault();
    const q = $("ask-input").value.trim();
    if (!q) return;
    $("ask-answer").innerHTML = `<p class="small">Buscando en las actas… <span class="en">Searching the minutes…</span></p>`;
    send({ action: "ask", question: q });
  };

  // English first: when the meeting is held in English (or, before joining, the phone is set to
  // English), each "Spanish <span class=en>English</span>" pair is turned around.
  const INLINE = new Set(["B", "STRONG", "EM", "I", "CODE", "A", "KBD"]);
  let englishFirst = false;
  function swapPair(span) {
    if (span.dataset.swapped) return;
    const before = [];
    for (let n = span.previousSibling; n; n = n.previousSibling) {
      if (n.nodeType === 3 || (n.nodeType === 1 && INLINE.has(n.tagName))) before.unshift(n);
      else return;                                   // something else in front: leave it as is
    }
    if (!before.length || !before.some((n) => n.textContent.trim())) return;
    const slash = /^\s*\/\s*/.test(span.textContent);
    const first = span.firstChild;
    if (slash && first && first.nodeType === 3) first.textContent = first.textContent.replace(/^\s*\/\s*/, "");
    const english = [...span.childNodes];
    before.forEach((n) => span.appendChild(n));
    if (span.lastChild && span.lastChild.nodeType === 3) span.lastChild.textContent = span.lastChild.textContent.replace(/\s+$/, "");
    if (slash) span.insertBefore(document.createTextNode("/ "), span.firstChild);
    english.forEach((n) => span.parentNode.insertBefore(n, span));
    span.parentNode.insertBefore(document.createTextNode(" "), span);
    span.dataset.swapped = "1";
  }
  function swapParagraph(p) {
    if (p.dataset.swapped) return;
    const prev = p.previousElementSibling;
    if (prev && prev.tagName === "P" && !prev.classList.contains("en")) p.parentNode.insertBefore(p, prev);
    p.dataset.swapped = "1";
  }
  function leadWithEnglish(root) {
    if (!englishFirst || root.nodeType !== 1) return;
    const all = root.matches(".en") ? [root] : [];
    all.push(...root.querySelectorAll(".en"));
    all.forEach((el) => (el.tagName === "SPAN" ? swapPair(el) : el.tagName === "P" && swapParagraph(el)));
  }
  function setEnglishFirst(on) {
    if (!on || englishFirst) return;                 // turning back needs a reload
    englishFirst = true;
    document.documentElement.lang = "en";
    leadWithEnglish(document.body);
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach(leadWithEnglish)))
      .observe(document.body, { childList: true, subtree: true });
  }
  setEnglishFirst((navigator.language || "").toLowerCase().startsWith("en"));

  setTextSize(1);
  workshopTask();
  connect();
})();
