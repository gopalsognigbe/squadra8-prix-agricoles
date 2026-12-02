"""Choix de langue et localisation fon (sans téléchargement de modèle)."""

from __future__ import annotations

from app.dialogue.langues import localiser
from app.dialogue.moteur import Evenement, Moteur
from tests.fakes import services_fakes


def texte(tour) -> str:
    return " ".join(p.texte for p in tour.phrases)


def test_une_langue_pas_de_l10() -> None:
    m = Moteur(services_fakes(), langues=("fr",))
    sess = m.nouvelle_session("a")
    tour = m.traiter(sess, Evenement(type="DECROCHE"))
    assert tour.etat == "CHOIX_PRODUIT"
    assert [p.id for p in tour.phrases] == ["A10", "P10"]
    assert "L10" not in [p.id for p in tour.phrases]


def test_fr_fon_l10_puis_fon() -> None:
    m = Moteur(services_fakes(), langues=("fr", "fon"), langue_defaut="fr")
    sess = m.nouvelle_session("b")
    tour = m.traiter(sess, Evenement(type="DECROCHE"))
    assert tour.etat == "CHOIX_LANGUE"
    assert tour.touches_valides == ["1", "2"]
    assert tour.delai_s == 4
    assert tour.phrases[0].id == "L10"
    tour = m.traiter(sess, Evenement(type="TOUCHE", valeur="2"))
    assert sess.langue == "fon"
    assert tour.etat == "CHOIX_PRODUIT"
    loc = localiser(tour, sess.langue)
    assert any(p.id == "P10" for p in loc.phrases)
    # Accueil fon : P10 a des segments fon.
    p10 = next(p for p in loc.phrases if p.id == "P10")
    assert p10.segments and any(s.langue == "fon" for s in p10.segments)


def test_silence_langue_defaut() -> None:
    m = Moteur(services_fakes(), langues=("fr", "fon"), langue_defaut="fr")
    sess = m.nouvelle_session("c")
    m.traiter(sess, Evenement(type="DECROCHE"))
    tour = m.traiter(sess, Evenement(type="SILENCE"))
    assert sess.langue == "fr"
    assert tour.etat == "CHOIX_PRODUIT"
    assert sess.nb_silences == 0


def test_langue_stable_pendant_l_appel() -> None:
    m = Moteur(services_fakes(), langues=("fr", "fon"))
    sess = m.nouvelle_session("d")
    m.traiter(sess, Evenement(type="DECROCHE"))
    m.traiter(sess, Evenement(type="TOUCHE", valeur="2"))
    assert sess.langue == "fon"
    tour = m.traiter(sess, Evenement(type="TOUCHE", valeur="1"))
    assert sess.langue == "fon"
    loc = localiser(tour, sess.langue)
    assert any(p.gabarit == "prix_resume" for p in tour.phrases)
    # Réécoute conserve la langue.
    m.traiter(sess, Evenement(type="TOUCHE", valeur="4"))
    assert sess.langue == "fon"
    _ = loc


def test_deux_sessions_meme_moteur_ne_se_melangent_pas() -> None:
    m = Moteur(services_fakes(), langues=("fr", "fon"))
    fr = m.nouvelle_session("fr")
    fon = m.nouvelle_session("fon")
    m.traiter(fr, Evenement(type="DECROCHE"))
    m.traiter(fon, Evenement(type="DECROCHE"))
    m.traiter(fr, Evenement(type="TOUCHE", valeur="1"))
    m.traiter(fon, Evenement(type="TOUCHE", valeur="2"))
    assert fr.langue == "fr"
    assert fon.langue == "fon"
    m.traiter(fr, Evenement(type="TOUCHE", valeur="1"))
    m.traiter(fon, Evenement(type="TOUCHE", valeur="1"))
    assert fr.langue == "fr" and fon.langue == "fon"


def test_localiser_prix_fon_segments() -> None:
    m = Moteur(services_fakes(), langues=("fr",))
    sess = m.nouvelle_session("e")
    sess.langue = "fon"
    m.traiter(sess, Evenement(type="DECROCHE"))
    tour = m.traiter(sess, Evenement(type="TOUCHE", valeur="1"))
    loc = localiser(tour, "fon")
    resume = next(p for p in loc.phrases if p.gabarit == "prix_resume")
    assert resume.segments
    langs = [s.langue for s in resume.segments]
    assert "fon" in langs and "fr" in langs
    textes_fr = " ".join(s.texte for s in resume.segments if s.langue == "fr")
    assert "cent quarante francs le kilo" in textes_fr
    # La date n'est pas dans le résumé (sinon doublon avec gabarit releve).
    assert "relevé le" not in textes_fr.casefold()
    releve = next(p for p in loc.phrases if p.gabarit == "releve")
    assert "relevé le" in (releve.texte or "").casefold()
    textes_fon = " ".join(s.texte for s in resume.segments if s.langue == "fon")
    assert "a zo go cé bu" in textes_fon
    assert "Azogotchébou (Covè)" in resume.texte  # affichage exact
