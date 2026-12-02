"""Propositions machine yoruba : jamais présentées comme validées."""

from __future__ import annotations

import re

from app.dialogue import textes_yo as TY


def test_tous_valide_false() -> None:
    for ident, entree in TY.FICHE_PAR_ID.items():
        assert entree["valide"] is False, ident
        assert not entree["yo_valide"], ident


def test_segments_yo_sans_chiffre_ni_francs() -> None:
    ids = list(TY._MENUS_YO) + [
        "E01",
        "E10",
        "S01",
        "N01",
        "F01",
        "D01",
        "D02",
        "O02",
        "O03",
        "X02",
        "CONCL_au-dessus",
        "CONCL_proche",
        "CONCL_en dessous",
    ]
    for ident in ids:
        for seg in TY.segments(ident, ["fr", "fon", "yo"]):
            if seg.langue != "yo":
                continue
            assert not re.search(r"\d", seg.texte), (ident, seg.texte)
            assert "francs" not in seg.texte.casefold()


def test_pas_de_prix_du_jour() -> None:
    brut = " ".join(
        e["texte_yo"] + " " + e["francais"] for e in TY.FICHE_PAR_ID.values()
    )
    assert "prix du jour" not in brut.casefold()
    for segs in TY._MENUS_YO.values():
        for s in segs:
            assert "prix du jour" not in s.texte.casefold()


def test_docstring_avertissement() -> None:
    doc = TY.__doc__ or ""
    assert "GÉNÉRÉ PAR MACHINE" in doc
    assert "relire" in doc.casefold()


def test_r10_menu_en_yo_provisoire() -> None:
    assert "R10" not in TY.YO_MANQUANT_FIXES
    assert "R10B" not in TY.YO_MANQUANT_FIXES
    segs = TY.segments("R10", ["fr", "fon", "yo"])
    assert any(s.langue == "yo" for s in segs)
    assert [s.texte for s in segs if s.langue == "fr"] == [
        "un",
        "deux",
        "trois",
        "quatre",
    ]
    segs_b = TY.segments("R10B", ["fr", "fon", "yo"])
    assert [s.texte for s in segs_b if s.langue == "fr"] == ["deux", "trois", "quatre"]
