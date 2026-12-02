"""Offre comparée au prix de détail des 3 marchés (touche 2 et touche 3)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.dialogue.moteur import Evenement, Moteur
from app.dialogue.services_prix import services_reels
from app.services.calculs import comparer_offre_marches, marche_prix_le_plus_eleve
from app.services.source_prix import ORDRE_MARCHES, get_source_prix
from tests.fakes import PRIX, services_fakes

BOHICON, HOUNDJRO, COVE = ORDRE_MARCHES


def texte(tour) -> str:
    return " ".join(p.texte for p in tour.phrases)


def _est_choix_produit(tour) -> bool:
    return tour.etat == "CHOIX_PRODUIT" or any(
        p.id in ("P00", "P10") for p in tour.phrases
    )


def _est_reponse_offre(tour) -> bool:
    if any(p.id == "D01" for p in tour.phrases):
        return True
    if tour.etat != "APRES_OFFRE":
        return False
    return any(
        "l'offre est" in p.texte.casefold()
        or "prix le plus élevé" in p.texte.casefold()
        for p in tour.phrases
    )


def _naviguer(
    moteur, produit_touche: str, action: str, *, montant: str = "", voix=None
):
    """Décroche puis suit les états jusqu'à la réponse d'offre (parcours court)."""
    sess = moteur.nouvelle_session("o3")

    def jouer(type_, valeur=None):
        return moteur.traiter(sess, Evenement(type=type_, valeur=valeur))

    tour = jouer("DECROCHE")
    for _ in range(20):
        if _est_reponse_offre(tour):
            return tour
        if tour.etat == "CHOIX_PRODUIT":
            if action == "9" or action == "3":
                # Voix : touche 9 (l'ancien 3)
                tour = jouer("TOUCHE", "9")
            else:
                tour = jouer("TOUCHE", produit_touche)
        elif tour.etat == "APRES_PRIX" and action == "2":
            tour = jouer("TOUCHE", "2")
        elif tour.etat == "OFFRE_MONTANT":
            for c in montant + "#":
                tour = jouer("TOUCHE", c)
        elif tour.etat == "QUESTION_VOIX":
            tour = jouer("VOIX", voix)
        elif tour.etat == "CHOIX_VARIETE":
            tour = jouer("TOUCHE", "1")
        elif tour.etat == "CHOIX_COMMUNE":
            tour = jouer("TOUCHE", "0")
        else:
            raise AssertionError(f"état inattendu : {tour.etat} — {texte(tour)}")
    raise AssertionError("pas de réponse d'offre")


def phrases_offre(tour) -> list[str]:
    """Phrases dynamiques de la réponse d'offre (parcours court)."""
    return [p.texte for p in tour.phrases if p.id == "DYN"]


def touche2(produit_touche: str, montant: str, **fakes_kw):
    return _naviguer(
        Moteur(services_fakes(**fakes_kw)), produit_touche, "2", montant=montant
    )


def touche3(reponse: dict, produit_touche: str = "1"):
    moteur = Moteur(services_fakes(question=lambda v: reponse), voix_active=True)
    return _naviguer(moteur, produit_touche, "9", voix="q.wav")


def offre_voix(
    famille="mais", variete="blanc", marche=None, montant=15000, unite="100kg"
):
    return {
        "erreur": None,
        "texte": "…",
        "intention": "juger_offre",
        "famille": famille,
        "variete": variete,
        "marche": marche,
        "montant": montant,
        "unite": unite,
    }


def sans_mots_interdits(t: str) -> None:
    bas = t.casefold()
    assert (
        "prix du jour" not in bas
        and "aujourd'hui" not in bas
        and "transport" not in bas
    )


# ---------- calcul ----------
def test_comparer_trois_marches_ordre_et_verdicts() -> None:
    res = comparer_offre_marches(135.0, PRIX["mais"], ORDRE_MARCHES)
    assert [c["marche"] for c in res] == [BOHICON, HOUNDJRO, COVE]
    # 135 vs 137,36 → proche ; vs 128,57 → +5,0 % au-dessus ; vs 140 → proche
    assert [c["verdict"] for c in res] == ["proche", "au-dessus", "proche"]


def test_comparer_marche_manquant_jamais_invente() -> None:
    res = comparer_offre_marches(400.0, PRIX["soja"], ORDRE_MARCHES)
    assert [c["marche"] for c in res] == [BOHICON, HOUNDJRO, COVE]
    assert res[0]["reference_kg"] == 407.0
    assert res[1]["reference_kg"] is None and res[2]["reference_kg"] is None
    assert res[1]["verdict"] is None


def test_comparer_marche_dit_en_premier() -> None:
    res = comparer_offre_marches(135.0, PRIX["mais"], ORDRE_MARCHES, marche_dit=COVE)
    assert [c["marche"] for c in res] == [COVE, BOHICON, HOUNDJRO]


def test_prix_le_plus_eleve() -> None:
    res = comparer_offre_marches(135.0, PRIX["mais"], ORDRE_MARCHES)
    assert marche_prix_le_plus_eleve(res) == COVE
    # Un seul marché avec prix : pas de synthèse.
    assert (
        marche_prix_le_plus_eleve(
            comparer_offre_marches(400.0, PRIX["soja"], ORDRE_MARCHES)
        )
        is None
    )
    # Égalité au franc : pas de synthèse.
    egal = [
        {"marche": "A", "reference_kg": 140.2},
        {"marche": "B", "reference_kg": 139.9},
    ]
    assert marche_prix_le_plus_eleve(egal) is None


# ---------- touche 2 (parcours court : résumé) ----------
def test_touche2_trois_marches_annonces() -> None:
    tour = touche2("1", "13500")  # maïs, 13 500 F les 100 kg → réponse en sac
    phrases = phrases_offre(tour)
    assert any("treize mille cinq cents francs le sac" in p for p in phrases)
    assert any("prix le plus élevé" in p for p in phrases)
    assert any("Azogotchébou (Covè)" in p and "relevé le" in p for p in phrases)
    assert tour.etat == "APRES_OFFRE"
    t = texte(tour)
    sans_mots_interdits(t)
    # Détail complet disponible à la touche 1
    assert "R11" in [p.id for p in tour.phrases]


def test_touche2_marches_sans_prix_signales() -> None:
    tour = touche2("3", "35000")  # soja (touche 3) : seul Bohicon a un prix
    t = texte(tour)
    assert "prix le plus élevé" in t or "Bohicon" in t
    assert "relevé le" in t.casefold()
    sans_mots_interdits(t)


def test_touche2_aucun_prix_d01() -> None:
    tour = touche2("1", "12000", sans_prix=True)
    ids = [p.id for p in tour.phrases]
    assert "D01" in ids
    assert not any(p.texte.startswith("À ") for p in tour.phrases)


# ---------- touche 9 / voix (parcours court) ----------
def test_touche3_offre_trois_marches_sans_marche_dit() -> None:
    tour = touche3(offre_voix(montant=15000, unite="100kg"))
    phrases = phrases_offre(tour)
    assert any("quinze mille francs le sac" in p for p in phrases)
    assert any("prix le plus élevé" in p or "Azogotchébou" in p for p in phrases)
    assert any("relevé le" in p for p in phrases)
    sans_mots_interdits(texte(tour))


def test_touche3_marche_dit_en_premier() -> None:
    tour = touche3(offre_voix(marche=COVE, montant=125, unite="kg"))
    phrases = phrases_offre(tour)
    assert any("cent vingt-cinq francs le kilo" in p for p in phrases)
    assert any("Azogotchébou (Covè)" in p for p in phrases)
    sans_mots_interdits(texte(tour))


def test_touche3_marche_dit_qui_n_est_pas_le_meilleur() -> None:
    """Verdict face au marché qui rapporte le plus (résumé parcours court)."""
    tour = touche3(offre_voix(marche=HOUNDJRO, montant=125, unite="kg"))
    phrases = phrases_offre(tour)
    assert any("cent vingt-cinq francs le kilo" in p for p in phrases)
    assert any("Azogotchébou (Covè)" in p or "prix le plus élevé" in p for p in phrases)


def test_touche3_marche_dit_sans_prix_annonce_puis_autres() -> None:
    tour = touche3(
        offre_voix(famille="soja", variete=None, marche=COVE, montant=400, unite="kg"),
        produit_touche="3",
    )
    t = texte(tour)
    # Marché dit sans prix → D02 puis résumé du marché en tête (Bohicon).
    assert "pas de prix récent" in t.casefold() or "Bohicon" in t
    assert "relevé le" in t.casefold()


# ---------- source réelle (CSV d'exemple) et API ----------
def test_services_reels_offre_trois_marches() -> None:
    get_source_prix.cache_clear()
    o = services_reels().offre("mais", 15000)
    assert [c["marche"] for c in o["marches"]] == [BOHICON, HOUNDJRO, COVE]
    assert o["marche"] == BOHICON  # champs historiques inchangés
    assert all(c["reference_kg"] is None or c["date_releve"] for c in o["marches"])


def test_post_api_offre_renvoie_les_marches() -> None:
    from app.main import app

    with TestClient(app) as client:
        r = client.post(
            "/api/offre", json={"produit": "Maïs Blanc", "montant_sac": 15000}
        )
    data = r.json()
    assert data["disponible"] is True and data["marche"] == BOHICON
    assert [c["marche"] for c in data["marches"]][0] == BOHICON
    assert {c["marche"] for c in data["marches"]} == set(ORDRE_MARCHES)
