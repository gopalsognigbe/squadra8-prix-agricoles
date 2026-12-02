"""Compréhension fon (texte:) sans modèle ASR."""

from __future__ import annotations

from app.dialogue.moteur import Evenement, Moteur
from app.dialogue.question_voix import analyser_question_fon
from tests.fakes import services_fakes


def test_ayikun_wewe_prix_haricot_blanc() -> None:
    r = analyser_question_fon("texte:Un mɔ ayikún wěwé")
    assert r["erreur"] is None
    assert r["intention"] == "prix"
    assert r["famille"] == "haricot"
    assert r["variete"] == "blanc"
    assert r["relance"] is None
    assert "reference_kg" not in r and "prix" not in r


def test_agbade_bohicon() -> None:
    r = analyser_question_fon("texte:Agbadé ɖo bɔ yí kɔn")
    assert r["famille"] == "mais"
    assert r["marche"] == "Bohicon"
    assert r["intention"] == "prix"


def test_ambigu_relance() -> None:
    r = analyser_question_fon("texte:Ayikún wɛ a kabǐ sú já wɛ a")
    assert r["relance"] == "AMBIGU"
    assert r["intention"] == "inconnu"


def test_rien() -> None:
    r = analyser_question_fon("texte:Débǔ")
    assert r["relance"] == "RIEN"


def test_produit_manquant_marche() -> None:
    r = analyser_question_fon("texte:ɖo Houndjro")
    assert r["relance"] == "PRODUIT"
    assert r["marche"] == "Houndjro (Abomey)"


def test_moteur_relance_xr1_puis_p10() -> None:
    def question(valeur, langue="fr"):
        return analyser_question_fon(valeur)

    m = Moteur(
        services_fakes(question=question),
        voix_active=True,
        langues=("fr", "fon"),
    )
    sess = m.nouvelle_session("f")
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="2"))  # fon
    assert sess.langue == "fon"
    m.traiter(sess, Evenement(type="TOUCHE", valeur="9"))
    t1 = m.traiter(sess, Evenement(type="VOIX", valeur="texte:Débǔ"))
    assert t1.etat == "QUESTION_VOIX"
    assert any(p.id == "XR1" for p in t1.phrases)
    t2 = m.traiter(sess, Evenement(type="VOIX", valeur="texte:Débǔ"))
    assert t2.etat == "CHOIX_PRODUIT"
    assert any(p.id == "P10" for p in t2.phrases)


def test_moteur_marche_fao_vers_prix() -> None:
    def question(valeur, langue="fr"):
        return analyser_question_fon(valeur)

    m = Moteur(services_fakes(question=question), voix_active=True, langues=("fon",))
    sess = m.nouvelle_session("g")
    sess.langue = "fon"
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="9"))
    tour = m.traiter(
        sess, Evenement(type="VOIX", valeur="texte:Agbadé wěwé ɖo bɔ yí kɔn")
    )
    assert tour.etat == "APRES_PRIX"
    assert "Bohicon" in " ".join(p.texte for p in tour.phrases)


def test_session_fr_utilise_analyser_fr() -> None:
    appels: list[str] = []

    def question(valeur, langue="fr"):
        appels.append(langue)
        assert langue == "fr"
        return {
            "erreur": None,
            "texte": "maïs blanc",
            "intention": "prix",
            "famille": "mais",
            "variete": "blanc",
            "marche": None,
            "montant": None,
            "unite": None,
            "commune": None,
        }

    m = Moteur(services_fakes(question=question), voix_active=True, langues=("fr",))
    sess = m.nouvelle_session("fr1")
    sess.langue = "fr"
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="9"))
    tour = m.traiter(sess, Evenement(type="VOIX", valeur="texte:maïs blanc"))
    assert appels == ["fr"]
    assert tour.etat == "CHOIX_COULEUR" or tour.etat == "APRES_PRIX"
