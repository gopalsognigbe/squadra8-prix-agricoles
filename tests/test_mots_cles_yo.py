"""Mots-clés yoruba (propositions non validées) — sans modèle ASR."""

from __future__ import annotations

from app.ia.yo.mots_cles_yo import MARCHE_FAO, PRODUIT_MOTEUR, reperer


def test_ewa_funfun_bohicon() -> None:
    r = reperer("ẹ̀wà funfun ní Bohicon")
    assert r.produit == "haricot"
    assert r.variete == "blanc"
    assert r.marche == "Bohicon"
    assert MARCHE_FAO[r.marche] == "Bohicon"
    assert r.relance is None


def test_agbado_mais() -> None:
    r = reperer("àgbàdo")
    assert PRODUIT_MOTEUR.get(r.produit) == "mais"
    assert r.relance is None


def test_sans_produit_rien() -> None:
    r = reperer("ẹ̀mí rere")
    assert r.relance == "RIEN"
    assert r.produit is None


def test_deux_produits_ambigu() -> None:
    r = reperer("àgbàdo àti ẹ̀wà")
    assert r.relance == "AMBIGU"
