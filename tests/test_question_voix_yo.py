"""Compréhension yoruba (texte:) sans modèle ; sessions fr/fon intactes."""

from __future__ import annotations

from app.dialogue.moteur import Evenement, Moteur
from app.dialogue.question_voix import analyser_question_yo
from tests.fakes import services_fakes


def test_analyse_yo_sans_prix() -> None:
    r = analyser_question_yo("texte:ẹ̀wà funfun ní Bohicon")
    assert r["erreur"] is None
    assert r["intention"] == "prix"
    assert r["famille"] == "haricot"
    assert r["variete"] == "blanc"
    assert r["marche"] == "Bohicon"
    assert "reference_kg" not in r and "prix" not in r
    assert r.get("montant") is None


def test_session_fr_non_affectee() -> None:
    appels: list[str] = []

    def question(valeur, langue="fr"):
        appels.append(langue)
        return {
            "erreur": None,
            "texte": "maïs",
            "intention": "prix",
            "famille": "mais",
            "variete": "blanc",
            "marche": None,
            "montant": None,
            "unite": None,
            "commune": None,
        }

    m = Moteur(services_fakes(question=question), voix_active=True, langues=("fr",))
    sess = m.nouvelle_session("fr-yo")
    sess.langue = "fr"
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="9"))
    m.traiter(sess, Evenement(type="VOIX", valeur="texte:maïs blanc"))
    assert appels == ["fr"]


def test_session_fon_non_affectee() -> None:
    from app.dialogue.question_voix import analyser_question_fon

    def question(valeur, langue="fr"):
        assert langue == "fon"
        return analyser_question_fon(valeur)

    m = Moteur(
        services_fakes(question=question),
        voix_active=True,
        langues=("fon",),
    )
    sess = m.nouvelle_session("fon-yo")
    sess.langue = "fon"
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="9"))
    tour = m.traiter(sess, Evenement(type="VOIX", valeur="texte:Un mɔ ayikún wěwé"))
    assert tour.etat in ("CHOIX_COULEUR", "APRES_PRIX", "CHOIX_MARCHE", "QUESTION_VOIX")


def test_moteur_yo_relance_xr1() -> None:
    def question(valeur, langue="fr"):
        return analyser_question_yo(valeur)

    m = Moteur(
        services_fakes(question=question),
        voix_active=True,
        langues=("yo",),
    )
    sess = m.nouvelle_session("yo-r")
    sess.langue = "yo"
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="9"))
    t1 = m.traiter(sess, Evenement(type="VOIX", valeur="texte:bẹ́ẹ̀kọ́"))
    assert t1.etat == "QUESTION_VOIX"
    assert any(p.id == "XR1" for p in t1.phrases)
