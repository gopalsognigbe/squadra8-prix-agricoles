"""Tests des routes du simulateur (contrat 5.1)."""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import sim
from app.dialogue.moteur import Moteur, Phrase, Session, Tour
from app.ia.transcription import AudioTropLong
from app.main import app
from tests.fakes import services_fakes

client = TestClient(app)
NUMERO = "+22990000000"
BASE = "/api/sim/appels"


class MoteurBidon:
    """Moteur minimal : une session déjà en attente de la question à voix haute."""

    def __init__(self):
        self.evenements = []

    def nouvelle_session(self, appel_id):
        return Session(appel_id=appel_id, etat="QUESTION_VOIX")

    def traiter(self, sess, ev):
        self.evenements.append(ev)
        return Tour(
            etat="APRES_PRIX",
            phrases=[Phrase(id="R10", texte="ok")],
            attente="touche",
            touches_valides=["1"],
        )


def _interdit(*a, **k):
    raise AssertionError("ne devait pas être appelé")


@pytest.fixture(autouse=True)
def _propre(monkeypatch):
    sim._APPELS.clear()
    moteur = Moteur(services_fakes())
    monkeypatch.setattr(sim, "get_moteur", lambda: moteur)


def _bip():
    r = client.post("/api/sim/bip", json={"numero": NUMERO})
    assert r.status_code == 200
    return r.json()


def _voix(appel_id, nom="q.webm", mime="audio/webm", donnees=b"fake"):
    return client.post(
        f"{BASE}/{appel_id}/voix", files={"fichier": (nom, donnees, mime)}
    )


def _avec_bidon(monkeypatch):
    moteur = MoteurBidon()
    monkeypatch.setattr(sim, "get_moteur", lambda: moteur)
    return moteur


def test_bip_ok():
    d = _bip()
    assert d["rappel_dans_s"] == 5
    uuid.UUID(d["appel_id"])


def test_bip_numero_invalide():
    assert client.post("/api/sim/bip", json={"numero": "123"}).status_code == 422


def test_bip_refuse_par_anti_abus(monkeypatch):
    monkeypatch.setattr(sim, "hasher_numero", lambda n: "h")
    monkeypatch.setattr(sim, "bip_autorise", lambda h: False)
    assert client.post("/api/sim/bip", json={"numero": NUMERO}).status_code == 429


def test_numero_jamais_garde():
    appel_id = _bip()["appel_id"]
    assert NUMERO not in repr(sim._APPELS[appel_id][0])


def test_appel_complet_avec_le_vrai_moteur():
    appel_id = _bip()["appel_id"]
    t = client.post(f"{BASE}/{appel_id}/decroche").json()
    assert {"etat", "phrases", "attente", "touches_valides", "delai_s", "fin"} <= set(t)
    assert (
        t["etat"] in ("CHOIX_PRODUIT", "APRES_PRIX", "APRES_OFFRE", "QUESTION_VOIX")
        and t["phrases"]
    )
    assert {"id", "texte", "audio"} <= set(t["phrases"][0])
    t = client.post(f"{BASE}/{appel_id}/touche", json={"touche": "1"}).json()
    assert t["etat"] == "APRES_PRIX"  # produit direct → prix
    assert t["phrases"]  # maïs blanc → résumé des prix
    assert client.post(f"{BASE}/{appel_id}/raccroche").json() == {"ok": True}
    assert client.post(f"{BASE}/{appel_id}/decroche").status_code == 404


def test_appel_inconnu_404():
    inconnu = uuid.uuid4()
    assert client.post(f"{BASE}/{inconnu}/decroche").status_code == 404
    assert (
        client.post(f"{BASE}/{inconnu}/touche", json={"touche": "1"}).status_code == 404
    )


def test_touche_invalide_422():
    appel_id = _bip()["appel_id"]
    for touche in ("x", "12", ""):
        r = client.post(f"{BASE}/{appel_id}/touche", json={"touche": touche})
        assert r.status_code == 422


def test_raccroche_idempotent():
    r = client.post(f"{BASE}/{uuid.uuid4()}/raccroche")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_voix_transcrit_puis_passe_au_moteur(monkeypatch):
    moteur = _avec_bidon(monkeypatch)
    vu = {}

    def faux(chemin):
        vu["chemin"], vu["existe"] = chemin, os.path.exists(chemin)
        return {
            "texte": "combien le soja à Bohicon",
            "duree_s": 1.7,
            "ms": 900,
            "moteur": "groq",
        }

    monkeypatch.setattr(sim, "transcrire_detail", faux)
    r = _voix(_bip()["appel_id"])
    assert r.status_code == 200
    d = r.json()
    assert d["transcription"] == "combien le soja à Bohicon" and "intention" in d
    assert d["etat"] in ("CHOIX_PRODUIT", "APRES_PRIX", "APRES_OFFRE", "QUESTION_VOIX")
    ev = moteur.evenements[-1]
    # Texte déjà transcrit : préfixe « texte: » pour ne pas le retranscrire.
    assert ev.type == "VOIX" and ev.valeur == "texte:" + d["transcription"]
    assert vu["chemin"].endswith(".webm") and vu["existe"]
    assert not os.path.exists(vu["chemin"])


def test_voix_extension_selon_le_type(monkeypatch):
    _avec_bidon(monkeypatch)
    vu = {}

    def faux(chemin):
        vu["chemin"] = chemin
        return {"texte": "ok", "duree_s": 1.0, "ms": 1, "moteur": "local"}

    monkeypatch.setattr(sim, "transcrire_detail", faux)
    _voix(_bip()["appel_id"], nom="blob", mime="audio/ogg;codecs=opus")
    assert vu["chemin"].endswith(".ogg")


def test_voix_audio_trop_long(monkeypatch):
    moteur = _avec_bidon(monkeypatch)

    def faux(chemin):
        raise AudioTropLong("9 s au lieu de 8 s")

    monkeypatch.setattr(sim, "transcrire_detail", faux)
    d = _voix(_bip()["appel_id"]).json()
    assert d["transcription"] == "" and d["erreur"] == "audio_trop_long"
    assert moteur.evenements[-1].valeur == ""


def test_voix_hors_question_sans_transcrire(monkeypatch):
    monkeypatch.setattr(sim, "transcrire_detail", _interdit)
    appel_id = _bip()["appel_id"]
    client.post(f"{BASE}/{appel_id}/decroche")
    r = _voix(appel_id)
    assert r.status_code == 200 and r.json()["transcription"] == ""


def test_voix_trop_volumineuse(monkeypatch):
    _avec_bidon(monkeypatch)
    monkeypatch.setattr(sim, "transcrire_detail", _interdit)
    r = _voix(_bip()["appel_id"], donnees=b"x" * (sim.TAILLE_MAX + 1))
    assert r.status_code == 413


_GET_MOTEUR_REEL = sim.get_moteur  # avant tout monkeypatch


def test_moteur_reel_se_construit():
    _GET_MOTEUR_REEL.cache_clear()
    try:
        assert isinstance(_GET_MOTEUR_REEL(), Moteur)
    finally:
        _GET_MOTEUR_REEL.cache_clear()


def _voix_reelle(monkeypatch, resultat):
    services = services_fakes(question=lambda valeur: {**resultat, "vu": valeur})
    moteur = Moteur(sim.suivre_question(services), voix_active=True)
    monkeypatch.setattr(sim, "get_moteur", lambda: moteur)
    monkeypatch.setattr(
        sim,
        "transcrire_detail",
        lambda chemin: {
            "texte": "combien le soja à Bohicon",
            "duree_s": 1.0,
            "ms": 1,
            "moteur": "groq",
        },
    )
    appel_id = _bip()["appel_id"]
    client.post(f"{BASE}/{appel_id}/decroche")
    t = client.post(f"{BASE}/{appel_id}/touche", json={"touche": "9"}).json()
    assert t["attente"] == "voix"
    return _voix(appel_id).json()


def test_voix_renvoie_intention(monkeypatch):
    d = _voix_reelle(
        monkeypatch,
        {
            "erreur": None,
            "texte": "combien le soja à Bohicon",
            "intention": "prix",
            "famille": "soja",
            "variete": None,
            "marche": "Bohicon",
            "montant": None,
            "unite": None,
        },
    )
    assert d["intention"] == "prix"
    assert d["compris"]["famille"] == "soja" and d["compris"]["marche"] == "Bohicon"
    assert "vu" not in d["compris"]


def test_voix_sans_intention_si_erreur_ia(monkeypatch):
    d = _voix_reelle(monkeypatch, {"erreur": "ia", "intention": "inconnu"})
    assert d["intention"] is None and "compris" not in d


def test_phrases_audibles_clip_ou_navigateur(monkeypatch, tmp_path, caplog):
    from app.dialogue.adaptateurs import sim as adaptateur

    (tmp_path / "A10.wav").write_bytes(b"RIFF")
    tts = adaptateur._tts()
    monkeypatch.setattr(tts, "dossier_clips", tmp_path)
    monkeypatch.setattr(adaptateur, "_piper_pret", lambda: False)
    monkeypatch.setattr(adaptateur, "_mms_pret", lambda: False)
    with caplog.at_level("WARNING", logger="app.dialogue.adaptateurs.sim"):
        t = client.post(f"{BASE}/{_bip()['appel_id']}/decroche").json()
    a10, p10 = t["phrases"][0], t["phrases"][1]
    assert (
        a10["id"] == "A10"
        and a10["audio"] == "/audio/A10.wav"
        and a10["audio_source"] == "clip"
    )
    assert (
        p10["id"] == "P10"
        and p10["audio"] is None
        and p10["audio_source"] == "navigateur"
    )
    assert any("repli voix du navigateur" in r.message for r in caplog.records)


def test_tour_vers_json_produit_toujours_un_wav(monkeypatch, tmp_path):
    """Segments / DYN : le serveur assemble ou synthétise ; navigateur seulement si rien n'est prêt."""
    from app.dialogue.adaptateurs import sim as adaptateur
    from app.dialogue.moteur import Phrase, Segment, Tour

    monkeypatch.setattr(adaptateur._tts(), "dossier_clips", tmp_path)
    monkeypatch.setattr(adaptateur, "_piper_pret", lambda: True)
    monkeypatch.setattr(adaptateur, "_mms_pret", lambda: True)

    appels: list = []

    def faux_assembler(segs, langs):
        tts_map = adaptateur._tts_map_pour(langs)
        langue = adaptateur._langue_assembleur(langs)
        appels.append((adaptateur._segments_normalises(segs), sorted(tts_map), langue))
        nom = f"DYN-{langue}-test.wav"
        (tmp_path / nom).write_bytes(b"RIFF")
        return f"/audio/{nom}"

    monkeypatch.setattr(adaptateur, "_assembler", faux_assembler)
    monkeypatch.setattr(
        adaptateur, "_piper_texte", lambda _texte: "/audio/DYN-piper.wav"
    )
    (tmp_path / "DYN-piper.wav").write_bytes(b"RIFF")

    # L10 mixte : fon + yo + fr → assemble avec les 3 moteurs, pas /audio/L10.wav (404).
    l10 = Phrase(
        id="L10",
        texte="Français, un. Fɔngbe deux. Yorùbá trois.",
        audio="/audio/L10.wav",
        segments=[
            Segment(langue="fr", texte="Français, un."),
            Segment(langue="fon", texte="Fɔngbe"),
            Segment(langue="fr", texte="deux."),
            Segment(langue="yo", texte="Yorùbá"),
            Segment(langue="fr", texte="trois."),
        ],
    )
    dyn = Phrase(id="DYN", texte="Bohicon : deux cent francs, relevé le douze mars.")
    j = adaptateur.tour_vers_json(
        Tour(etat="X", phrases=[l10, dyn], attente="touche")
    )
    assert j["phrases"][0]["audio"] == "/audio/DYN-fon-test.wav"
    assert j["phrases"][0]["audio_source"] == "clip"
    assert set(appels[0][1]) == {"fon", "fr", "yo"}
    assert j["phrases"][1]["audio"] == "/audio/DYN-piper.wav"
    assert j["phrases"][1]["audio_source"] == "clip"

    # Segments FR seuls : Piper suffit même si MMS est absent.
    appels.clear()
    monkeypatch.setattr(adaptateur, "_mms_pret", lambda: False)
    fr_seul = Phrase(
        id="AV10",
        texte="Source : système public des marchés.",
        audio="/audio/AV10.wav",
        segments=[Segment(langue="fr", texte="Source : système public des marchés.")],
    )
    j = adaptateur.tour_vers_json(
        Tour(etat="X", phrases=[fr_seul], attente="touche")
    )
    assert j["phrases"][0]["audio"] == "/audio/DYN-fr-test.wav"
    assert j["phrases"][0]["audio_source"] == "clip"
    assert appels[0][1] == ["fr"]


def test_page_simulateur_servie():
    r = client.get("/simulateur/")
    assert r.status_code == 200 and "Biper" in r.text
    assert client.get("/simulateur/app.js").status_code == 200
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/simulateur/"


def test_web_haricot_cove_voix_puis_variete(monkeypatch):
    """Parcours web exact : /voix « haricot à Covè » → /touche variété → seul Covè."""
    from app.dialogue import question_voix
    from app.dialogue.moteur import Services
    from app.ia.intention import comprendre_par_regles

    marches = ["Bohicon", "Houndjro (Abomey)", "Azogotchébou (Covè)"]

    def prix(produit):
        return [
            {
                "marche": m,
                "prix_fcfa": 600.0,
                "prix_kg": 600.0,
                "prix_100kg": 60000.0,
                "unite": "Kilogramme",
                "type_prix": "detail",
                "date_releve": "2026-10-28",
                "source": "test",
            }
            for m in marches
        ]

    services = Services(
        prix=prix, offre=lambda *a, **k: None, question=question_voix.analyser_question
    )
    moteur = Moteur(sim.suivre_question(services), voix_active=True)
    monkeypatch.setattr(sim, "get_moteur", lambda: moteur)
    monkeypatch.setattr(
        question_voix,
        "comprendre",
        lambda texte, echeance=None: comprendre_par_regles(texte),
    )
    monkeypatch.setattr(
        sim,
        "transcrire_detail",
        lambda chemin: {
            "texte": "le prix du haricot à Covè",
            "duree_s": 1.0,
            "ms": 1,
            "moteur": "faux",
        },
    )

    appel_id = _bip()["appel_id"]
    client.post(f"{BASE}/{appel_id}/decroche")
    client.post(f"{BASE}/{appel_id}/touche", json={"touche": "9"})
    d = _voix(appel_id).json()
    assert d["transcription"] == "le prix du haricot à Covè"
    assert d["etat"] == "CHOIX_VARIETE"
    assert d["compris"]["marche"] == "Azogotchébou (Covè)"
    assert sim._APPELS[appel_id][0].voix["marche"] == "Azogotchébou (Covè)"
    t = client.post(f"{BASE}/{appel_id}/touche", json={"touche": "2"}).json()
    textes = " ".join(p["texte"] for p in t["phrases"])
    assert "Azogotchébou (Covè)" in textes
    assert "Bohicon" not in textes and "Houndjro (Abomey)" not in textes


def test_page_simulateur_jamais_en_cache():
    r = client.get("/simulateur/app.js")
    assert r.headers["cache-control"] == "no-store"
    assert "Ce que le service a compris" in r.text
