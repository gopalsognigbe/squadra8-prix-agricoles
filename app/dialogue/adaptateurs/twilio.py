"""Adaptateur Twilio : traduit un tour du moteur (déjà passé par tour_vers_json)
en TwiML.

Responsable : Guillaume.

Barge-in : les <Play> sont À L'INTÉRIEUR du <Gather> ; Twilio coupe la lecture
dès la première touche. Une phrase sans audio est lue par <Say language="fr-FR">.
TODO : un 2e chiffre tapé très vite entre deux requêtes peut être perdu
(à vérifier en vrai appel).
"""

from __future__ import annotations

from xml.etree.ElementTree import Element, SubElement, tostring  # nosec B405

ENTETE = '<?xml version="1.0" encoding="UTF-8"?>'
LANGUE_SAY = "fr-FR"


def _url_audio(audio: str, base_url: str) -> str:
    if audio.startswith(("https://", "http://")):
        return audio
    return base_url.rstrip("/") + "/" + audio.lstrip("/")


def _dire(parent: Element, phrase: dict, base_url: str) -> None:
    audio = phrase.get("audio")
    if audio:
        SubElement(parent, "Play").text = _url_audio(audio, base_url)
    elif (phrase.get("texte") or "").strip():
        SubElement(parent, "Say", language=LANGUE_SAY).text = phrase["texte"]


def _gather(r: Element, tour: dict, action: str, **options: str) -> Element:
    return SubElement(
        r,
        "Gather",
        action=action,
        method="POST",
        timeout=str(tour.get("delai_s") or 6),
        actionOnEmptyResult="true",
        **options,
    )


def _corps(r: Element, tour: dict, base_url: str, action: str, mode_voix: str):
    """Ajoute les phrases et l'attente ; renvoie False si l'appel se termine."""
    attente = tour.get("attente")
    phrases = tour.get("phrases") or []
    if tour.get("fin") or attente not in ("touche", "montant", "voix"):
        conteneur = r
    elif attente == "touche":
        conteneur = _gather(r, tour, action, input="dtmf", numDigits="1")
    elif attente == "montant":
        conteneur = _gather(r, tour, action, input="dtmf", finishOnKey="#")
    elif mode_voix == "speech":
        conteneur = _gather(
            r,
            tour,
            action,
            input="dtmf speech",
            language=LANGUE_SAY,
            speechTimeout="auto",
            numDigits="1",
        )
    else:
        conteneur = r
    for p in phrases:
        _dire(conteneur, p, base_url)
    if conteneur is r and attente == "voix" and not tour.get("fin"):
        SubElement(
            r,
            "Record",
            action=action,
            method="POST",
            maxLength=str(tour.get("delai_s") or 8),
            timeout="2",
            playBeep="true",
            finishOnKey="#",
            trim="trim-silence",
        )
        return True
    if conteneur is r:
        SubElement(r, "Hangup")
        return False
    return True


def tour_vers_twiml(
    tour_json: dict,
    base_url: str,
    action: str,
    silence: str | None = None,
    mode_voix: str = "record",
) -> str:
    """Un tour JSON (contrat 5.1) → document TwiML.

    action  : URL absolue de /twilio/gather (réponse de l'appelant) ;
    silence : URL appelée si Twilio n'envoie rien (Record sans audio, Gather vide).
    """
    r = Element("Response")
    continue_appel = _corps(r, tour_json, base_url, action, mode_voix)
    if continue_appel and silence:
        SubElement(r, "Redirect", method="POST").text = silence
    return ENTETE + tostring(r, encoding="unicode")
