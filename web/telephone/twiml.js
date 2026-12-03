/**
 * Interprétation TwiML (navigateur + tests Node).
 * Aucune dépendance externe.
 */
(function (racine) {
  "use strict";

  function texte(el) {
    return (el && (el.textContent || el.text || "") || "").trim();
  }

  function attrs(el) {
    const out = {};
    if (!el || !el.attributes) return out;
    for (let i = 0; i < el.attributes.length; i++) {
      const a = el.attributes[i];
      out[a.name] = a.value;
    }
    return out;
  }

  function enfantsDirects(parent, noms) {
    const set = new Set(noms);
    const out = [];
    if (!parent) return out;
    for (let i = 0; i < parent.childNodes.length; i++) {
      const n = parent.childNodes[i];
      if (n.nodeType === 1 && set.has(n.nodeName)) out.push(n);
    }
    return out;
  }

  /**
   * Parse un document TwiML → liste d'actions ordonnées.
   * @param {string} xml
   * @param {DOMParser} [Parser]
   * @returns {{ok:boolean, erreur?:string, actions:Array}}
   */
  function interpreterTwiml(xml, Parser) {
    const P = Parser || (typeof DOMParser !== "undefined" ? DOMParser : null);
    if (!P) return { ok: false, erreur: "DOMParser absent", actions: [] };
    let doc;
    try {
      doc = new P().parseFromString(xml, "application/xml");
    } catch (e) {
      return { ok: false, erreur: String(e), actions: [] };
    }
    const err = doc.querySelector("parsererror");
    if (err) return { ok: false, erreur: texte(err) || "XML invalide", actions: [] };

    const response = doc.getElementsByTagName("Response")[0];
    if (!response) return { ok: false, erreur: "Pas de <Response>", actions: [] };

    const actions = [];
    for (let i = 0; i < response.childNodes.length; i++) {
      const n = response.childNodes[i];
      if (n.nodeType !== 1) continue;
      const tag = n.nodeName;
      if (tag === "Play") {
        actions.push({ type: "play", url: texte(n) });
      } else if (tag === "Say") {
        actions.push({ type: "say", texte: texte(n), language: n.getAttribute("language") || "fr-FR" });
      } else if (tag === "Gather") {
        const a = attrs(n);
        const interne = [];
        enfantsDirects(n, ["Play", "Say"]).forEach((c) => {
          if (c.nodeName === "Play") interne.push({ type: "play", url: texte(c) });
          else interne.push({ type: "say", texte: texte(c), language: c.getAttribute("language") || "fr-FR" });
        });
        actions.push({
          type: "gather",
          action: a.action || "/twilio/gather",
          timeout: parseInt(a.timeout || "6", 10) || 6,
          numDigits: a.numDigits ? parseInt(a.numDigits, 10) : null,
          finishOnKey: a.finishOnKey || null,
          phrases: interne,
        });
      } else if (tag === "Redirect") {
        actions.push({ type: "redirect", url: texte(n), method: n.getAttribute("method") || "POST" });
      } else if (tag === "Record") {
        actions.push({ type: "record", action: n.getAttribute("action") || "/twilio/gather" });
      } else if (tag === "Hangup") {
        actions.push({ type: "hangup" });
      }
    }
    return { ok: true, actions };
  }

  const api = { interpreterTwiml, texte, attrs };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  racine.TwimlDemo = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
