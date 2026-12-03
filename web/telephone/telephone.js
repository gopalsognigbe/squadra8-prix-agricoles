/**
 * Page /telephone — faux opérateur iPhone (relais signé côté serveur).
 * Pas de CDN, pas de jeton Twilio dans le navigateur.
 */
(function () {
  "use strict";

  // --- réglages démo (modifiables) ---
  const NUMERO_SERVICE = "Service prix agricoles";
  const FROM = "+22990000000";
  const TO = "+22961000000";
  const MAX_TOURS = 40;
  // ~0,05 s de silence PCM 44,1 kHz (mieux toléré par Safari iOS qu'un WAV vide).
  const SILENCE_WAV =
    "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQQAAAAAAA==";

  const $ = (id) => document.getElementById(id);
  const etatEl = $("etat");
  const chronoEl = $("chrono");
  const affichage = $("affichage");
  const alerteEl = $("alerte");
  const journal = $("journal");
  const panneau = $("panneau");
  const voile = $("voile");
  const btnAppeler = $("appeler");
  const btnRaccrocher = $("raccrocher");
  const btnEffacer = $("effacer");
  const aideNumero = $("aide-numero");
  const libelleNumero = $("libelle-numero");
  const actionsEl = document.querySelector(".actions");
  const bandeauCode = $("bandeau-code");
  const inputCode = $("code-demo");

  const etat = {
    enAppel: false,
    callSid: null,
    audio: null,
    audioCtx: null,
    audioPret: false,
    sourceCourante: null,
    tours: 0,
    requeteEnCours: false,
    toucheEnAttente: null,
    bufferMontant: "",
    modeMontant: false,
    gatherCourant: null,
    timerGather: null,
    chronoDebut: null,
    chronoId: null,
    premierAppel: true,
    arreterLecture: null,
    sonCoupe: false,
  };

  function setEtat(msg) {
    etatEl.textContent = msg;
  }

  function setAlerte(msg) {
    if (!msg) {
      alerteEl.classList.remove("visible");
      alerteEl.textContent = "";
      return;
    }
    alerteEl.textContent = msg;
    alerteEl.classList.add("visible");
  }

  function vibrer() {
    try {
      if (navigator.vibrate) navigator.vibrate(12);
    } catch (_) { /* ignore */ }
  }

  function codeDemo() {
    return (inputCode && inputCode.value ? inputCode.value : sessionStorage.getItem("demo_tel_code") || "").trim();
  }

  function mémoriserCode() {
    if (inputCode && inputCode.value) sessionStorage.setItem("demo_tel_code", inputCode.value.trim());
  }

  function hex32() {
    const buf = new Uint8Array(16);
    crypto.getRandomValues(buf);
    return Array.from(buf, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  function estNumeroCompose() {
    const t = affichage.textContent || "";
    return /^[0-9*#]+$/.test(t);
  }

  function majBoutons() {
    if (etat.enAppel) {
      btnAppeler.disabled = true;
      btnRaccrocher.disabled = false;
      btnEffacer.disabled = !(etat.modeMontant && etat.bufferMontant.length > 0);
      if (actionsEl) actionsEl.classList.add("en-appel");
      if (aideNumero) aideNumero.classList.add("cache");
      if (libelleNumero) {
        libelleNumero.textContent = etat.modeMontant ? "Montant" : "Touche";
      }
      return;
    }
    btnAppeler.disabled = false;
    btnRaccrocher.disabled = true;
    btnEffacer.disabled = !estNumeroCompose();
    if (actionsEl) actionsEl.classList.remove("en-appel");
    if (aideNumero) aideNumero.classList.remove("cache");
    if (libelleNumero) libelleNumero.textContent = "Numéro (optionnel)";
  }

  function majStyleAffichage() {
    const t = affichage.textContent || "";
    const estChiffre = /^[0-9*#]+$/.test(t) || t === "—" || t === "…";
    affichage.classList.toggle("chiffre", estChiffre);
  }

  function afficherTouche(k) {
    affichage.textContent = k;
    majStyleAffichage();
    affichage.classList.remove("flash-touche");
    // Force le reflow pour relancer l’animation sur iOS.
    void affichage.offsetWidth;
    affichage.classList.add("flash-touche");
  }

  function effacerChiffre() {
    vibrer();
    if (etat.enAppel) {
      if (etat.modeMontant && etat.bufferMontant.length > 0) {
        etat.bufferMontant = etat.bufferMontant.slice(0, -1);
        affichage.textContent = etat.bufferMontant || "…";
      }
      majBoutons();
      return;
    }
    if (!estNumeroCompose()) {
      affichage.textContent = NUMERO_SERVICE;
      majStyleAffichage();
      majBoutons();
      return;
    }
    const t = affichage.textContent;
    if (t.length <= 1) {
      affichage.textContent = NUMERO_SERVICE;
    } else {
      affichage.textContent = t.slice(0, -1);
    }
    majStyleAffichage();
    majBoutons();
  }

  function coloriserTwiml(xml) {
    const esc = xml
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
    return esc.replace(
      /&lt;(\/?)(Play|Say|Gather|Redirect|Hangup|Record|Response)(\b[^&]*?)&gt;/g,
      '<span class="$2">&lt;$1$2$3&gt;</span>'
    );
  }

  function journaliser(tour) {
    const bloc = document.createElement("div");
    bloc.className = "tour";
    const heure = new Date().toLocaleTimeString("fr-FR");
    bloc.innerHTML =
      `<div class="meta">${heure} · ${tour.methode} ${tour.chemin} · HTTP ${tour.status} · ${tour.ms} ms` +
      (tour.signature ? ` · X-Twilio-Signature: ${tour.signature}…` : "") +
      `</div>` +
      (tour.params ? `<div class="meta">Params: ${tour.params}</div>` : "") +
      (tour.note ? `<div class="meta">${tour.note}</div>` : "") +
      (tour.twiml
        ? `<pre class="twiml">${coloriserTwiml(tour.twiml)}</pre>`
        : "");
    journal.prepend(bloc);
  }

  function msgAudioIos() {
    return "Pas de son ? Coupe le mode silencieux (interrupteur latéral), monte le volume média, puis réessaie. Tu peux quand même taper les touches.";
  }

  async function deverrouillerAudio() {
    // iOS : le geste « Appeler » doit réveiller AudioContext (+ <audio> en secours).
    // Ne doit JAMAIS empêcher l'appel : sans son, les touches restent utilisables.
    let ok = false;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC && !etat.audioCtx) {
      try {
        etat.audioCtx = new AC();
      } catch (_) { /* ignore */ }
    }
    if (etat.audioCtx) {
      try {
        if (etat.audioCtx.state === "suspended") {
          await etat.audioCtx.resume();
        }
        // Joue un buffer silencieux dans le même geste utilisateur.
        const n = Math.max(1, Math.floor(etat.audioCtx.sampleRate * 0.05));
        const buf = etat.audioCtx.createBuffer(1, n, etat.audioCtx.sampleRate);
        const src = etat.audioCtx.createBufferSource();
        src.buffer = buf;
        src.connect(etat.audioCtx.destination);
        src.start(0);
        ok = etat.audioCtx.state === "running";
      } catch (_) { /* ignore */ }
    }
    if (!etat.audio) {
      etat.audio = new Audio();
      etat.audio.setAttribute("playsinline", "true");
      etat.audio.setAttribute("webkit-playsinline", "true");
      etat.audio.playsInline = true;
      etat.audio.preload = "auto";
    }
    etat.audio.src = SILENCE_WAV;
    try {
      await etat.audio.play();
      etat.audio.pause();
      etat.audio.currentTime = 0;
      ok = true;
    } catch (_) { /* iOS silencieux / autoplay — on continue sans HTML audio */ }

    etat.audioPret = ok;
    etat.sonCoupe = !ok;
    if (!ok) {
      setAlerte(msgAudioIos());
      journaliser({
        methode: "AUDIO",
        chemin: "deverrouillage",
        status: "warn",
        ms: 0,
        note: "Audio non déverrouillé — appel sans son, touches OK.",
      });
    } else {
      setAlerte("");
    }
    return ok;
  }

  function stopSourceWebAudio() {
    if (etat.sourceCourante) {
      try {
        etat.sourceCourante.onended = null;
        etat.sourceCourante.stop(0);
      } catch (_) { /* déjà arrêté */ }
      etat.sourceCourante = null;
    }
  }

  async function jouerUrlWebAudio(url) {
    if (!etat.audioCtx) return false;
    if (etat.audioCtx.state === "suspended") {
      try {
        await etat.audioCtx.resume();
      } catch (_) {
        return false;
      }
    }
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const brut = await r.arrayBuffer();
    const tampon = await etat.audioCtx.decodeAudioData(brut.slice(0));
    return new Promise((ok) => {
      let fini = false;
      const terminer = () => {
        if (fini) return;
        fini = true;
        etat.arreterLecture = null;
        etat.sourceCourante = null;
        ok(true);
      };
      stopSourceWebAudio();
      const src = etat.audioCtx.createBufferSource();
      src.buffer = tampon;
      src.connect(etat.audioCtx.destination);
      etat.sourceCourante = src;
      etat.arreterLecture = () => {
        stopSourceWebAudio();
        terminer();
      };
      src.onended = terminer;
      try {
        src.start(0);
      } catch (_) {
        terminer();
      }
    });
  }

  function jouerUrlHtmlAudio(url) {
    return new Promise((ok) => {
      if (!etat.audio) {
        ok(false);
        return;
      }
      let fini = false;
      const terminer = () => {
        if (fini) return;
        fini = true;
        etat.arreterLecture = null;
        etat.audio.onended = null;
        etat.audio.onerror = null;
        ok(true);
      };
      etat.arreterLecture = () => {
        try {
          etat.audio.pause();
          etat.audio.currentTime = 0;
        } catch (_) { /* ignore */ }
        terminer();
      };
      etat.audio.onended = terminer;
      etat.audio.onerror = () => {
        journaliser({
          methode: "AUDIO",
          chemin: url,
          status: "err",
          ms: 0,
          note: "Lecture HTML impossible — on passe à la suite.",
        });
        terminer();
      };
      etat.audio.src = url;
      etat.audio.play().then(() => {
        etat.sonCoupe = false;
      }).catch(() => {
        etat.sonCoupe = true;
        setAlerte(msgAudioIos());
        terminer();
      });
    });
  }

  async function jouerUrl(url) {
    // Web Audio survit au délai du fetch /twilio (iOS coupe souvent audio.play() après await).
    try {
      if (await jouerUrlWebAudio(url)) {
        etat.sonCoupe = false;
        return;
      }
    } catch (e) {
      journaliser({
        methode: "AUDIO",
        chemin: url,
        status: "err",
        ms: 0,
        note: "Web Audio : " + (e && e.message ? e.message : "échec") + " — repli HTML.",
      });
    }
    await jouerUrlHtmlAudio(url);
  }

  function direSay(texte, lang) {
    return new Promise((ok) => {
      if (!("speechSynthesis" in window)) {
        journaliser({
          methode: "SAY",
          chemin: "(secours)",
          status: "—",
          ms: 0,
          note: "speechSynthesis absent",
        });
        ok();
        return;
      }
      journaliser({
        methode: "SAY",
        chemin: "(secours iPhone)",
        status: "—",
        ms: 0,
        note: "Voix du téléphone, pas du service.",
        twiml: texte,
      });
      const u = new SpeechSynthesisUtterance(texte);
      u.lang = lang || "fr-FR";
      u.onend = u.onerror = () => ok();
      speechSynthesis.speak(u);
    });
  }

  function arreterAudio() {
    if (etat.arreterLecture) etat.arreterLecture();
    stopSourceWebAudio();
    if (etat.audio) {
      try {
        etat.audio.pause();
      } catch (_) { /* ignore */ }
    }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  }

  function demarrerChrono() {
    etat.chronoDebut = Date.now();
    const tick = () => {
      if (!etat.chronoDebut) return;
      const s = Math.floor((Date.now() - etat.chronoDebut) / 1000);
      const mm = String(Math.floor(s / 60)).padStart(2, "0");
      const ss = String(s % 60).padStart(2, "0");
      chronoEl.textContent = `${mm}:${ss}`;
    };
    tick();
    etat.chronoId = setInterval(tick, 500);
  }

  function stopChrono() {
    if (etat.chronoId) clearInterval(etat.chronoId);
    etat.chronoId = null;
    etat.chronoDebut = null;
  }

  function clearGatherTimer() {
    if (etat.timerGather) clearTimeout(etat.timerGather);
    etat.timerGather = null;
  }

  async function relais(chemin, corps) {
    const timeoutMs = etat.premierAppel ? 60000 : 20000;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    const reveil = setTimeout(() => {
      if (etat.premierAppel) setEtat("Le serveur se réveille…");
    }, 5000);
    etat.requeteEnCours = true;
    try {
      const code = codeDemo();
      const payload = Object.assign({}, corps);
      if (code) payload.code = code;
      const t0 = performance.now();
      const r = await fetch(chemin, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: ctrl.signal,
      });
      const ms = Math.round(performance.now() - t0);
      let data = {};
      try {
        data = await r.json();
      } catch (_) {
        data = { status: r.status, twiml: "" };
      }
      etat.premierAppel = false;
      if (r.status === 403) {
        setEtat(code ? "Code incorrect" : "Accès refusé");
        throw new Error("403");
      }
      if (r.status === 503) {
        setEtat("Jeton de démo absent côté serveur");
        throw new Error("503");
      }
      if (r.status === 429) {
        setEtat("Trop de requêtes — patiente une minute");
        throw new Error("429");
      }
      if (r.status === 404) {
        setEtat("Page téléphone désactivée (DEMO_TELEPHONE)");
        throw new Error("404");
      }
      journaliser({
        methode: "POST",
        chemin: (data.requete && data.requete.chemin) || chemin,
        status: data.status || r.status,
        ms: data.duree_ms || ms,
        signature: data.requete && data.requete.signature_debut,
        params: data.requete && data.requete.params
          ? JSON.stringify(data.requete.params)
          : "",
        twiml: data.twiml_original || data.twiml || "",
        note: data.avertissement || "",
      });
      return data;
    } finally {
      clearTimeout(timer);
      clearTimeout(reveil);
      etat.requeteEnCours = false;
    }
  }

  async function executerActions(actions) {
    for (let i = 0; i < actions.length; i++) {
      if (!etat.enAppel) return;
      const a = actions[i];
      if (a.type === "play") {
        setEtat("Le serveur parle…");
        await jouerUrl(a.url);
      } else if (a.type === "say") {
        setEtat("Le serveur parle… (voix du téléphone)");
        await direSay(a.texte, a.language);
      } else if (a.type === "gather") {
        await executerGather(a);
        return;
      } else if (a.type === "redirect") {
        const data = await relais("/telephone/api/gather", {
          call_sid: etat.callSid,
          silence: /silence=1/.test(a.url || ""),
          action: a.url,
        });
        await traiterReponse(data);
        return;
      } else if (a.type === "record") {
        setEtat("Enregistrement vocal non simulé");
        journaliser({
          methode: "RECORD",
          chemin: a.action,
          status: "—",
          ms: 0,
          note: "Enregistrement vocal non simulé — silence envoyé.",
        });
        const data = await relais("/telephone/api/gather", {
          call_sid: etat.callSid,
          silence: true,
          action: a.action,
        });
        await traiterReponse(data);
        return;
      } else if (a.type === "hangup") {
        terminerAppel("Appel terminé");
        return;
      }
    }
  }

  async function executerGather(g) {
    etat.gatherCourant = g;
    etat.modeMontant = !!g.finishOnKey;
    etat.bufferMontant = "";
    if (etat.modeMontant) {
      affichage.textContent = "…";
    } else if (!etat.toucheEnAttente) {
      affichage.textContent = "—";
    }
    majStyleAffichage();
    majBoutons();

    for (const p of g.phrases || []) {
      if (!etat.enAppel) return;
      if (etat.toucheEnAttente && !etat.modeMontant) break;
      if (p.type === "play") {
        setEtat("Le serveur parle…");
        await jouerUrl(p.url);
      } else if (p.type === "say") {
        await direSay(p.texte, p.language);
      }
      if (etat.toucheEnAttente && !etat.modeMontant) break;
    }

    if (!etat.enAppel) return;

    if (etat.toucheEnAttente && !etat.modeMontant) {
      const d = etat.toucheEnAttente;
      etat.toucheEnAttente = null;
      await envoyerDigits(d, g.action);
      return;
    }

    setEtat(
      etat.modeMontant
        ? "À vous : montant puis #"
        : etat.sonCoupe
          ? "À vous : tapez une touche (sans son si silencieux)"
          : "À vous : tapez une touche"
    );
    clearGatherTimer();
    etat.timerGather = setTimeout(async () => {
      if (!etat.enAppel || !etat.gatherCourant) return;
      setEtat("Silence…");
      await envoyerDigits(null, etat.gatherCourant.action, true);
    }, (g.timeout || 6) * 1000);
  }

  async function envoyerDigits(digits, action, silence) {
    clearGatherTimer();
    arreterAudio();
    etat.gatherCourant = null;
    etat.modeMontant = false;
    majBoutons();
    const data = await relais("/telephone/api/gather", {
      call_sid: etat.callSid,
      digits: silence ? null : digits,
      silence: !!silence,
      action: action || "/twilio/gather",
    });
    await traiterReponse(data);
  }

  async function traiterReponse(data) {
    if (!etat.enAppel) return;
    etat.tours += 1;
    if (etat.tours > MAX_TOURS) {
      terminerAppel("Trop d'échanges — appel arrêté");
      return;
    }
    const xml = data.twiml || "";
    const lu = window.TwimlDemo.interpreterTwiml(xml);
    if (!lu.ok) {
      setEtat("Réponse illisible");
      journaliser({ methode: "PARSE", chemin: "twiml", status: "err", ms: 0, note: lu.erreur });
      return;
    }
    if (!lu.actions.length) {
      terminerAppel("Appel terminé");
      return;
    }
    await executerActions(lu.actions);
  }

  async function demarrerAppel() {
    if (etat.enAppel) return;
    mémoriserCode();
    setAlerte("");
    try {
      await deverrouillerAudio();
    } catch (_) {
      etat.sonCoupe = true;
      setAlerte(msgAudioIos());
    }
    etat.enAppel = true;
    etat.tours = 0;
    etat.callSid = "CA" + hex32();
    etat.toucheEnAttente = null;
    majBoutons();
    demarrerChrono();
    setEtat("Connexion…");
    affichage.textContent = NUMERO_SERVICE;
    majStyleAffichage();
    try {
      const data = await relais("/telephone/api/voice", {
        call_sid: etat.callSid,
        from: FROM,
        to: TO,
      });
      setEtat("En ligne");
      await traiterReponse(data);
    } catch (e) {
      terminerAppel(etatEl.textContent || "Échec de connexion");
    }
  }

  function terminerAppel(msg) {
    etat.enAppel = false;
    clearGatherTimer();
    arreterAudio();
    stopChrono();
    etat.gatherCourant = null;
    etat.toucheEnAttente = null;
    etat.modeMontant = false;
    etat.bufferMontant = "";
    setEtat(msg || "Appel terminé");
    chronoEl.textContent = "";
    affichage.textContent = NUMERO_SERVICE;
    majStyleAffichage();
    majBoutons();
  }

  function onTouche(k) {
    vibrer();
    if (!etat.enAppel) {
      let compose;
      if (affichage.textContent === NUMERO_SERVICE || !/^[0-9*#]+$/.test(affichage.textContent)) {
        compose = k;
      } else if (affichage.textContent.length < 18) {
        compose = affichage.textContent + k;
      } else {
        compose = affichage.textContent;
      }
      afficherTouche(compose);
      majBoutons();
      return;
    }

    // Pendant l'appel : toujours montrer la touche tapée.
    if (etat.modeMontant) {
      if (!etat.gatherCourant) return;
      if (k === etat.gatherCourant.finishOnKey) {
        afficherTouche((etat.bufferMontant || "") + "#");
        const digits = etat.bufferMontant;
        etat.bufferMontant = "";
        envoyerDigits(digits, etat.gatherCourant.action);
        majBoutons();
        return;
      }
      if (/^[0-9]$/.test(k)) {
        etat.bufferMontant += k;
        afficherTouche(etat.bufferMontant);
        majBoutons();
      }
      return;
    }

    afficherTouche(k);

    if (!etat.gatherCourant) {
      etat.toucheEnAttente = k;
      return;
    }

    // Barge-in : coupe la lecture
    arreterAudio();
    if (etat.requeteEnCours) {
      etat.toucheEnAttente = k;
      return;
    }
    if (etat.gatherCourant.numDigits === 1) {
      envoyerDigits(k, etat.gatherCourant.action);
    } else {
      etat.toucheEnAttente = k;
      envoyerDigits(k, etat.gatherCourant.action);
    }
  }

  // --- branchements UI ---
  document.querySelectorAll(".touche").forEach((b) => {
    b.addEventListener("click", () => onTouche(b.getAttribute("data-k")));
  });
  btnAppeler.addEventListener("click", demarrerAppel);
  btnRaccrocher.addEventListener("click", () => {
    if (!etat.enAppel) return;
    terminerAppel("Appel terminé");
  });
  btnEffacer.addEventListener("click", effacerChiffre);

  function ouvrirTech() {
    panneau.classList.add("ouvert");
    panneau.setAttribute("aria-hidden", "false");
    voile.classList.add("visible");
    voile.hidden = false;
  }
  function fermerTech() {
    panneau.classList.remove("ouvert");
    panneau.setAttribute("aria-hidden", "true");
    voile.classList.remove("visible");
    voile.hidden = true;
  }
  $("btn-tech").addEventListener("click", ouvrirTech);
  $("fermer-tech").addEventListener("click", fermerTech);
  voile.addEventListener("click", fermerTech);

  // Affiche le champ code si un code a déjà été mémorisé (indicatif).
  if (sessionStorage.getItem("demo_tel_code")) {
    bandeauCode.classList.add("visible");
    inputCode.value = sessionStorage.getItem("demo_tel_code");
  } else {
    // Champ toujours disponible discrètement si l'utilisateur en a besoin.
    bandeauCode.classList.add("visible");
  }

  affichage.textContent = NUMERO_SERVICE;
  majStyleAffichage();
  setEtat("Prêt — appuie sur Appeler (vert)");
  majBoutons();
})();
