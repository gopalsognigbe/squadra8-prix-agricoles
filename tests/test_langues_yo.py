"""Yoruba : menu L10, stabilité de langue, réglages (sans modèle)."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.dialogue.langues import localiser
from app.dialogue.moteur import Evenement, Moteur
from tests.fakes import services_fakes


def test_defaut_trois_langues_touche_3_yo(monkeypatch) -> None:
    # Défaut code = fr,fon,yo (même si un .env local dit autre chose).
    assert Settings.model_fields["langues_actives"].default == "fr,fon,yo"
    monkeypatch.setenv("LANGUES_ACTIVES", "fr,fon,yo")
    get_settings.cache_clear()
    s = Settings()
    assert s.liste_langues == ["fr", "fon", "yo"]
    m = Moteur(services_fakes(), langues=tuple(s.liste_langues))
    sess = m.nouvelle_session("yo1")
    tour = m.traiter(sess, Evenement(type="DECROCHE"))
    assert tour.etat == "CHOIX_LANGUE"
    assert tour.touches_valides == ["1", "2", "3"]
    assert "Yorùbá" in tour.phrases[0].texte
    assert "trois" in tour.phrases[0].texte
    tour = m.traiter(sess, Evenement(type="TOUCHE", valeur="3"))
    assert sess.langue == "yo"
    assert tour.etat == "CHOIX_PRODUIT"
    get_settings.cache_clear()


def test_sans_yo_si_langues_fr_fon(monkeypatch) -> None:
    monkeypatch.setenv("LANGUES_ACTIVES", "fr,fon")
    get_settings.cache_clear()
    s = Settings()
    assert "yo" not in s.liste_langues
    m = Moteur(services_fakes(), langues=tuple(s.liste_langues))
    sess = m.nouvelle_session("yo2")
    tour = m.traiter(sess, Evenement(type="DECROCHE"))
    assert tour.touches_valides == ["1", "2"]
    assert "Yorùbá" not in tour.phrases[0].texte
    get_settings.cache_clear()


def test_langue_yo_stable() -> None:
    m = Moteur(services_fakes(), langues=("fr", "fon", "yo"))
    sess = m.nouvelle_session("yo3")
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="3"))
    assert sess.langue == "yo"
    m.traiter(sess, Evenement(type="TOUCHE", valeur="1"))
    assert sess.langue == "yo"
    loc = localiser(m.traiter(sess, Evenement(type="TOUCHE", valeur="4")), "yo")
    assert sess.langue == "yo"
    _ = loc
