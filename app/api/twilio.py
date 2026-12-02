"""Routes Twilio : vrais appels téléphoniques.

Responsable : Guillaume.

POST /twilio/voice  : l'appel arrive → accueil du moteur (TwiML).
POST /twilio/gather : réponse de l'appelant (Digits, SpeechResult ou RecordingUrl)
                      → tour suivant du moteur (TwiML).

Le moteur est le même que celui du simulateur (app.api.sim.get_moteur) ; la
session est rangée en mémoire par CallSid, avec une durée de vie (démo).
Chaque requête est vérifiée avec X-Twilio-Signature (TWILIO_AUTH_TOKEN, .env).
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from twilio.request_validator import RequestValidator

from app.api.sim import get_moteur
from app.config import get_settings
from app.dialogue.adaptateurs.sim import tour_vers_json
from app.dialogue.adaptateurs.twilio import ENTETE, LANGUE_SAY, tour_vers_twiml
from app.dialogue.langues import localiser
from app.dialogue.moteur import Evenement, Session, Tour
from app.dialogue.question_voix import PREFIXE_TEXTE

log = logging.getLogger(__name__)
router = APIRouter()

CHEMIN_GATHER = "/twilio/gather"
DUREE_VIE_S = 30 * 60
TAILLE_MAX = 3 * 1024 * 1024
# Téléchargement de l'enregistrement (touche voix) : budget total, en secondes.
BUDGET_TELECHARGEMENT_S = 3.0
HOTES_ENREGISTREMENT = {"api.twilio.com"}
INDISPONIBLE = (
    ENTETE + f'<Response><Say language="{LANGUE_SAY}">Le service est '
    "momentanément indisponible. Au revoir.</Say><Hangup /></Response>"
)

# CallSid -> (session du moteur, dernière activité). En mémoire : démo seulement.
_APPELS: dict[str, tuple[Session, float]] = {}
_VERROU = threading.Lock()


# ---------- URL publique et signature ----------
def _base_publique(request: Request) -> str:
    base = get_settings().public_base_url.strip()
    return (base or str(request.base_url)).rstrip("/")


def _url_signee(request: Request) -> str:
    """URL exacte appelée par Twilio (derrière le tunnel ou le proxy)."""
    url = _base_publique(request) + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    return url


async def _parametres_verifies(request: Request) -> dict[str, str]:
    formulaire = await request.form()
    params = {k: str(v) for k, v in formulaire.multi_items()}
    s = get_settings()
    if not s.twilio_verifier_signature:
        if "PYTEST_CURRENT_TEST" in os.environ:
            return params
        log.error("TWILIO_VERIFIER_SIGNATURE=false ignoré hors des tests")
    if not s.twilio_auth_token:
        log.error("TWILIO_AUTH_TOKEN absent : appels Twilio refusés")
        raise HTTPException(503, "Twilio non configuré.")
    signature = request.headers.get("X-Twilio-Signature", "")
    valide = RequestValidator(s.twilio_auth_token).validate(
        _url_signee(request), params, signature
    )
    if not valide:
        log.warning("Signature Twilio invalide pour %s", request.url.path)
        raise HTTPException(403, "Signature Twilio invalide.")
    return params


# ---------- sessions par CallSid ----------
def _purger() -> None:
    limite = time.time() - DUREE_VIE_S
    for cle in [k for k, (_, t) in _APPELS.items() if t < limite]:
        del _APPELS[cle]


def _nouvelle_session(call_sid: str) -> Session:
    with _VERROU:
        _purger()
        sess = get_moteur().nouvelle_session(call_sid)
        _APPELS[call_sid] = (sess, time.time())
        return sess


def _session(call_sid: str) -> Session | None:
    with _VERROU:
        _purger()
        entree = _APPELS.get(call_sid)
        if entree is None:
            return None
        _APPELS[call_sid] = (entree[0], time.time())
        return entree[0]


def _terminer(call_sid: str) -> None:
    with _VERROU:
        _APPELS.pop(call_sid, None)


# ---------- touche voix : enregistrement Twilio ----------
def _url_autorisee(url: str) -> bool:
    morceaux = urlsplit(url)
    return morceaux.scheme == "https" and morceaux.hostname in HOTES_ENREGISTREMENT


def _ecrire_temporaire(donnees: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(donnees)
        return f.name


def _telecharger(url: str) -> str | None:
    """Télécharge l'enregistrement (WAV) de Twilio ; None si impossible."""
    if not _url_autorisee(url):
        log.warning("URL d'enregistrement refusée")
        return None
    s = get_settings()
    auth = (s.twilio_account_sid, s.twilio_auth_token) if s.twilio_auth_token else None
    fin = time.monotonic() + BUDGET_TELECHARGEMENT_S
    while (reste := fin - time.monotonic()) > 0:
        try:
            r = httpx.get(url + ".wav", auth=auth, timeout=reste, follow_redirects=True)
        except httpx.HTTPError as exc:
            log.warning("Enregistrement Twilio illisible : %s", exc)
            return None
        if r.status_code == 200 and 0 < len(r.content) <= TAILLE_MAX:
            return _ecrire_temporaire(r.content)
        if r.status_code != 404:  # 404 : pas encore prêt chez Twilio, on réessaie
            log.warning("Enregistrement Twilio : HTTP %s", r.status_code)
            return None
        time.sleep(min(0.4, max(reste - 0.1, 0)))
    return None


def _evenement_voix(params: dict[str, str]) -> Evenement:
    parole = params.get("SpeechResult", "").strip()
    if parole:  # mode "speech" : Twilio a déjà transcrit
        return Evenement(type="VOIX", valeur=f"{PREFIXE_TEXTE}{parole}")
    url = params.get("RecordingUrl", "").strip()
    if url:
        return Evenement(type="VOIX", valeur=url)  # téléchargé dans _traiter
    return Evenement(type="VOIX", valeur=PREFIXE_TEXTE)  # rien d'entendu → relance


# ---------- traitement d'une réponse ----------
def _traiter_voix(sess: Session, params: dict[str, str]) -> Tour:
    moteur = get_moteur()
    ev = _evenement_voix(params)
    if ev.valeur and not ev.valeur.startswith(PREFIXE_TEXTE):
        chemin = _telecharger(ev.valeur)
        try:
            valeur = chemin or PREFIXE_TEXTE
            return moteur.traiter(sess, Evenement(type="VOIX", valeur=valeur))
        finally:
            if chemin and os.path.exists(chemin):
                os.remove(chemin)
    return moteur.traiter(sess, ev)


def _attente(sess: Session) -> str | None:
    """Ce que le dernier tour attendait (touche, montant, voix) : plus robuste
    que le nom de l'état, qui peut changer avec le parcours."""
    return sess.tour_courant.attente if sess.tour_courant else None


def _traiter_montant(sess: Session, chiffres: str) -> Tour:
    """Twilio envoie tout le montant d'un coup (le « # » final n'est pas inclus,
    et un délai écoulé vaut fin de saisie) : on rejoue chiffre par chiffre."""
    moteur = get_moteur()
    for c in chiffres.replace("#", ""):
        tour = moteur.traiter(sess, Evenement(type="TOUCHE", valeur=c))
        if _attente(sess) != "montant":
            return tour
    return moteur.traiter(sess, Evenement(type="TOUCHE", valeur="#"))


def _traiter(sess: Session, params: dict[str, str], silence: bool) -> Tour:
    moteur = get_moteur()
    chiffres = "".join(c for c in params.get("Digits", "") if c in "0123456789*#")
    if silence:
        return moteur.traiter(sess, Evenement(type="SILENCE"))
    if _attente(sess) == "voix" and not chiffres:
        return _traiter_voix(sess, params)
    if not chiffres:
        return moteur.traiter(sess, Evenement(type="SILENCE"))
    if _attente(sess) == "montant":
        return _traiter_montant(sess, chiffres)
    # numDigits="1" : une seule touche ; par prudence, on rejoue les suivantes.
    tour = moteur.traiter(sess, Evenement(type="TOUCHE", valeur=chiffres[0]))
    for c in chiffres[1:]:
        if tour.fin or tour.attente != "touche":
            break
        tour = moteur.traiter(sess, Evenement(type="TOUCHE", valeur=c))
    return tour


def _twiml(request: Request, call_sid: str, tour: Tour, sess: Session) -> Response:
    base = _base_publique(request)
    action = base + CHEMIN_GATHER
    xml = tour_vers_twiml(
        tour_vers_json(localiser(tour, sess.langue)),
        base,
        action,
        silence=action + "?silence=1",
        mode_voix=get_settings().twilio_voix_mode,
    )
    if tour.fin:
        _terminer(call_sid)
    return Response(xml, media_type="text/xml")


def _indisponible() -> Response:
    return Response(INDISPONIBLE, media_type="text/xml")


# ---------- routes ----------
@router.post("/voice")
async def post_voice(request: Request) -> Response:
    params = await _parametres_verifies(request)
    call_sid = params.get("CallSid", "")
    if not call_sid:
        raise HTTPException(400, "CallSid manquant.")
    try:
        sess = _nouvelle_session(call_sid)
        tour = await run_in_threadpool(
            get_moteur().traiter, sess, Evenement(type="DECROCHE")
        )
        return await run_in_threadpool(_twiml, request, call_sid, tour, sess)
    except Exception:  # noqa: BLE001 — Twilio ne doit jamais recevoir une erreur
        log.exception("Accueil Twilio impossible")
        return _indisponible()


@router.post("/gather")
async def post_gather(request: Request) -> Response:
    params = await _parametres_verifies(request)
    call_sid = params.get("CallSid", "")
    if not call_sid:
        raise HTTPException(400, "CallSid manquant.")
    silence = request.query_params.get("silence") == "1"
    try:
        sess = _session(call_sid)
        if sess is None:  # serveur redémarré ou session expirée : on reprend
            sess = _nouvelle_session(call_sid)
            tour = await run_in_threadpool(
                get_moteur().traiter, sess, Evenement(type="DECROCHE")
            )
        else:
            tour = await run_in_threadpool(_traiter, sess, params, silence)
        return await run_in_threadpool(_twiml, request, call_sid, tour, sess)
    except Exception:  # noqa: BLE001
        log.exception("Réponse Twilio impossible")
        return _indisponible()
