"""Parcours court : produit direct, menus R10/R11, offre résumée, barge-in."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from app.dialogue.adaptateurs.twilio import tour_vers_twiml
from app.dialogue import textes_fr as T
from app.dialogue.moteur import Evenement, Moteur, Services
from app.services.calculs import comparer_offre_marches, vers_100kg
from app.services.source_prix import ORDRE_MARCHES
from tests.fakes import services_fakes


def texte(tour) -> str:
    return " ".join(p.texte for p in tour.phrases)


def ids(tour) -> list[str]:
    return [p.id for p in tour.phrases]


def mots(s: str) -> int:
    return len(s.replace(".", " ").replace(",", " ").split())


def appel(**kw):
    fakes_kw = kw.pop("fakes", {})
    transport = kw.pop("transport", False)
    services = services_fakes(**fakes_kw)
    if transport:
        services = _services_transport(**fakes_kw)
    moteur = Moteur(services, **kw)
    sess = moteur.nouvelle_session("pc")

    def jouer(type_: str, valeur: str | None = None):
        return moteur.traiter(sess, Evenement(type=type_, valeur=valeur))

    return jouer, sess


def _services_transport(**fakes_kw) -> Services:
    base = services_fakes(**fakes_kw)

    def offre(produit, montant_sac, marche=None, commune=None):
        liste = base.prix(produit)
        if not liste:
            return None
        offre_kg = float(montant_sac) / 100.0

        def transport(m):
            # 2 F/kg estimé vers chaque marché
            return {"cout_kg": 2.0, "statut": "estime"}

        if commune:
            marches = comparer_offre_marches(
                offre_kg,
                liste,
                ORDRE_MARCHES,
                marche_dit=marche,
                transport=transport,
            )
        else:
            marches = comparer_offre_marches(
                offre_kg, liste, ORDRE_MARCHES, marche_dit=marche
            )
        ref = next(c for c in marches if c["reference_kg"] is not None)
        return {
            "offre_kg": offre_kg,
            "reference_kg": ref["reference_kg"],
            "marche": ref["marche"],
            "date_releve": ref["date_releve"],
            "ecart_f": ref["ecart_f"],
            "ecart_pct": ref["ecart_pct"],
            "verdict": ref["verdict"],
            "marches": marches,
            "marche_dit": marche,
            "commune": commune,
        }

    return Services(
        prix=base.prix,
        offre=offre,
        question=base.question,
        transport_actif=True,
    )


def test_accueil_a10_p10() -> None:
    jouer, _ = appel()
    tour = jouer("DECROCHE")
    assert ids(tour)[:2] == ["A10", "P10"]
    assert tour.etat == "CHOIX_PRODUIT"
    assert tour.touches_valides == ["1", "2", "3", "4", "5", "6", "9"]
    for interdit in ("A01", "M01", "M02", "M03", "M04", "AV01", "AV02"):
        assert interdit not in ids(tour)


def test_prix_mais_blanc_avec_av10() -> None:
    jouer, _ = appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "1")
    assert ids(tour)[0] == "AV10"
    assert "cent quarante francs le kilo" in tour.phrases[1].texte
    assert "Azogotchébou (Covè)" in tour.phrases[1].texte
    assert "le plus élevé des 3 marchés" in tour.phrases[1].texte
    assert tour.phrases[2].texte == "Relevé le vingt-huit octobre."
    assert tour.etat == "APRES_PRIX"
    assert "R10" in ids(tour)


def test_av10_une_seule_fois() -> None:
    jouer, _ = appel()
    jouer("DECROCHE")
    assert "AV10" in ids(jouer("TOUCHE", "1"))
    # Autre produit : APRES_PRIX 3 → P10, puis 4 haricot blanc
    jouer("TOUCHE", "3")
    tour = jouer("TOUCHE", "4")
    assert "AV10" not in ids(tour)
    assert ids(tour)[0] == "DYN"  # prix en 1re phrase


def test_pas_de_prix_du_jour() -> None:
    for texte_fixe in T.TEXTES.values():
        assert "prix du jour" not in texte_fixe.casefold()
    jouer, _ = appel()
    jouer("DECROCHE")
    for t in ("1", "2", "3", "4", "5", "6"):
        tour = jouer("TOUCHE", t) if t == "1" else None
        if t == "1":
            assert "prix du jour" not in texte(tour).casefold()


def test_touches_produits_directs() -> None:
    jouer, sess = appel()
    jouer("DECROCHE")
    jouer("TOUCHE", "2")
    assert sess.produit == "mais jaune"
    jouer2, sess2 = appel()
    jouer2("DECROCHE")
    for touche, attendu in (
        ("4", "haricot blanc"),
        ("5", "haricot rouge"),
        ("6", "haricot noir"),
    ):
        jouer2, sess2 = appel()
        jouer2("DECROCHE")
        jouer2("TOUCHE", touche)
        assert sess2.produit == attendu


def test_autres_marches() -> None:
    jouer, _ = appel()
    jouer("DECROCHE")
    jouer("TOUCHE", "1")
    tour = jouer("TOUCHE", "1")
    t = texte(tour)
    assert "Bohicon" in t and "Houndjro (Abomey)" in t
    assert "Azogotchébou (Covè)" in t  # sac de cent kilos
    assert "cent trente-sept" in t  # 137 F Bohicon
    assert "R10B" in ids(tour)
    assert tour.touches_valides == ["2", "3", "4", "9"]


def test_egalite_pas_le_plus_eleve() -> None:
    egal = [
        {
            "marche": "Bohicon",
            "prix_fcfa": 100.0,
            "prix_kg": 100.0,
            "prix_100kg": vers_100kg(100.0),
            "date_releve": "2026-10-25",
        },
        {
            "marche": "Houndjro (Abomey)",
            "prix_fcfa": 100.4,
            "prix_kg": 100.4,
            "prix_100kg": vers_100kg(100.4),
            "date_releve": "2026-10-25",
        },
    ]

    def prix(_p):
        return list(egal)

    moteur = Moteur(Services(prix=prix, offre=lambda *a, **k: None))
    sess = moteur.nouvelle_session("eq")
    moteur.traiter(sess, Evenement(type="DECROCHE"))
    tour = moteur.traiter(sess, Evenement(type="TOUCHE", valeur="1"))
    assert "le plus élevé" not in texte(tour)


def test_offre_avec_transport_c10_puis_resume() -> None:
    jouer, sess = appel(transport=True)
    jouer("DECROCHE")
    jouer("TOUCHE", "1")  # prix
    jouer("TOUCHE", "2")  # offre
    assert "O10" in ids(jouer("TOUCHE", "1")) or sess.etat == "OFFRE_MONTANT"
    for c in "15000":
        jouer("TOUCHE", c)
    tour = jouer("TOUCHE", "#")
    assert "C10" in ids(tour)
    assert "C01" not in ids(tour)
    tour = jouer("TOUCHE", "1")  # Abomey
    t = texte(tour)
    assert "ce qui vous resterait" in t
    assert "Le mieux :" in t
    assert "transport estimé" in t
    assert "relevé le" in t
    assert tour.etat == "APRES_OFFRE"
    # 2e offre : pas de C10
    jouer("TOUCHE", "2")
    for c in "16000":
        jouer("TOUCHE", c)
    tour = jouer("TOUCHE", "#")
    assert "C10" not in ids(tour)
    assert "ce qui vous resterait" in texte(tour) or "prix le plus élevé" in texte(tour)


def test_offre_commune_autre_prix_eleve() -> None:
    jouer, _ = appel(transport=True)
    jouer("DECROCHE")
    jouer("TOUCHE", "1")
    jouer("TOUCHE", "2")
    for c in "15000":
        jouer("TOUCHE", c)
    jouer("TOUCHE", "#")
    tour = jouer("TOUCHE", "0")  # autre
    assert "prix le plus élevé" in texte(tour)
    assert "ce qui vous resterait" not in texte(tour)


def test_voix_touche_9() -> None:
    jouer, _ = appel(voix_active=True, fakes={"question": lambda v: {"erreur": "vide"}})
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "9")
    assert "X10" in ids(tour)
    assert tour.attente == "voix"


def test_voix_desactivee_v05_p10() -> None:
    jouer, _ = appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "9")
    assert ids(tour)[:2] == ["V05", "P10"]


def test_touche_3_est_soja_pas_voix() -> None:
    jouer, sess = appel(voix_active=True)
    jouer("DECROCHE")
    jouer("TOUCHE", "3")
    assert sess.produit == "soja"
    assert sess.etat == "APRES_PRIX"


def test_barge_in_touches_valides() -> None:
    jouer, sess = appel(transport=True)
    tour = jouer("DECROCHE")
    assert tour.interruptible is True
    for t in tour.touches_valides:
        # chaque touche valide ne doit pas finir en erreur fatale au 1er essai
        jouer2, _ = appel(transport=True)
        jouer2("DECROCHE")
        r = jouer2("TOUCHE", t)
        assert not r.fin or r.etat == "FIN"
        assert "E10" not in ids(r) or t not in ["1", "2", "3", "4", "5", "6", "9"]

    # chiffre pendant O10 démarre le montant
    jouer, sess = appel()
    jouer("DECROCHE")
    jouer("TOUCHE", "1")
    jouer("TOUCHE", "2")
    assert sess.etat == "OFFRE_MONTANT"
    jouer("TOUCHE", "1")
    assert sess.montant == "1"

    fin = jouer("RACCROCHE")
    assert fin.interruptible is False


def test_tour_vers_twiml() -> None:
    touche = {
        "attente": "touche",
        "delai_s": 6,
        "phrases": [{"audio": "/audio/A10.wav"}],
    }
    xml = tour_vers_twiml(touche, "https://ex.test", "/twilio/suite")
    root = ET.fromstring(xml)
    gather = root.find("Gather")
    assert gather is not None
    assert gather.get("numDigits") == "1"
    assert gather.find("Play") is not None

    montant = {
        "attente": "montant",
        "delai_s": 6,
        "phrases": [{"audio": "/audio/O10.wav"}],
    }
    xml = tour_vers_twiml(montant, "https://ex.test", "/a")
    gather = ET.fromstring(xml).find("Gather")
    assert gather.get("finishOnKey") == "#"
    assert gather.get("numDigits") is None

    voix = {
        "attente": "voix",
        "delai_s": 8,
        "phrases": [{"audio": "/audio/X10.wav"}],
    }
    xml = tour_vers_twiml(voix, "https://ex.test", "/a")
    root = ET.fromstring(xml)
    assert root.find("Record") is not None
    assert root.find("Play") is not None

    fin = {"attente": "fin", "phrases": [{"audio": "/audio/F01.wav"}]}
    xml = tour_vers_twiml(fin, "https://ex.test", "/a")
    assert ET.fromstring(xml).find("Hangup") is not None


@pytest.mark.parametrize(
    "cle",
    ["A10", "R10", "R10B", "R11", "O10", "X10", "AV10"],
)
def test_textes_courts(cle: str) -> None:
    assert mots(T.TEXTES[cle]) <= 15


def test_premiere_phrase_prix_courte() -> None:
    jouer, _ = appel()
    jouer("DECROCHE")
    tour = jouer("TOUCHE", "1")
    phrase_prix = next(p for p in tour.phrases if p.id == "DYN")
    assert mots(phrase_prix.texte) <= 18
