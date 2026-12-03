"""Faux appelant terminal (secours si l'iPhone n'est pas dispo).

Usage :
  python scripts/appel_simule.py --base-url http://localhost:8000
  python scripts/appel_simule.py --auto 1,1 --verbose --sans-audio

Lit TWILIO_AUTH_TOKEN dans .env (ne l'affiche jamais).
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree as ET  # nosec B405

import httpx
from dotenv import load_dotenv
from twilio.request_validator import RequestValidator

RACINE = Path(__file__).resolve().parents[1]


def calculer_signature(jeton: str, url: str, params: dict[str, str]) -> str:
    return RequestValidator(jeton).compute_signature(url, params)


def construire_params(call_sid: str, *, digits: str | None = None) -> dict[str, str]:
    params = {
        "CallSid": call_sid,
        "AccountSid": "ACdemo" + "0" * 28,
        "From": "+22990000000",
        "To": "+22900000000",
        "Caller": "+22990000000",
        "Called": "+22900000000",
        "CallStatus": "in-progress" if digits is not None else "ringing",
        "Direction": "inbound",
        "ApiVersion": "2010-04-01",
        "FromCountry": "BJ",
        "ToCountry": "US",
    }
    if digits is not None and digits != "":
        params["Digits"] = digits
    return params


def _absolu(base: str, url: str) -> str:
    if url.startswith(("http://", "https://")):
        return url
    return base.rstrip("/") + "/" + url.lstrip("/")


def _jouer_audio(url: str, *, muet: bool) -> None:
    if muet:
        print(f"  🔇 Play (muet) {url}")
        return
    afplay = shutil.which("afplay")
    try:
        with httpx.Client(timeout=30.0) as client:
            r = client.get(url)
        if r.status_code != 200:
            print(f"  ⚠️  Play HTTP {r.status_code}")
            return
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(r.content)
            chemin = f.name
        try:
            if afplay:
                subprocess.run([afplay, chemin], check=False)  # nosec B603
            else:
                print(f"  🔇 afplay absent — {url}")
        finally:
            Path(chemin).unlink(missing_ok=True)
    except httpx.HTTPError as exc:
        print(f"  ⚠️  Play impossible : {type(exc).__name__}")


def _dire_say(texte: str, *, muet: bool) -> None:
    if muet:
        print(f"  🔇 Say : {texte}")
        return
    say = shutil.which("say")
    if say:
        subprocess.run([say, "-v", "Thomas", texte], check=False)  # nosec B603
    else:
        print(f"  🗣️  {texte}")


def lire_touche(
    prompt: str = "Touche > ",
    *,
    auto: list[str] | None = None,
    index: list[int] | None = None,
) -> str:
    if auto is not None and index is not None:
        if index[0] < len(auto):
            v = auto[index[0]]
            index[0] += 1
            print(f"{prompt}{v} (auto)")
            return v
        return ""
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def executer_twiml(
    xml: str,
    *,
    base: str,
    muet: bool,
    auto: list[str] | None,
    auto_i: list[int],
) -> tuple[str, str | None, bool]:
    """Renvoie (prochaine_action_url, digits_ou_None_si_silence, hangup)."""
    racine = ET.fromstring(xml)  # nosec B314
    for enfant in list(racine):
        tag = enfant.tag
        if tag == "Play" and enfant.text:
            url = _absolu(base, enfant.text.strip())
            print(f"  ▶️  Play {url}")
            _jouer_audio(url, muet=muet)
        elif tag == "Say" and enfant.text:
            print(f"  🗣️  Say {enfant.text.strip()}")
            _dire_say(enfant.text.strip(), muet=muet)
        elif tag == "Gather":
            action = enfant.get("action") or "/twilio/gather"
            timeout = enfant.get("timeout") or "6"
            finish = enfant.get("finishOnKey")
            num = enfant.get("numDigits")
            for sous in list(enfant):
                if sous.tag == "Play" and sous.text:
                    _jouer_audio(_absolu(base, sous.text.strip()), muet=muet)
                elif sous.tag == "Say" and sous.text:
                    _dire_say(sous.text.strip(), muet=muet)
            if finish == "#":
                buf = ""
                while True:
                    t = lire_touche(
                        "Montant (# pour valider) > ", auto=auto, index=auto_i
                    )
                    if t == "#":
                        return action, buf, False
                    if t == "":
                        return action, None, False
                    buf += "".join(c for c in t if c.isdigit())
                    print(f"  ⌨️  buffer={buf}")
            t = lire_touche(
                f"Touche (timeout {timeout}s, vide=silence) > ", auto=auto, index=auto_i
            )
            if t == "":
                return action, None, False
            if num == "1":
                return action, t[0], False
            return action, t, False
        elif tag == "Redirect" and enfant.text:
            return enfant.text.strip(), None, False
        elif tag == "Record":
            print("  🎙️  Record non simulé → silence")
            return enfant.get("action") or "/twilio/gather", None, False
        elif tag == "Hangup":
            print("  📴 Hangup")
            return "", None, True
    return "", None, True


def _poster(
    client: httpx.Client,
    *,
    base: str,
    url_signee_base: str,
    chemin: str,
    params: dict[str, str],
    jeton: str,
) -> httpx.Response:
    parse = urlparse(
        chemin
        if "://" in chemin
        else url_signee_base.rstrip("/")
        + (chemin if chemin.startswith("/") else "/" + chemin)
    )
    path = parse.path
    query = f"?{parse.query}" if parse.query else ""
    url_signee = url_signee_base.rstrip("/") + path + query
    cible = base.rstrip("/") + path + query
    signature = calculer_signature(jeton, url_signee, params)
    t0 = time.perf_counter()
    r = client.post(
        cible,
        data=params,
        headers={"X-Twilio-Signature": signature},
    )
    ms = int((time.perf_counter() - t0) * 1000)
    print(f"📤 POST {path}{query} → {r.status_code} ({ms} ms)")
    return r


def boucle(
    *,
    base: str,
    url_signee: str,
    jeton: str,
    max_tours: int,
    muet: bool,
    verbose: bool,
    auto: list[str] | None,
    client: httpx.Client | None = None,
) -> int:
    call_sid = "CA" + secrets.token_hex(16)
    auto_i = [0]
    propre = client is None
    client = client or httpx.Client(timeout=60.0)
    try:
        params = construire_params(call_sid)
        r = _poster(
            client,
            base=base,
            url_signee_base=url_signee,
            chemin="/twilio/voice",
            params=params,
            jeton=jeton,
        )
        if r.status_code == 403:
            print(
                "❌ Signature refusée (403). Vérifie TWILIO_AUTH_TOKEN et l'URL signée."
            )
            return 2
        if r.status_code == 503:
            print("❌ Serveur Twilio non configuré (503).")
            return 2
        if r.status_code != 200:
            print(f"❌ HTTP {r.status_code}")
            return 1
        xml = r.text
        if verbose:
            print(xml)
        for tour in range(1, max_tours + 1):
            action, digits, hangup = executer_twiml(
                xml, base=base, muet=muet, auto=auto, auto_i=auto_i
            )
            if hangup or not action:
                print("✅ Appel terminé")
                return 0
            silence = digits is None
            chemin = action
            if silence and "silence=" not in action:
                sep = "&" if "?" in action else "?"
                if action.startswith("http"):
                    # ne garder que path+query pour le POST local
                    p = urlparse(action)
                    chemin = (
                        p.path
                        + (f"?{p.query}" if p.query else "")
                        + (
                            f"{sep}silence=1"
                            if "silence=" not in (p.query or "")
                            else ""
                        )
                    )
                else:
                    chemin = action + f"{sep}silence=1"
            elif action.startswith("http"):
                p = urlparse(action)
                chemin = p.path + (f"?{p.query}" if p.query else "")
            params = construire_params(call_sid, digits=None if silence else digits)
            r = _poster(
                client,
                base=base,
                url_signee_base=url_signee,
                chemin=chemin,
                params=params,
                jeton=jeton,
            )
            if r.status_code in (403, 503):
                print(f"❌ HTTP {r.status_code}")
                return 2
            xml = r.text
            if verbose:
                print(xml)
            print(f"—— tour {tour}/{max_tours} ——")
        print("⚠️  max-tours atteint")
        return 0
    finally:
        if propre:
            client.close()


def main(argv: list[str] | None = None) -> int:
    load_dotenv(RACINE / ".env")
    p = argparse.ArgumentParser(description="Faux appelant Twilio (terminal)")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--url-signee", default="", help="Base utilisée pour la signature")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--sans-audio", action="store_true")
    p.add_argument("--auto", default="", help="Touches séparées par des virgules")
    p.add_argument("--max-tours", type=int, default=30)
    p.add_argument("--reveil", action="store_true", help="GET /sante avant d'appeler")
    args = p.parse_args(argv)

    jeton = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    if not jeton:
        print("TWILIO_AUTH_TOKEN absent du .env")
        print(
            'Génère un jeton : python -c "import secrets;print(secrets.token_hex(16))"'
        )
        return 1

    base = args.base_url.rstrip("/")
    url_signee = (args.url_signee or os.getenv("PUBLIC_BASE_URL") or base).rstrip("/")
    auto = [x.strip() for x in args.auto.split(",") if x.strip()] or None

    if args.reveil:
        try:
            httpx.get(base + "/sante", timeout=90.0)
            print("🌡️  /sante OK")
        except httpx.HTTPError:
            print("⚠️  /sante injoignable, on tente quand même")

    try:
        return boucle(
            base=base,
            url_signee=url_signee,
            jeton=jeton,
            max_tours=args.max_tours,
            muet=args.sans_audio,
            verbose=args.verbose,
            auto=auto,
        )
    except httpx.ConnectError:
        print(
            f"❌ Serveur injoignable sur {base}. Lance uvicorn ou ./scripts/demo_mac.sh"
        )
        return 2
    except httpx.HTTPError as exc:
        print(f"❌ Erreur réseau : {exc.__class__.__name__}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
