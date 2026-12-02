"""Petit menu après chaque réponse (R10/R11), unité de l'offre (kilo ou sac)."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pytest

from app.dialogue import textes_fr as T
from app.dialogue.moteur import Evenement, Moteur
from app.dialogue.nombres import en_lettres
from app.dialogue.question_voix import _fusionner
from app.dialogue.services_prix import services_reels
from app.services.source_prix import get_source_prix
from tests.fakes import services_fakes


@pytest.fixture(autouse=True)
def csv_transport(tmp_path, monkeypatch):
    copie = tmp_path / "couts_transport.csv"
    shutil.copy(Path("data/transport/couts_transport.csv"), copie)
    monkeypatch.setenv("TRANSPORT_CSV", str(copie))
    get_source_prix.cache_clear()


def texte(tour) -> str:
    return " ".join(p.texte for p in tour.phrases)


def appel(services=None, voix=False):
    moteur = Moteur(services or services_reels(), voix_active=voix)
    sess = moteur.nouvelle_session("mu")

    def jouer(type_, valeur=None):
        return moteur.traiter(sess, Evenement(type=type_, valeur=valeur))

    jouer("DECROCHE")
    return jouer, sess


def offre_touche2(jouer, montant="13000", commune="7"):
    """Produit 1 → prix → 2 offre → montant → commune."""
    jouer("TOUCHE", "1")  # maïs blanc
    jouer("TOUCHE", "2")  # juger offre
    for c in montant + "#":
        tour = jouer("TOUCHE", c)
    if tour.etat == "CHOIX_COMMUNE":
        tour = jouer("TOUCHE", commune)
    return tour


# ---------- menu de retour ----------
def test_r01_n_existe_plus():
    assert "R01" not in T.TEXTES
    with Path("app/voix/phrases.csv").open(encoding="utf-8-sig") as f:
        assert "R01" not in [
            ligne["identifiant"] for ligne in csv.DictReader(f, delimiter=";")
        ]


def test_apres_une_reponse_le_petit_menu_est_annonce():
    jouer, _ = appel()
    tour = offre_touche2(jouer)
    assert tour.phrases[-1].id == "R11"
    assert "Détail par marché" in texte(tour)
    assert tour.touches_valides == ["1", "2", "3", "4", "9"]
    assert tour.etat == "APRES_OFFRE"


def test_menu_apres_prix():
    jouer, _ = appel()
    tour = jouer("TOUCHE", "1")
    assert tour.phrases[-1].id == "R10"
    assert tour.etat == "APRES_PRIX"


def test_silence_apres_reponse_repete_le_menu():
    jouer, _ = appel()
    offre_touche2(jouer)
    tour = jouer("SILENCE")
    assert tour.phrases[0].id == "S01"
    assert any(p.id == "R11" for p in tour.phrases)


def test_touches_apres_offre_et_reecoute():
    jouer, sess = appel()
    reponse = offre_touche2(jouer)
    rejoue = jouer("TOUCHE", "4")
    assert [p.texte for p in rejoue.phrases] == [p.texte for p in reponse.phrases]
    assert jouer("TOUCHE", "3").etat == "CHOIX_PRODUIT"  # autre produit
    tour = jouer("TOUCHE", "1")  # maïs → prix
    assert "Maïs blanc" in texte(tour) and tour.etat == "APRES_PRIX"
    assert jouer("TOUCHE", "2").etat == "OFFRE_MONTANT"


# ---------- touche 2 : toujours en sac de 100 kg ----------
def test_touche2_en_sac_avec_transport():
    jouer, _ = appel()
    t = texte(offre_touche2(jouer))
    assert "treize mille francs le sac" in t
    assert "ce qui vous resterait" in t
    assert "transport estimé" in t
    assert "relevé le" in t.casefold()


def test_touche2_en_sac_sans_transport():
    jouer, _ = appel()
    t = texte(offre_touche2(jouer, commune="0"))
    assert "treize mille francs le sac" in t
    assert "prix le plus élevé" in t


def test_touche2_en_sac_services_fakes():
    jouer, _ = appel(services_fakes())
    t = texte(offre_touche2(jouer, montant="12000"))
    assert "douze mille francs le sac" in t
    assert "prix le plus élevé" in t


# ---------- voix : unité comprise ----------
def _voix(montant, unite, texte_q):
    services = services_reels()
    compris = {
        "intention": "juger_offre",
        "produit": "mais",
        "variete": "blanc",
        "marche": None,
        "montant_offre": montant,
        "unite_offre": unite,
    }
    services.question = lambda v: _fusionner(texte_q, compris)
    return appel(services, voix=True)


def test_touche3_au_kilo_repond_au_kilo():
    jouer, _ = _voix(150, "kg", "on me propose 150 francs le kilo de maïs blanc")
    jouer("TOUCHE", "9")
    tour = jouer("VOIX", "x")
    if tour.etat == "CHOIX_COMMUNE":
        tour = jouer("TOUCHE", "0")
    t = texte(tour)
    assert "cent cinquante francs le kilo" in t
    assert "prix le plus élevé" in t or "ce qui vous resterait" in t


def test_touche3_sac_de_100_kilos_repond_en_sac():
    jouer, _ = _voix(
        15000, "100kg", "on me propose 15000 le sac de 100 kilos de maïs blanc"
    )
    jouer("TOUCHE", "9")
    tour = jouer("VOIX", "x")
    if tour.etat == "CHOIX_COMMUNE":
        tour = jouer("TOUCHE", "7")
    assert "quinze mille francs le sac" in texte(tour)


def test_touche3_sac_confirme_100_kilos_repond_en_sac():
    jouer, _ = _voix(15000, "sac", "on me propose 15000 le sac de maïs blanc")
    jouer("TOUCHE", "9")
    assert jouer("VOIX", "x").etat == "CONFIRMER_SAC"
    tour = jouer("TOUCHE", "1")
    if tour.etat == "CHOIX_COMMUNE":
        tour = jouer("TOUCHE", "0")
    assert "quinze mille francs le sac" in texte(tour)


@pytest.mark.parametrize(
    "touche,fragment",
    [
        ("1", "cent cinquante francs le kilo"),
        ("2", "cent cinquante francs le sac"),
    ],
)
def test_choisir_unite(touche, fragment):
    jouer, sess = _voix(150, None, "on me propose 150 de maïs blanc")
    jouer("TOUCHE", "9")
    assert jouer("VOIX", "x").etat == "CHOISIR_UNITE"
    tour = jouer("TOUCHE", touche)
    if tour.etat == "CHOIX_COMMUNE":
        tour = jouer("TOUCHE", "0")
    assert fragment in texte(tour)


def test_unite_remise_a_zero_apres_la_reponse():
    jouer, sess = appel()
    offre_touche2(jouer)
    assert sess.unite_offre is None
    t = texte(offre_touche2(jouer))  # nouvelle offre au clavier : en sac
    assert "le sac" in t


def test_verdict_identique_kilo_et_sac():
    o = {
        "offre_kg": 150.0,
        "reference_kg": 137.36,
        "marche": "Bohicon",
        "date_releve": "2026-10-25",
        "verdict": "au-dessus",
        "marches": [
            {
                "marche": "Bohicon",
                "reference_kg": 137.36,
                "date_releve": "2026-10-25",
                "verdict": "au-dessus",
            }
        ],
    }
    kg = T.phrases_offre(o, unite="kg")
    sac = T.phrases_offre(o, unite="sac")
    assert "avantageuse" in kg[1] and "avantageuse" in sac[1]


def test_grands_nombres_en_lettres(n=13000, lettres="treize mille"):
    assert en_lettres(n) == lettres
