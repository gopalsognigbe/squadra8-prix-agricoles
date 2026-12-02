"""Phrases plus claires : accueil, unité du prix, verdict d'offre (retour de Gopal)."""

from __future__ import annotations

import csv
from pathlib import Path

from app.dialogue import textes_fr as T
from app.dialogue.moteur import Evenement, Moteur
from app.services.source_prix import ORDRE_MARCHES
from tests.fakes import services_fakes

BOHICON, HOUNDJRO, COVE = ORDRE_MARCHES


def _csv() -> dict[str, str]:
    with Path("app/voix/phrases.csv").open(encoding="utf-8-sig", newline="") as f:
        return {
            ligne["identifiant"]: ligne["texte"]
            for ligne in csv.DictReader(f, delimiter=";")
        }


# ---------- 1. accueil : les 3 marchés nommés ----------
def test_menu_nomme_les_trois_marches() -> None:
    for texte in (T.TEXTES["M01"], _csv()["M01"]):
        assert all(nom in texte for nom in ORDRE_MARCHES)
        assert texte.endswith("tapez 1.")


def test_decroche_parcours_court() -> None:
    """Accueil court : A10 + P10 (les 3 marchés restent dans M01, plus joué)."""
    moteur = Moteur(services_fakes())
    sess = moteur.nouvelle_session("c1")
    tour = moteur.traiter(sess, Evenement(type="DECROCHE"))
    ids = [p.id for p in tour.phrases]
    assert ids == ["A10", "P10"]
    assert "M01" not in ids
    assert all(nom in T.TEXTES["M01"] for nom in ORDRE_MARCHES)


def test_phrases_csv_garde_les_fins_de_ligne_crlf() -> None:
    brut = Path("app/voix/phrases.csv").read_bytes()
    assert brut.count(b"\r\n") == brut.count(b"\n")


# ---------- 2. unité : « prix au sac de cent kilos », plus « détail » ----------
def test_prix_au_kilo_puis_au_sac_sans_le_mot_detail() -> None:
    p = {
        "marche": BOHICON,
        "prix_kg": 137.36,
        "prix_fcfa": 137.36,
        "date_releve": "2026-10-25",
    }
    assert T.phrase_entete_prix("mais") == "Maïs blanc, prix au kilo."
    assert T.phrase_cent_kilos(p) == (
        "Prix au sac de cent kilos à Bohicon : "
        "environ treize mille sept cent trente-six francs."
    )


def test_reponse_prix_touche1_autres_marches_sans_detail() -> None:
    """APRES_PRIX touche 1 : autres marchés + sac de 100 kg, sans le mot « détail »."""
    moteur = Moteur(services_fakes())
    sess = moteur.nouvelle_session("c2")
    moteur.traiter(sess, Evenement(type="DECROCHE"))
    moteur.traiter(sess, Evenement(type="TOUCHE", valeur="1"))  # maïs blanc
    tour = moteur.traiter(sess, Evenement(type="TOUCHE", valeur="1"))  # autres
    t = " ".join(p.texte for p in tour.phrases)
    assert "détail" not in t.casefold()
    assert "Le sac de cent kilos à Azogotchébou (Covè)" in t
    assert all(nom in t for nom in (BOHICON, HOUNDJRO))


# ---------- 3. verdict d'offre ----------
def _c(marche, ref, net=None, verdict="proche", statut="estime"):
    c = {"marche": marche, "reference_kg": ref, "date_releve": "2026-10-25"}
    c["verdict"] = verdict
    if net is not None:
        c.update(net_kg=net, transport_kg=ref - net, statut_transport=statut)
    return c


def test_marche_le_plus_rentable_egalite_premier_dans_l_ordre() -> None:
    marches = [_c(BOHICON, 140.2), _c(HOUNDJRO, 120.0), _c(COVE, 139.9)]
    assert T.marche_le_plus_rentable(marches, None)["marche"] == BOHICON
    assert T.marche_le_plus_rentable([_c(COVE, None)], None) is None


def test_marche_le_plus_rentable_compare_apres_transport() -> None:
    marches = [_c(BOHICON, 140.0, net=130.0), _c(COVE, 138.0, net=135.0)]
    assert T.marche_le_plus_rentable(marches, "Zagnanado", "sac")["marche"] == COVE
    # Sans commune, le transport n'est pas compté.
    assert T.marche_le_plus_rentable(marches, None)["marche"] == BOHICON


def test_meilleur_choix_selon_les_trois_verdicts() -> None:
    c = _c(BOHICON, 137.36, net=135.36)
    c["verdict"] = "au-dessus"
    assert T.phrase_meilleur_choix(c, 150.0, "Bohicon", "sac") == (
        "Le meilleur choix pour vous : vendre à l'acheteur. "
        "Il paie plus que le marché, et vous évitez le transport et le déplacement."
    )
    c["verdict"] = "proche"
    assert T.phrase_meilleur_choix(c, 130.0, "Bohicon", "sac") == (
        "Le meilleur choix pour vous : vendre à l'acheteur. "
        "L'écart est petit, et vous évitez le transport et le déplacement."
    )
    c["verdict"] = "en dessous"
    assert T.phrase_meilleur_choix(c, 120.0, "Bohicon", "sac") == (
        "Le meilleur choix pour vous : vendre à Bohicon. "
        "Vous gagneriez environ mille cinq cent trente-six francs de plus par sac."
    )


def _offre(offre_kg, commune="Bohicon"):
    """Les 3 marchés du test, transport depuis Bohicon (200, 400, 700 F le sac)."""
    from app.services.calculs import comparer_offre_marches

    prix = [
        {"marche": BOHICON, "prix_kg": 137.36, "date_releve": "2026-10-25"},
        {"marche": HOUNDJRO, "prix_kg": 128.57, "date_releve": "2026-10-19"},
        {"marche": COVE, "prix_kg": 137.36, "date_releve": "2026-10-28"},
    ]
    couts = {BOHICON: 2.0, HOUNDJRO: 4.0, COVE: 7.0}
    marches = comparer_offre_marches(
        offre_kg,
        prix,
        ORDRE_MARCHES,
        transport=lambda m: {"cout_kg": couts[m], "statut": "estime"},
    )
    return {"offre_kg": offre_kg, "marches": marches, "commune": commune}


def test_conclusion_et_meilleur_choix_jamais_contradictoires() -> None:
    attendu = {
        "Cette offre est avantageuse pour vous.": "vendre à l'acheteur",
        "Cette offre est correcte.": "vendre à l'acheteur",
        "Cette offre est trop basse.": "vendre à Bohicon",
    }
    vus = set()
    for offre_sac in range(10000, 17001, 250):
        phrases = T.phrases_offre(_offre(offre_sac / 100), unite="sac")
        conclusion, choix = phrases[1], phrases[-1]
        assert attendu[conclusion] in choix, (offre_sac, conclusion, choix)
        vus.add(conclusion)
    assert vus == set(attendu)  # les trois verdicts sont couverts


def test_exemple_gopal_13000_depuis_bohicon() -> None:
    phrases = T.phrases_offre(_offre(130.0), unite="sac")
    assert phrases == [
        "L'acheteur propose treize mille francs le sac de cent kilos.",
        "Cette offre est correcte.",
        "Si vous vendez vous-même à Bohicon, le sac se vend treize mille sept cent "
        "trente-six francs, relevé le vingt-cinq octobre.",
        "Le transport depuis Bohicon coûte environ deux cents francs le sac, "
        "c'est une estimation.",
        "Il vous reste donc environ treize mille cinq cent trente-six francs par sac.",
        "Avec l'acheteur, vous gagnez cinq cent trente-six francs de moins.",
        "À Houndjro (Abomey), relevé le dix-neuf octobre, il vous reste environ "
        "douze mille quatre cent cinquante-sept francs après transport estimé : "
        "à peu près comme l'offre.",
        "À Azogotchébou (Covè), relevé le vingt-huit octobre, il vous reste environ "
        "treize mille trente-six francs après transport estimé : "
        "à peu près comme l'offre.",
        "Le meilleur choix pour vous : vendre à l'acheteur. "
        "L'écart est petit, et vous évitez le transport et le déplacement.",
    ]


def test_offre_trop_basse_conseille_le_marche() -> None:
    phrases = T.phrases_offre(_offre(120.0), unite="sac")
    assert phrases[1] == "Cette offre est trop basse."
    assert phrases[3:6] == [
        "Le transport depuis Bohicon coûte environ deux cents francs le sac, "
        "c'est une estimation.",
        "Il vous reste donc environ treize mille cinq cent trente-six francs par sac.",
        "Avec l'acheteur, vous gagnez mille cinq cent trente-six francs de moins.",
    ]
    assert phrases[-1] == (
        "Le meilleur choix pour vous : vendre à Bohicon. "
        "Vous gagneriez environ mille cinq cent trente-six francs de plus par sac."
    )


def test_detail_transport_verifie_et_estime() -> None:
    c = _c(BOHICON, 137.36, net=135.36, statut="verifie")
    verifie = T.phrases_offre_detail_marche(c, 130.0, "Bohicon", "sac")
    assert verifie == [
        "Si vous vendez vous-même à Bohicon, le sac se vend treize mille sept cent "
        "trente-six francs, relevé le vingt-cinq octobre.",
        "Le transport depuis Bohicon coûte environ deux cents francs le sac.",
        "Il vous reste donc environ treize mille cinq cent trente-six francs par sac.",
        "Avec l'acheteur, vous gagnez cinq cent trente-six francs de moins.",
    ]
    c["statut_transport"] = "estime"
    estime = T.phrases_offre_detail_marche(c, 130.0, "Bohicon", "sac")
    assert estime[1].endswith("le sac, c'est une estimation.")


def test_phrases_offre_ancien_format_sans_detail() -> None:
    o = {
        "offre_kg": 150.0,
        "reference_kg": 137.36,
        "marche": BOHICON,
        "date_releve": "2026-10-25",
        "verdict": "au-dessus",
    }
    phrases = T.phrases_offre(o, unite="kg")
    assert phrases[:2] == [
        "L'acheteur propose cent cinquante francs le kilo.",
        "Cette offre est avantageuse pour vous.",
    ]
    assert "Avec l'acheteur, vous gagnez treize francs de plus." in phrases
    assert phrases[-1] == (
        "Le meilleur choix pour vous : vendre à l'acheteur. "
        "Il paie plus que le marché, et vous évitez le déplacement."
    )
    assert not any("détail" in p or "transport" in p for p in phrases)
