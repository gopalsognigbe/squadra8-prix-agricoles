"""Tests des routes Twilio : requêtes signées avec RequestValidator, aucun réseau."""

from __future__ import annotations

import os
import time
from xml.etree import ElementTree as ET  # nosec B405 — XML produit par nos routes

import httpx
import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.api import twilio as routes
from app.config import get_settings
from app.dialogue.adaptateurs import sim as adaptateur_sim
from app.dialogue.adaptateurs.twilio import tour_vers_twiml
from app.dialogue.moteur import Moteur
from app.main import app
from tests.fakes import services_fakes

JETON = "jeton-de-test-0123456789abcdef"
BASE = "https://demo-tunnel.trycloudflare.com"
SID = "CA" + "0" * 32


@pytest.fixture(autouse=True)
def _propre(monkeypatch, tmp_path):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", JETON)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + "1" * 32)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    monkeypatch.setenv("TWILIO_VERIFIER_SIGNATURE", "true")
    monkeypatch.setenv("TWILIO_VOIX_MODE", "record")
    monkeypatch.setenv("LANGUES_ACTIVES", "fr")
    get_settings.cache_clear()
    routes._APPELS.clear()
    moteur = Moteur(services_fakes(), langues=("fr",))
    monkeypatch.setattr(routes, "get_moteur", lambda: moteur)
    # Pas de Piper dans les tests : chaque phrase a un clip fixe ou passe en <Say>.
    monkeypatch.setattr(adaptateur_sim, "_audio", lambda phrase: None)
    yield
    get_settings.cache_clear()
    routes._APPELS.clear()


client = TestClient(app)


def _poster(chemin, params, jeton=JETON, url=None):
    url_signee = url or BASE + chemin
    signature = RequestValidator(jeton).compute_signature(url_signee, params)
    return client.post(chemin, data=params, headers={"X-Twilio-Signature": signature})


def _xml(r):
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/xml")
    return ET.fromstring(r.text)  # nosec B314 — XML produit par nos routes


def _appeler():
    return _xml(_poster("/twilio/voice", {"CallSid": SID, "From": "+22990000000"}))


def _taper(chiffres, chemin="/twilio/gather"):
    return _xml(_poster(chemin, {"CallSid": SID, "Digits": chiffres}))


def test_voice_accueil_dans_un_gather_avec_barge_in():
    racine = _appeler()
    gather = racine.find("Gather")
    assert gather is not None
    assert gather.get("action") == BASE + "/twilio/gather"
    assert gather.get("numDigits") == "1"
    assert gather.get("actionOnEmptyResult") == "true"
    # Phrases DANS le Gather (Twilio coupe la lecture à la 1re touche).
    assert len(list(gather)) >= 1
    assert all(e.tag in ("Play", "Say") for e in gather)
    assert racine.find("Redirect").text == BASE + "/twilio/gather?silence=1"
    assert SID in routes._APPELS


def test_say_fr_si_audio_absent():
    racine = _appeler()
    says = racine.findall("Gather/Say")
    assert says and all(s.get("language") == "fr-FR" for s in says)


def test_play_url_absolue_avec_public_base_url(monkeypatch):
    monkeypatch.setattr(
        adaptateur_sim, "_audio", lambda phrase: f"/audio/{phrase['id']}.wav"
    )
    racine = _appeler()
    plays = racine.findall("Gather/Play")
    assert plays and all(p.text.startswith(BASE + "/audio/") for p in plays)


def test_signature_absente_ou_fausse_refusee():
    r = client.post("/twilio/voice", data={"CallSid": SID})
    assert r.status_code == 403
    r = _poster("/twilio/voice", {"CallSid": SID}, jeton="mauvais-jeton")
    assert r.status_code == 403
    # Signée pour une autre URL (pas celle de PUBLIC_BASE_URL) : refusée.
    r = _poster("/twilio/voice", {"CallSid": SID}, url="http://testserver/twilio/voice")
    assert r.status_code == 403
    assert SID not in routes._APPELS


def test_sans_jeton_twilio_refuse(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "")
    get_settings.cache_clear()
    r = client.post("/twilio/voice", data={"CallSid": SID})
    assert r.status_code == 503


def test_desactivation_signature_seulement_en_test(monkeypatch):
    monkeypatch.setenv("TWILIO_VERIFIER_SIGNATURE", "false")
    get_settings.cache_clear()
    r = client.post("/twilio/voice", data={"CallSid": SID})
    assert r.status_code == 200
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    r = client.post("/twilio/voice", data={"CallSid": SID})
    assert r.status_code == 403  # hors pytest, la signature reste vérifiée


def test_parcours_prix_par_touche():
    _appeler()
    racine = _taper("1")  # parcours court : produit direct → prix
    textes = " ".join(e.text or "" for e in racine.iter("Say"))
    assert "francs" in textes and "elevé le" in textes
    assert "prix du jour" not in textes.lower()


def test_offre_montant_envoye_d_un_coup():
    _appeler()
    _taper("1")  # produit
    racine = _taper("2")  # APRES_PRIX : juger une offre → montant
    assert racine.find("Gather").get("finishOnKey") == "#"
    racine = _taper("15000")  # Twilio n'inclut pas le « # » final
    assert routes._APPELS[SID][0].etat != "OFFRE_MONTANT"
    assert racine.find("Gather") is not None


def test_silence_relance_puis_raccroche():
    _appeler()
    racine = _xml(_poster("/twilio/gather", {"CallSid": SID}))  # Digits vide
    assert racine.find("Gather") is not None and racine.find("Hangup") is None
    racine = _xml(_poster("/twilio/gather?silence=1", {"CallSid": SID}))
    assert racine.find("Hangup") is not None
    assert SID not in routes._APPELS


def test_session_inconnue_reprend_a_l_accueil():
    racine = _taper("1")
    assert racine.find("Gather") is not None
    assert SID in routes._APPELS


def test_session_expiree_purgee(monkeypatch):
    _appeler()
    sess, _ = routes._APPELS[SID]
    routes._APPELS[SID] = (sess, time.time() - routes.DUREE_VIE_S - 1)
    routes._purger()
    assert SID not in routes._APPELS


def _vers_question_voix(monkeypatch):
    moteur = Moteur(services_fakes(), voix_active=True)
    vus = []

    def question(valeur):
        vus.append(valeur)
        return {"erreur": "vide"}

    moteur.services.question = question
    monkeypatch.setattr(routes, "get_moteur", lambda: moteur)
    _appeler()
    sess = routes._APPELS[SID][0]
    for t in ("9", "3"):  # 9 après l'étape 1, 3 avant
        racine = _taper(t)
        if sess.etat == "QUESTION_VOIX":
            return racine, vus
    raise AssertionError("touche voix introuvable")


def test_touche_voix_record_puis_groq(monkeypatch):
    racine, vus = _vers_question_voix(monkeypatch)
    record = racine.find("Record")
    assert record is not None and record.get("action") == BASE + "/twilio/gather"
    assert racine.find("Redirect") is not None  # rien enregistré → relance
    telecharges = []

    def faux_telecharger(url):
        telecharges.append(url)
        return None  # téléchargement impossible → relance, sans planter

    monkeypatch.setattr(routes, "_telecharger", faux_telecharger)
    url = "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE1"
    _xml(_poster("/twilio/gather", {"CallSid": SID, "RecordingUrl": url}))
    assert telecharges == [url]
    assert vus == ["texte:"]


def test_touche_voix_speechresult(monkeypatch):
    monkeypatch.setenv("TWILIO_VOIX_MODE", "speech")
    get_settings.cache_clear()
    racine, vus = _vers_question_voix(monkeypatch)
    gather = racine.find("Gather")
    assert gather is not None and "speech" in gather.get("input")
    _xml(_poster("/twilio/gather", {"CallSid": SID, "SpeechResult": "prix du maïs"}))
    assert vus == ["texte:prix du maïs"]


def test_telechargement_refuse_hors_twilio():
    assert routes._telecharger("https://exemple.org/a") is None
    assert routes._telecharger("http://api.twilio.com/a") is None


def test_erreur_moteur_donne_twiml_propre(monkeypatch):
    class Casse:
        def nouvelle_session(self, sid):
            raise RuntimeError("boum")

    monkeypatch.setattr(routes, "get_moteur", lambda: Casse())
    racine = _xml(_poster("/twilio/voice", {"CallSid": SID}))
    assert racine.find("Hangup") is not None


def test_generateur_fin_raccroche():
    xml = tour_vers_twiml(
        {"attente": "fin", "fin": True, "phrases": [{"texte": "Au revoir."}]},
        BASE,
        BASE + "/twilio/gather",
        silence=BASE + "/twilio/gather?silence=1",
    )
    assert xml.endswith("<Hangup /></Response>") and "Redirect" not in xml


def test_telechargement_reessaie_si_pas_encore_pret(monkeypatch):
    reponses = [httpx.Response(404), httpx.Response(200, content=b"RIFFxxxxWAVE")]
    appels = []

    def faux_get(url, **options):
        appels.append((url, options.get("auth")))
        return reponses.pop(0)

    monkeypatch.setattr(routes.httpx, "get", faux_get)
    monkeypatch.setattr(routes.time, "sleep", lambda s: None)
    chemin = routes._telecharger("https://api.twilio.com/2010-04-01/Recordings/RE1")
    try:
        assert chemin and open(chemin, "rb").read() == b"RIFFxxxxWAVE"
        assert appels[0][0].endswith("RE1.wav")
        assert appels[0][1] == ("AC" + "1" * 32, JETON)
    finally:
        os.remove(chemin)


def test_enregistrement_transmis_au_moteur_puis_efface(monkeypatch, tmp_path):
    _, vus = _vers_question_voix(monkeypatch)
    fichier = tmp_path / "q.wav"
    fichier.write_bytes(b"RIFF")
    monkeypatch.setattr(routes, "_telecharger", lambda url: str(fichier))
    url = "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE2"
    _xml(_poster("/twilio/gather", {"CallSid": SID, "RecordingUrl": url}))
    assert vus == [str(fichier)]  # même chemin que le simulateur : Groq Whisper
    assert not fichier.exists()
