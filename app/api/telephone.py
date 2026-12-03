"""Relais /telephone : page iPhone et signatures Twilio côté serveur.

Le navigateur ne voit jamais TWILIO_AUTH_TOKEN. Activé seulement si
DEMO_TELEPHONE=1 (sinon toutes les routes répondent 404).
"""

from __future__ import annotations

import logging
import secrets
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from xml.etree import ElementTree as ET  # nosec B405 — TwiML produit par nos routes

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from twilio.request_validator import RequestValidator

from app.config import get_settings

log = logging.getLogger(__name__)
router = APIRouter()

CHEMINS_OK = frozenset({"/twilio/voice", "/twilio/gather"})
WEB_DIR = Path(__file__).resolve().parents[2] / "web" / "telephone"
LIMITE_PAR_MIN = 60
_REQUETES_IP: dict[str, list[float]] = {}


class VoiceIn(BaseModel):
    call_sid: str = Field(min_length=8, max_length=64)
    from_: str = Field(default="+22990000000", alias="from")
    to: str = Field(default="+22900000000")
    code: str | None = None

    model_config = {"populate_by_name": True}


class GatherIn(BaseModel):
    call_sid: str = Field(min_length=8, max_length=64)
    digits: str | None = None
    silence: bool = False
    action: str | None = None
    code: str | None = None


def _exige_demo() -> None:
    if not get_settings().demo_telephone:
        raise HTTPException(404, "Page téléphone désactivée.")


def _ip(request: Request) -> str:
    transmis = request.headers.get("x-forwarded-for", "")
    if transmis:
        return transmis.split(",")[0].strip() or "inconnu"
    if request.client:
        return request.client.host or "inconnu"
    return "inconnu"


def _limite_debit(request: Request) -> None:
    maintenant = time.monotonic()
    cle = _ip(request)
    fenetre = [t for t in _REQUETES_IP.get(cle, []) if maintenant - t < 60.0]
    if len(fenetre) >= LIMITE_PAR_MIN:
        raise HTTPException(429, "Trop de requêtes. Réessaie dans une minute.")
    fenetre.append(maintenant)
    _REQUETES_IP[cle] = fenetre


def _verifier_code(code: str | None) -> None:
    attendu = (get_settings().demo_telephone_code or "").strip()
    if not attendu:
        return
    fourni = (code or "").strip()
    if not secrets.compare_digest(fourni, attendu):
        raise HTTPException(403, "Code incorrect.")


def _origine_visible(request: Request) -> str:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if proto and host:
        return f"{proto}://{host}".rstrip("/")
    return str(request.base_url).rstrip("/")


def _base_signature(request: Request) -> tuple[str, str | None]:
    """(base pour signer, avertissement éventuel)."""
    origine = _origine_visible(request)
    public = get_settings().public_base_url.strip().rstrip("/")
    if public and public != origine:
        return public, (
            "PUBLIC_BASE_URL est défini et différent de l'origine visible "
            f"({origine}). La signature utilise PUBLIC_BASE_URL."
        )
    return (public or origine), None


def _params_voice(body: VoiceIn) -> dict[str, str]:
    return {
        "CallSid": body.call_sid,
        "AccountSid": "ACdemo" + "0" * 28,
        "From": body.from_,
        "To": body.to,
        "Caller": body.from_,
        "Called": body.to,
        "CallStatus": "ringing",
        "Direction": "inbound",
        "ApiVersion": "2010-04-01",
        "FromCountry": "BJ",
        "ToCountry": "US",
    }


def _params_gather(body: GatherIn) -> dict[str, str]:
    params = {
        "CallSid": body.call_sid,
        "AccountSid": "ACdemo" + "0" * 28,
        "CallStatus": "in-progress",
        "Direction": "inbound",
        "ApiVersion": "2010-04-01",
    }
    if body.digits is not None and body.digits != "":
        params["Digits"] = body.digits
    return params


def _chemin_relais(action: str | None, *, silence: bool) -> str:
    """N'accepte que /twilio/voice et /twilio/gather (+ query silence)."""
    if not action or not action.strip():
        chemin = "/twilio/gather"
        return f"{chemin}?silence=1" if silence else chemin

    brut = action.strip()
    if "://" not in brut and not brut.startswith("/"):
        brut = "/" + brut
    parse = urlparse(brut)
    chemin = parse.path or ""
    if chemin not in CHEMINS_OK:
        raise HTTPException(400, "Action non autorisée.")
    query = parse_qs(parse.query, keep_blank_values=True)
    if silence:
        query["silence"] = ["1"]
    # Ne garder que silence=1 (et éventuels paramètres déjà présents sur gather).
    flat: list[tuple[str, str]] = []
    for cle, vals in query.items():
        if cle == "silence" and vals and vals[0] == "1":
            flat.append(("silence", "1"))
        elif cle != "silence":
            # Ignorer tout autre paramètre pour limiter la surface.
            continue
    if flat:
        return chemin + "?" + urlencode(flat)
    return chemin


def _reecrire_twiml_relatif(xml: str) -> str:
    """Transforme les URL absolues Play/action en chemins /… pour le navigateur."""
    try:
        racine = ET.fromstring(xml)  # nosec B314 — TwiML de nos routes
    except ET.ParseError:
        return xml
    for el in racine.iter():
        if el.tag == "Play" and el.text:
            parse = urlparse(el.text.strip())
            if parse.scheme or parse.netloc:
                el.text = parse.path + (f"?{parse.query}" if parse.query else "")
        for attr in ("action",):
            val = el.get(attr)
            if not val:
                continue
            parse = urlparse(val)
            if parse.scheme or parse.netloc:
                chemin = parse.path + (f"?{parse.query}" if parse.query else "")
                el.set(attr, chemin)
        if el.tag == "Redirect" and el.text:
            parse = urlparse(el.text.strip())
            if parse.scheme or parse.netloc:
                el.text = parse.path + (f"?{parse.query}" if parse.query else "")
    return '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(
        racine, encoding="unicode"
    )


async def _poster_twilio(
    request: Request,
    chemin: str,
    params: dict[str, str],
) -> JSONResponse:
    s = get_settings()
    if not s.twilio_auth_token:
        raise HTTPException(503, "Jeton de démo absent côté serveur.")

    base_sig, avertissement = _base_signature(request)
    url_signee = base_sig + chemin
    signature = RequestValidator(s.twilio_auth_token).compute_signature(
        url_signee, params
    )

    # Appel interne ASGI : même processus, aucun réseau sortant.
    from app.main import app as asgi_app

    origine = _origine_visible(request)
    debut = time.perf_counter()
    transport = httpx.ASGITransport(app=asgi_app)
    async with httpx.AsyncClient(transport=transport, base_url=origine) as client:
        reponse = await client.post(
            chemin,
            data=params,
            headers={"X-Twilio-Signature": signature},
        )
    duree_ms = int((time.perf_counter() - debut) * 1000)

    twiml_brut = reponse.text
    twiml_nav = (
        _reecrire_twiml_relatif(twiml_brut)
        if reponse.status_code == 200 and twiml_brut.strip().startswith("<")
        else twiml_brut
    )

    params_safe = {k: v for k, v in params.items() if k != "AccountSid"}
    corps = {
        "status": reponse.status_code,
        "twiml": twiml_nav,
        "twiml_original": twiml_brut,
        "requete": {
            "url_signee": url_signee,
            "chemin": chemin,
            "params": params_safe,
            "signature_debut": signature[:6],
        },
        "duree_ms": duree_ms,
    }
    if avertissement:
        corps["avertissement"] = avertissement
    return JSONResponse(corps, status_code=200)


@router.get("/")
async def page_telephone() -> FileResponse:
    """Sert la page téléphone (Cache-Control: no-store)."""
    _exige_demo()
    index = WEB_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(404, "Page téléphone absente.")
    return FileResponse(
        index,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/{nom:path}")
async def asset_telephone(nom: str) -> FileResponse:
    """CSS, JS, manifeste, icône — uniquement sous web/telephone/."""
    _exige_demo()
    if ".." in nom or nom.startswith("/"):
        raise HTTPException(404)
    cible = (WEB_DIR / nom).resolve()
    try:
        cible.relative_to(WEB_DIR.resolve())
    except ValueError as exc:
        raise HTTPException(404) from exc
    if not cible.is_file():
        raise HTTPException(404)
    types = {
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".webmanifest": "application/manifest+json",
        ".png": "image/png",
        ".svg": "image/svg+xml",
        ".html": "text/html; charset=utf-8",
    }
    return FileResponse(
        cible,
        media_type=types.get(cible.suffix.casefold(), "application/octet-stream"),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/api/voice")
async def api_voice(request: Request, body: VoiceIn) -> JSONResponse:
    _exige_demo()
    _limite_debit(request)
    _verifier_code(body.code)
    log.info("Relais /voice CallSid…%s", body.call_sid[-6:])
    return await _poster_twilio(request, "/twilio/voice", _params_voice(body))


@router.post("/api/gather")
async def api_gather(request: Request, body: GatherIn) -> JSONResponse:
    _exige_demo()
    _limite_debit(request)
    _verifier_code(body.code)
    chemin = _chemin_relais(body.action, silence=body.silence)
    log.info(
        "Relais /gather CallSid…%s digits=%s silence=%s",
        body.call_sid[-6:],
        "oui" if body.digits else "non",
        body.silence,
    )
    return await _poster_twilio(request, chemin, _params_gather(body))
