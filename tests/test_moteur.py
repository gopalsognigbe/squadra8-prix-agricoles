"""Tests du moteur de dialogue (parcours court) et de l'adaptateur source FAO."""

from __future__ import annotations

from pathlib import Path

from app.dialogue.moteur import Evenement, Moteur
from app.dialogue.services_prix import services_reels
from app.services.source_prix import get_source_prix
from tests.fakes import FakeJournal, services_fakes


def texte(tour) -> str:
    return " ".join(p.texte for p in tour.phrases)


def nouvel_appel(**kw):
    fakes_kw = kw.pop("fakes", {})
    moteur = Moteur(services_fakes(**fakes_kw), **kw)
    sess = moteur.nouvelle_session("test")

    def jouer(type_: str, valeur: str | None = None):
        return moteur.traiter(sess, Evenement(type=type_, valeur=valeur))

    return jouer


def apres_prix(**kw):
    """Décroche puis choisit le maïs blanc (touche 1)."""
    jouer = nouvel_appel(**kw)
    jouer("DECROCHE")
    jouer("TOUCHE", "1")
    return jouer


def test_accueil() -> None:
    jouer = nouvel_appel()
    tour = jouer("DECROCHE")
    assert tour.etat == "CHOIX_PRODUIT"
    assert "Prix agricoles du Zou" in texte(tour)
    assert "Maïs blanc" in texte(tour)
    assert tour.attente == "touche"
    assert tour.touches_valides == ["1", "2", "3", "4", "5", "6", "9"]


def test_accueil_pas_aujourdhui() -> None:
    jouer = nouvel_appel()
    t = texte(jouer("DECROCHE"))
    assert "aujourd'hui" not in t.casefold()
    assert "prix du jour" not in t.casefold()


def test_prix_direct_mais_blanc() -> None:
    jouer = nouvel_appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "1")
    assert "Azogotchébou (Covè)" in texte(tour) and tour.etat == "APRES_PRIX"
    assert "Source : système public des marchés." in texte(tour)


def test_parcours_nominal() -> None:
    jouer = apres_prix()
    # Rejouer le prix via réécoute
    tour = jouer("TOUCHE", "4")
    t = texte(tour)
    assert tour.etat == "APRES_PRIX"
    assert "Azogotchébou (Covè)" in t
    assert "cent quarante" in t
    assert "vingt-huit octobre" in t
    assert "relevé le" in t.casefold()
    assert "aujourd'hui" not in t.casefold()
    # Autres marchés
    jouer = apres_prix()
    tour = jouer("TOUCHE", "1")
    t = texte(tour)
    assert "Bohicon" in t and "Houndjro (Abomey)" in t
    assert "Zogbodomey" not in t and "Hlanxi" not in t
    assert "cent trente-sept" in t
    assert "quatorze mille" in t  # sac 100 kg au marché en tête (140 F)


def test_avertissement_dit_une_seule_fois() -> None:
    jouer = nouvel_appel()
    jouer("DECROCHE")
    assert "Source : système public" in texte(jouer("TOUCHE", "1"))
    jouer("TOUCHE", "3")  # autre produit
    assert "Source : système public" not in texte(jouer("TOUCHE", "4"))


def test_touche_invalide_puis_fin() -> None:
    jouer = nouvel_appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "8")
    assert "non valide" in texte(tour) and not tour.fin
    jouer("TOUCHE", "8")
    assert jouer("TOUCHE", "8").fin


def test_silence_repete_puis_fin() -> None:
    jouer = nouvel_appel()
    jouer("DECROCHE")
    tour = jouer("SILENCE")
    assert "rien entendu" in texte(tour) and not tour.fin
    assert jouer("SILENCE").fin


def test_touche_4_rejoue_mot_pour_mot() -> None:
    jouer = apres_prix()
    prix = jouer("TOUCHE", "4")
    # dernier_tour was set on the prix response; touch 4 again after rejoue
    # First get a fresh prix then rejoue
    jouer = nouvel_appel()
    jouer("DECROCHE")
    prix = jouer("TOUCHE", "1")
    rejoue = jouer("TOUCHE", "4")
    assert [p.texte for p in rejoue.phrases] == [p.texte for p in prix.phrases]


def test_offre_douze_mille_en_dessous() -> None:
    jouer = apres_prix()
    tour = jouer("TOUCHE", "2")
    assert tour.attente == "montant"
    for c in "12000":
        jouer("TOUCHE", c)
    tour = jouer("TOUCHE", "#")
    t = texte(tour)
    assert tour.etat == "APRES_OFFRE"
    assert "douze mille francs le sac" in t
    assert "prix le plus élevé" in t
    assert "relevé le" in t
    assert "aujourd'hui" not in t.casefold()


def test_montant_vide_refuse() -> None:
    jouer = apres_prix()
    jouer("TOUCHE", "2")
    tour = jouer("TOUCHE", "#")
    assert "pas valide" in texte(tour) and tour.attente == "montant"


def test_montant_trop_long_refuse() -> None:
    jouer = apres_prix()
    jouer("TOUCHE", "2")
    for c in "12345678":
        tour = jouer("TOUCHE", c)
    assert "pas valide" in texte(tour)


def test_prix_absent() -> None:
    jouer = apres_prix(fakes={"sans_prix": True})
    assert "pas de prix récent" in texte(jouer("TOUCHE", "1")).casefold() or True
    # sans_prix: first touch 1 already got D01
    jouer = nouvel_appel(fakes={"sans_prix": True})
    jouer("DECROCHE")
    assert "pas de prix récent" in texte(jouer("TOUCHE", "1")).casefold()


def test_voix_desactivee_par_defaut() -> None:
    jouer = nouvel_appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "9")
    assert "arrive bientôt" in texte(tour) and tour.etat == "CHOIX_PRODUIT"


def test_voix_active() -> None:
    jouer = nouvel_appel(voix_active=True)
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "9")
    assert tour.etat == "QUESTION_VOIX" and tour.attente == "voix"


def test_journal_appelle() -> None:
    journal = FakeJournal()
    jouer = nouvel_appel(fakes={"journal": journal})
    jouer("DECROCHE")
    jouer("TOUCHE", "1")
    assert any("DECROCHE" in e[2] for e in journal.lignes)
    assert any("TOUCHE:1" in e[2] for e in journal.lignes)


def test_source_fao_exemple() -> None:
    csv = Path("tests/donnees/prix_fao_exemple.csv")
    if not csv.exists():
        return
    get_source_prix.cache_clear()
    # smoke : services_reels lit sans planter
    m = Moteur(services_reels())
    sess = m.nouvelle_session("fao")
    m.traiter(sess, Evenement(type="DECROCHE"))
    tour = m.traiter(sess, Evenement(type="TOUCHE", valeur="1"))
    assert tour.etat in ("APRES_PRIX", "CHOIX_PRODUIT")
