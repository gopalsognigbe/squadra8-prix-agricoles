"""Propositions machine fon : glossaire confirmé, pas de validation inventée."""

from __future__ import annotations

import re

from app.dialogue import textes_fon as TF


def test_fiche_non_validee_si_fon_valide_vide() -> None:
    for ident, entree in TF.FICHE_PAR_ID.items():
        if not entree["fon_valide"]:
            assert entree["valide"] is False, ident


def test_glossaire_confirme_exact() -> None:
    assert TF.GLOSSAIRE_CONFIRME == {"haricot": "ayikún", "sac": "sáki"}


def test_caki_devient_saki() -> None:
    for entree in TF.FICHE_PAR_ID.values():
        assert "caki" not in entree["texte_fon"].casefold()
        assert "cáki" not in entree["texte_fon"]


def test_segments_fon_sans_chiffre_ni_francs() -> None:
    # Menus construits + IDs fiche utilisés hors menus à chiffres perdus.
    ids = list(TF._MENUS_FON) + [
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
        "V05",
    ]
    for ident in ids:
        for seg in TF.segments(ident, ["fr", "fon"]):
            if seg.langue != "fon":
                continue
            assert not re.search(r"\d", seg.texte), (ident, seg.texte)
            assert "francs" not in seg.texte.casefold()


def test_exporter_a_traduire(tmp_path) -> None:
    chemin = TF.exporter_a_traduire(tmp_path / "a_traduire.csv")
    brut = chemin.read_text(encoding="utf-8")
    assert "A10" in brut and "fon_manquant" in brut
    assert "PLUS_ELEVE" in brut
    assert "R10;" not in brut and "R10B;" not in brut


def test_r10_menu_en_fon_provisoire() -> None:
    """R10 / R10B : libellés fon + chiffres FR (comme P10), plus de repli français seul."""
    assert "R10" not in TF.FON_MANQUANT_FIXES
    assert "R10B" not in TF.FON_MANQUANT_FIXES
    segs = TF.segments("R10", ["fr", "fon"])
    assert any(s.langue == "fon" for s in segs)
    assert [s.texte for s in segs if s.langue == "fr"] == [
        "un",
        "deux",
        "trois",
        "quatre",
    ]
    segs_b = TF.segments("R10B", ["fr", "fon"])
    assert [s.texte for s in segs_b if s.langue == "fr"] == ["deux", "trois", "quatre"]
    assert all(s.langue in ("fon", "fr") for s in segs_b)
