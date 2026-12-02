"""Pauses entre phrases et avant le petit menu (parcours court)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.dialogue.moteur import Evenement, Moteur
from app.main import app
from tests.fakes import services_fakes


def _pauses(tour):
    return [(p.id, p.pause_ms) for p in tour.phrases]


def _appel(**kw):
    moteur = Moteur(services_fakes(), **kw)
    sess = moteur.nouvelle_session("p")

    def jouer(type_, valeur=None):
        return moteur.traiter(sess, Evenement(type=type_, valeur=valeur))

    return jouer


def test_defaults_pauses() -> None:
    from app.config import get_settings

    s = get_settings()
    assert (s.pause_phrases_ms, s.pause_menu_ms) == (300, 1000)


def test_reponse_puis_une_seconde_avant_le_menu() -> None:
    jouer = _appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "1")
    ids = [p.id for p in tour.phrases]
    debut_menu = ids.index("R10")
    pauses = [p.pause_ms for p in tour.phrases]
    assert debut_menu >= 2
    assert pauses[debut_menu - 1] == 1000  # fin de la réponse → menu
    assert pauses[-1] == 0
    assert all(p in (0, 300, 1000) for p in pauses)


def test_accueil_pause_entre_a10_et_p10() -> None:
    tour = _appel()("DECROCHE")
    assert _pauses(tour) == [("A10", 300), ("P10", 0)]


def test_erreur_puis_relance_avec_pause() -> None:
    jouer = _appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "8")
    assert _pauses(tour)[0] == ("E10", 1000)
    assert _pauses(tour)[-1][1] == 0


def test_question_seule_sans_pause_interne_apres_produit() -> None:
    jouer = _appel()
    jouer("DECROCHE")
    jouer("TOUCHE", "1")
    tour = jouer("TOUCHE", "3")  # autre produit → P10 seul
    assert _pauses(tour) == [("P10", 0)]


def test_durees_configurables() -> None:
    jouer = _appel(pause_phrases_ms=150, pause_menu_ms=2000)
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "1")
    pauses = [p.pause_ms for p in tour.phrases]
    debut_menu = [p.id for p in tour.phrases].index("R10")
    assert pauses[debut_menu - 1] == 2000 and pauses[0] == 150 and pauses[-1] == 0


def test_json_du_simulateur_contient_pause_ms() -> None:
    client = TestClient(app)
    bip = client.post("/api/sim/bip", json={"numero": "+22990000000"}).json()
    appel = bip["appel_id"]
    client.post(f"/api/sim/appels/{appel}/decroche")
    tour = client.post(f"/api/sim/appels/{appel}/touche", json={"touche": "1"}).json()
    assert "pause_ms" in tour["phrases"][0]
    assert tour["phrases"][-1]["pause_ms"] == 0
