"""54 cas du script touche3 + marché espacé « a zo go cé bu »."""

from __future__ import annotations

import pytest

from app.ia.fon.mots_cles_fon import reperer

CAS = [
    # Confirmés / fiche / JML
    (
        "ayikún",
        {"produit": "haricot", "variete": None, "marche": None, "relance": None},
    ),
    ("Ayikún wěwé", {"produit": "haricot", "variete": "blanc", "relance": None}),
    ("ayikun wewe", {"produit": "haricot", "variete": "blanc"}),
    ("Ayikún wiwi", {"produit": "haricot", "variete": "noir"}),
    ("Ayikún vɔvɔ", {"produit": "haricot", "variete": "rouge"}),
    ("agbadé", {"produit": "maïs"}),
    ("Agbadé wěwé", {"produit": "maïs", "variete": "blanc"}),
    ("Agbadé koklójónɔ", {"produit": "maïs", "variete": "jaune"}),
    ("agbadé koklójó", {"produit": "maïs", "variete": "jaune"}),
    ("soja", {"produit": "soja"}),
    ("sojá", {"produit": "soja"}),
    ("Sóyá", {"produit": "soja"}),
    ("soya", {"produit": "soja"}),
    # Marchés
    ("ayikún ɖo Bowikɔn", {"produit": "haricot", "marche": "Bohicon"}),
    ("agbadé ɖo Bohicon", {"produit": "maïs", "marche": "Bohicon"}),
    ("sojá ɖo Houndjro", {"produit": "soja", "marche": "Houndjro"}),
    ("ayikún ɖo Azogotcebu", {"produit": "haricot", "marche": "Azogotchébou"}),
    ("Bohikɔn", {"produit": None, "marche": "Bohicon", "relance": "PRODUIT"}),
    ("Hunjlo", {"produit": None, "marche": "Houndjro", "relance": "PRODUIT"}),
    # JML
    (
        "Un mɔ ayikún wěwé, é sukpɔ́ tawun bɔ è wún dó alɔ mɛ.",
        {"produit": "haricot", "variete": "blanc"},
    ),
    ("Agbadé mimɛ ɖíe.", {"produit": "maïs"}),
    (
        "Ayikún wɛ a, kabǐ sojá wɛ a, kabǐ abɔkún wɛ a ?",
        {"produits": ["haricot", "soja"], "relance": "AMBIGU", "ambigu": True},
    ),
    (
        'Mɔ̌to éé nɔ sɔ́ mɛ ɖo "Bohicon" ɔ́.',
        {"marche": "Bohicon", "relance": "PRODUIT"},
    ),
    ("Gali sáki ayizɛ́n", {"produit": None, "relance": "RIEN"}),
    (
        "Un nɔ yi axi taatagbe hwelɛ́kɔ tɛgbɛ bó nɔ́ xɔ agbadé.",
        {"produit": "maïs"},
    ),
    # Composés
    ("ayikúnlinfín", {"produit": "haricot"}),
    ("agbadelinfín", {"produit": "maïs"}),
    ("sojálinfín", {"produit": "soja"}),
    # Typos ASR
    ("ayikum", {"produit": "haricot"}),
    ("agbate", {"produit": "maïs"}),
    ("bohicom", {"produit": None, "marche": "Bohicon", "relance": "PRODUIT"}),
    # Couleur seule
    ("wěwé", {"produit": None, "variete": None, "relance": "RIEN"}),
    ("wiwi", {"produit": None, "variete": None, "relance": "RIEN"}),
    ("vɔvɔ", {"produit": None, "variete": None, "relance": "RIEN"}),
    ("kokló", {"produit": None, "variete": None, "relance": "RIEN"}),
    ("koklo", {"produit": None, "variete": None, "relance": "RIEN"}),
    # Abomey
    ("ayikún ɖo Abomey", {"produit": "haricot", "marche": "Houndjro"}),
    (
        'forfait ɖo "Abomey-Calavi"',
        {"produit": None, "marche": None, "relance": "RIEN"},
    ),
    ("abomɛ", {"produit": None, "marche": "Houndjro", "relance": "PRODUIT"}),
    # Covè
    ("agbadé ɖo Covè", {"produit": "maïs", "marche": "Azogotchébou"}),
    ("Kɔwé", {"produit": None, "marche": "Azogotchébou", "relance": "PRODUIT"}),
    ("akɔwé", {"produit": None, "marche": None, "relance": "RIEN"}),
    # Vide / FR
    ("", {"produit": None, "relance": "RIEN"}),
    ("bonjour le prix du haricot", {"produit": None, "relance": "RIEN"}),
    ("???", {"produit": None, "relance": "RIEN"}),
    ("agbadé wiwi", {"produit": "maïs", "variete": None}),
    # Mots coupés ASR
    ("xɔ agbá ɖé", {"produit": "maïs"}),
    ("kabǐ sú já wɛ a", {"produit": "soja"}),
    ("ɖo bɔ yí kɔn ɔ́", {"produit": None, "marche": "Bohicon", "relance": "PRODUIT"}),
    (
        "Ayikún wěwé ɖo bó wínkɔn",
        {"produit": "haricot", "variete": "blanc", "marche": "Bohicon"},
    ),
    ("Agbadé wě e", {"produit": "maïs", "variete": "blanc"}),
    ("bɔ è hun dó alɔ mɛ", {"produit": None, "marche": None, "relance": "RIEN"}),
    ("Bó wi tɔn", {"produit": None, "marche": None, "relance": "RIEN"}),
    ("azobó cé gbǔ", {"produit": None, "marche": None, "relance": "RIEN"}),
]


@pytest.mark.parametrize("texte,attendu", CAS)
def test_cas_historique(texte, attendu) -> None:
    r = reperer(texte)
    if "produit" in attendu:
        assert r.produit == attendu["produit"]
    if "variete" in attendu:
        assert r.variete == attendu["variete"]
    if "marche" in attendu:
        assert r.marche == attendu["marche"]
    if "relance" in attendu:
        assert r.relance == attendu["relance"]
    if "ambigu" in attendu:
        assert r.ambigu == attendu["ambigu"]
    if "produits" in attendu:
        assert r.produits == attendu["produits"]


def test_compte_54_cas() -> None:
    assert len(CAS) == 54


def test_marche_espace_azogotchebou() -> None:
    r = reperer("ayikún ɖo a zo go cé bu")
    assert r.produit == "haricot"
    assert r.marche == "Azogotchébou"
    assert r.relance is None


def test_sans_marche_ne_gagne_pas_azogo() -> None:
    # Les 54 cas sans marché restent sans marché (échantillon négatif).
    for texte, attendu in CAS:
        if attendu.get("marche"):
            continue
        r = reperer(texte)
        assert r.marche is None, texte
