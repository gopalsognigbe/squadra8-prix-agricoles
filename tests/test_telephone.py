"""Tests du relais /telephone (démo iPhone, sans réseau sortant)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import telephone as tel
from app.api import twilio as routes_twilio
from app.config import get_settings
from app.dialogue.adaptateurs import sim as adaptateur_sim
from app.dialogue.moteur import Moteur
from app.main import app
from tests.fakes import services_fakes

JETON = "jeton-de-test-0123456789abcdef"
SID = "CA" + "a" * 32
WEB = Path(__file__).resolve().parents[1] / "web" / "telephone"


@pytest.fixture
def client_off(monkeypatch):
    monkeypatch.setenv("DEMO_TELEPHONE", "0")
    get_settings.cache_clear()
    yield TestClient(app)
    get_settings.cache_clear()


@pytest.fixture
def client_on(monkeypatch):
    monkeypatch.setenv("DEMO_TELEPHONE", "1")
    monkeypatch.setenv("DEMO_TELEPHONE_CODE", "")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", JETON)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + "1" * 32)
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    monkeypatch.setenv("TWILIO_VERIFIER_SIGNATURE", "true")
    monkeypatch.setenv("LANGUES_ACTIVES", "fr")
    get_settings.cache_clear()
    routes_twilio._APPELS.clear()
    tel._REQUETES_IP.clear()
    moteur = Moteur(services_fakes(), langues=("fr",))
    monkeypatch.setattr(routes_twilio, "get_moteur", lambda: moteur)
    monkeypatch.setattr(adaptateur_sim, "_audio", lambda phrase: None)
    # Force la vraie vérification de signature (comme en démo).
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    yield TestClient(app)
    get_settings.cache_clear()
    routes_twilio._APPELS.clear()
    tel._REQUETES_IP.clear()


def test_telephone_desactive_404(client_off):
    assert client_off.get("/telephone/").status_code == 404
    assert (
        client_off.post(
            "/telephone/api/voice",
            json={"call_sid": SID, "from": "+2291", "to": "+2292"},
        ).status_code
        == 404
    )


def test_page_telephone_ok(client_on):
    r = client_on.get("/telephone/")
    assert r.status_code == 200
    assert "apple-mobile-web-app-capable" in r.text
    assert r.headers.get("cache-control") == "no-store"


def test_relais_parcours_sans_403(client_on):
    r = client_on.post(
        "/telephone/api/voice",
        json={"call_sid": SID, "from": "+22990000000", "to": "+22900000000"},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == 200
    assert "<Gather" in data["twiml"]
    assert "TWILIO_AUTH_TOKEN" not in r.text
    assert JETON not in r.text

    r2 = client_on.post(
        "/telephone/api/gather",
        json={"call_sid": SID, "digits": "1", "action": "/twilio/gather"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == 200


def test_appel_direct_sans_signature_403(client_on):
    r = client_on.post("/twilio/voice", data={"CallSid": SID, "From": "+22990000000"})
    assert r.status_code == 403


def test_liste_blanche_action(client_on):
    client_on.post(
        "/telephone/api/voice",
        json={"call_sid": SID, "from": "+22990000000", "to": "+22900000000"},
    )
    mauvais = client_on.post(
        "/telephone/api/gather",
        json={"call_sid": SID, "digits": "1", "action": "/api/admin"},
    )
    assert mauvais.status_code == 400
    autre = client_on.post(
        "/telephone/api/gather",
        json={
            "call_sid": SID,
            "digits": "1",
            "action": "http://evil.example/twilio/gather",
        },
    )
    # chemin autorisé → 200 côté relais (signature / twilio)
    assert autre.status_code == 200


def test_origine_forwarded_urls_relatives(client_on):
    r = client_on.post(
        "/telephone/api/voice",
        json={"call_sid": SID, "from": "+22990000000", "to": "+22900000000"},
        headers={
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "abc.trycloudflare.com",
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == 200
    xml = data["twiml"]
    assert "https://abc.trycloudflare.com" not in xml
    assert 'action="/twilio/gather"' in xml or "action='/twilio/gather'" in xml
    # Play relatifs si présents
    for m in re.findall(r"<Play>([^<]+)</Play>", xml):
        assert m.startswith("/")


def test_public_base_url_different_avertissement(monkeypatch, client_on):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://autre.exemple")
    get_settings.cache_clear()
    r = client_on.post(
        "/telephone/api/voice",
        json={"call_sid": SID, "from": "+22990000000", "to": "+22900000000"},
        headers={
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "abc.trycloudflare.com",
        },
    )
    data = r.json()
    assert "avertissement" in data
    assert data["requete"]["url_signee"].startswith("https://autre.exemple")


def test_code_demo_requis(monkeypatch, client_on):
    monkeypatch.setenv("DEMO_TELEPHONE_CODE", "1234")
    get_settings.cache_clear()
    assert (
        client_on.post(
            "/telephone/api/voice",
            json={"call_sid": SID, "from": "+2291", "to": "+2292"},
        ).status_code
        == 403
    )
    assert (
        client_on.post(
            "/telephone/api/voice",
            json={"call_sid": SID, "from": "+2291", "to": "+2292", "code": "0000"},
        ).status_code
        == 403
    )
    ok = client_on.post(
        "/telephone/api/voice",
        json={"call_sid": SID, "from": "+2291", "to": "+2292", "code": "1234"},
    )
    assert ok.status_code == 200


def test_jeton_absent_des_fichiers_web():
    for chemin in WEB.rglob("*"):
        if not chemin.is_file():
            continue
        if chemin.suffix.casefold() in {".png"}:
            continue
        brut = chemin.read_text(encoding="utf-8", errors="ignore")
        assert "TWILIO_AUTH_TOKEN" not in brut
        assert JETON not in brut


def test_limite_debit(client_on, monkeypatch):
    tel._REQUETES_IP.clear()
    monkeypatch.setattr(tel, "LIMITE_PAR_MIN", 60)
    corps = {"call_sid": SID, "from": "+2291", "to": "+2292"}
    # Remplit artificiellement le compteur.
    tel._REQUETES_IP["testclient"] = [__import__("time").monotonic()] * 60
    r = client_on.post("/telephone/api/voice", json=corps)
    assert r.status_code == 429


def test_statique_js_pas_dexterne():
    js = (WEB / "telephone.js").read_text(encoding="utf-8")
    assert "TWILIO_AUTH_TOKEN" not in js
    assert "speechSynthesis" in js
    assert "numDigits" in js
    assert "finishOnKey" in js
    # Pas d'URL http(s) externe (hors data:).
    for m in re.findall(r"https?://[^\s\"']+", js):
        assert False, f"URL externe interdite : {m}"
