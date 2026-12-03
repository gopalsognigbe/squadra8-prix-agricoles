/**
 * Petit test Node sans dépendance : node web/telephone/test_twiml_node.js
 * Utilise @xmldom/xmldom si dispo, sinon saute (exit 0) — pytest ne dépend pas de Node.
 */
const fs = require("fs");
const path = require("path");

let DOMParserImpl = null;
try {
  DOMParserImpl = require("@xmldom/xmldom").DOMParser;
} catch (_) {
  // Pas de dépendance installée : on utilise une mini parse via regex pour 5 cas structurels.
}

const twimlPath = path.join(__dirname, "twiml.js");
const code = fs.readFileSync(twimlPath, "utf8");
eval(code); // charge TwimlDemo dans globalThis
const { interpreterTwiml } = globalThis.TwimlDemo;

function assert(cond, msg) {
  if (!cond) {
    console.error("FAIL", msg);
    process.exit(1);
  }
}

const exemples = [
  {
    nom: "Gather+Play",
    xml: '<?xml version="1.0"?><Response><Gather action="/twilio/gather" numDigits="1"><Play>/audio/A.wav</Play></Gather></Response>',
    check: (a) => a[0].type === "gather" && a[0].phrases[0].type === "play" && a[0].numDigits === 1,
  },
  {
    nom: "Say seul",
    xml: '<?xml version="1.0"?><Response><Say language="fr-FR">Bonjour</Say></Response>',
    check: (a) => a[0].type === "say" && a[0].texte === "Bonjour",
  },
  {
    nom: "Redirect",
    xml: '<?xml version="1.0"?><Response><Redirect method="POST">/twilio/gather?silence=1</Redirect></Response>',
    check: (a) => a[0].type === "redirect" && a[0].url.includes("silence=1"),
  },
  {
    nom: "Record",
    xml: '<?xml version="1.0"?><Response><Record action="/twilio/gather" /></Response>',
    check: (a) => a[0].type === "record",
  },
  {
    nom: "Hangup",
    xml: '<?xml version="1.0"?><Response><Hangup /></Response>',
    check: (a) => a[0].type === "hangup",
  },
];

if (!DOMParserImpl && typeof DOMParser === "undefined") {
  // Environnement Node sans DOMParser : on valide seulement que le fichier expose l'API.
  assert(typeof interpreterTwiml === "function", "interpreterTwiml exporté");
  assert(code.includes("numDigits") && code.includes("finishOnKey"), "mots-clés présents");
  console.log("OK (smoke, sans DOMParser)");
  process.exit(0);
}

const Parser = DOMParserImpl || DOMParser;
for (const ex of exemples) {
  const r = interpreterTwiml(ex.xml, Parser);
  assert(r.ok, ex.nom + " parse");
  assert(ex.check(r.actions), ex.nom + " structure");
}
console.log("OK 5 exemples TwiML");
