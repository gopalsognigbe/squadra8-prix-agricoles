"""GÉNÉRÉ PAR MACHINE — À FAIRE RELIRE PAR UN LOCUTEUR YORUBA.

Propositions issues de fiche_yo.csv (NLLB). valide=False tant que yo_valide est vide.
Aucun texte yoruba n'est présenté comme validé.
"""

from __future__ import annotations

import csv
import logging
import sys
from pathlib import Path

from app.dialogue import textes_fr as T
from app.dialogue.moteur import Segment
from app.dialogue.nombres import date_en_lettres, en_lettres, francs
from app.services.source_prix import ORDRE_MARCHES

log = logging.getLogger(__name__)

FICHE = Path(__file__).resolve().parent / "yo" / "fiche_yo.csv"
EXPORT = Path(__file__).resolve().parent / "yo" / "a_traduire.csv"

# Propositions NON VALIDÉES (menus).
PROPOSITIONS_NON_VALIDEES = {
    "maïs": "àgbàdo",
    "haricot": "ẹ̀wà",
    "soja": "sọ́yà",
    "blanc": "funfun",
    "rouge": "pupa",
    "noir": "dúdú",
}

# Pas de graphie inventée : noms officiels pour la voix aussi.
GRAPHIES_VOIX = {
    "Bohicon": "Bohicon",
    "Houndjro (Abomey)": "Houndjro",
    "Azogotchébou (Covè)": "Azogotchébou",
}

CHIFFRES_FR = {
    1: "un",
    2: "deux",
    3: "trois",
    4: "quatre",
    5: "cinq",
    6: "six",
    7: "sept",
    8: "huit",
    9: "neuf",
    0: "zéro",
}

NOMS_LANGUE = {"fr": "Français", "fon": "Fɔngbe", "yo": "Yorùbá"}

LIBELLES_PRODUIT_YO = {
    "mais blanc": "àgbàdo funfun",
    "mais jaune": "Maïs jaune",  # pas de proposition → français
    "soja": "sọ́yà",
    "haricot blanc": "ẹ̀wà funfun",
    "haricot rouge": "ẹ̀wà pupa",
    "haricot noir": "ẹ̀wà dúdú",
    "mais": "àgbàdo funfun",
    "haricot": "ẹ̀wà funfun",
}

# Menus : libellé yo + chiffre en français (NLLB déforme les chiffres).
_MENUS_YO: dict[str, list[Segment]] = {
    "P10": [
        Segment(langue="yo", texte="àgbàdo funfun"),
        Segment(langue="fr", texte="un"),
        Segment(langue="fr", texte="Maïs jaune"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="yo", texte="sọ́yà"),
        Segment(langue="fr", texte="trois"),
        Segment(langue="yo", texte="ẹ̀wà funfun"),
        Segment(langue="fr", texte="quatre"),
        Segment(langue="yo", texte="ẹ̀wà pupa"),
        Segment(langue="fr", texte="cinq"),
        Segment(langue="yo", texte="ẹ̀wà dúdú"),
        Segment(langue="fr", texte="six"),
    ],
    "V10": [
        Segment(langue="yo", texte="funfun"),
        Segment(langue="fr", texte="un"),
        Segment(langue="fr", texte="Jaune"),
        Segment(langue="fr", texte="deux"),
    ],
    "V20": [
        Segment(langue="yo", texte="funfun"),
        Segment(langue="fr", texte="un"),
        Segment(langue="yo", texte="pupa"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="yo", texte="dúdú"),
        Segment(langue="fr", texte="trois"),
    ],
    # R10 / R10B : libellés yo provisoires (machine), chiffres en FR.
    "R10": [
        Segment(langue="yo", texte="Àwọn ọjà mìíràn"),
        Segment(langue="fr", texte="un"),
        Segment(langue="yo", texte="Ṣàyẹ̀wò ìtara"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="yo", texte="Ọjà mìíràn"),
        Segment(langue="fr", texte="trois"),
        Segment(langue="yo", texte="Tún gbọ́"),
        Segment(langue="fr", texte="quatre"),
    ],
    "R10B": [
        Segment(langue="yo", texte="Ṣàyẹ̀wò ìtara"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="yo", texte="Ọjà mìíràn"),
        Segment(langue="fr", texte="trois"),
        Segment(langue="yo", texte="Tún gbọ́"),
        Segment(langue="fr", texte="quatre"),
    ],
}

# Menus à chiffres / parcours court : dit en français (NLLB déforme les chiffres),
# comme FON_MANQUANT. P10/V10/V20/R10/R10B ont des menus construits à part.
YO_MANQUANT_FIXES = [
    "A10",
    "AV10",
    "O10",
    "C10",
    "R11",
    "X10",
    "E10",
    "L10",
]


def _charger_fiche() -> dict[str, dict]:
    """id → {francais, proposition, yo_valide, valide, remarque, texte_yo}."""
    out: dict[str, dict] = {}
    if not FICHE.exists():
        log.warning("Fiche yo absente : %s", FICHE)
        return out
    with FICHE.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            ident = (row.get("id") or "").strip()
            if not ident:
                continue
            prop = (row.get("proposition_machine") or "").strip().strip('"')
            valide_txt = (row.get("yo_valide") or "").strip()
            out[ident] = {
                "francais": (row.get("francais") or "").strip(),
                "proposition": prop,
                "yo_valide": valide_txt,
                "valide": bool(valide_txt),
                "remarque": (row.get("remarque") or "").strip(),
                "texte_yo": valide_txt if valide_txt else prop,
            }
    return out


FICHE_PAR_ID = _charger_fiche()


def texte_fiche(identifiant: str) -> tuple[str, bool]:
    """(texte yo, valide). valide=True seulement si colonne yo_valide remplie."""
    entree = FICHE_PAR_ID.get(identifiant)
    if not entree or not entree["texte_yo"]:
        return "", False
    return entree["texte_yo"], entree["valide"]


def segments(identifiant: str, langues: list[str] | None = None) -> list[Segment]:
    """Segments pour une phrase fixe. Liste vide = yo_manquant (repli FR)."""
    if identifiant == "L10":
        return segments_l10(langues or ["fr", "fon", "yo"])
    if identifiant in _MENUS_YO:
        return list(_MENUS_YO[identifiant])
    # XR1 : pas de phrase yo inventée — réutilise N01 de la fiche.
    if identifiant == "XR1":
        return segments("N01", langues)
    if identifiant in YO_MANQUANT_FIXES:
        return []
    texte, _valide = texte_fiche(identifiant)
    if not texte and identifiant == "E10":
        texte, _valide = texte_fiche("E01")
    if not texte:
        return []
    return [Segment(langue="yo", texte=texte)]


def segments_l10(langues: list[str]) -> list[Segment]:
    """L10 : « Français, un. Fɔngbe, deux. Yorùbá, trois. »"""
    segs: list[Segment] = []
    for i, code in enumerate(langues, start=1):
        nom = NOMS_LANGUE.get(code, code)
        chiffre = CHIFFRES_FR.get(i, str(i))
        if code == "fr":
            segs.append(Segment(langue="fr", texte=f"{nom}, {chiffre}."))
        else:
            segs.append(Segment(langue=code, texte=nom))  # type: ignore[arg-type]
            segs.append(Segment(langue="fr", texte=f"{chiffre}."))
    return segs


def affichage_yo(identifiant: str, langues: list[str] | None = None) -> str | None:
    segs = segments(identifiant, langues)
    if not segs:
        return None
    return " ".join(s.texte for s in segs)


def _graphie(marche: str) -> str:
    return GRAPHIES_VOIX.get(marche, marche)


def _libelle_produit(produit: str) -> tuple[str, str]:
    """(langue, texte) — maïs jaune reste en français."""
    if produit == "mais jaune":
        return "fr", "Maïs jaune"
    lib = LIBELLES_PRODUIT_YO.get(produit, T.NOMS_PRODUITS.get(produit, produit))
    if produit == "mais jaune" or lib == "Maïs jaune":
        return "fr", lib
    return "yo", lib


def gabarit_prix_resume(
    produit: str,
    prix_kg: int,
    marche: str,
    date: str,
    n_marches: int = 1,
    en_tete: bool = False,
) -> list[Segment]:
    # date : dite une seule fois via gabarit_releve (comme en FR / fon).
    _ = (date, n_marches, en_tete)
    lang, lib = _libelle_produit(produit)
    return [
        Segment(langue=lang, texte=lib),  # type: ignore[arg-type]
        Segment(
            langue="fr",
            texte=f"{en_lettres(prix_kg)} {francs(prix_kg)} le kilo",
        ),
        Segment(langue="fr", texte=f"à {_graphie(marche)}"),
    ]


def gabarit_releve(date: str) -> list[Segment]:
    return [Segment(langue="fr", texte=f"Relevé le {date_en_lettres(date)}.")]


def gabarit_autre_marche(marche: str, prix: int, date: str) -> list[Segment]:
    return [
        Segment(langue="fr", texte=_graphie(marche)),
        Segment(
            langue="fr",
            texte=f"{en_lettres(prix)} {francs(prix)}, relevé le {date_en_lettres(date)}.",
        ),
    ]


def gabarit_sac_100kg(marche: str, prix: int) -> list[Segment]:
    return [
        Segment(langue="fr", texte="Le sac de cent kilos"),
        Segment(langue="fr", texte=f"à {_graphie(marche)}"),
        Segment(langue="fr", texte=f": {en_lettres(prix)} {francs(prix)}."),
    ]


def gabarit_offre_j1(
    montant: int,
    unite_court: str,
    verdict: str,
    avec_net: bool,
) -> list[Segment]:
    cle = f"CONCL_{verdict}" if verdict else "CONCL_proche"
    concl, _ = texte_fiche(cle)
    prep_fr = {
        True: {
            "au-dessus": "au-dessus de ce qui vous resterait",
            "proche": "proche de ce qui vous resterait",
            "en dessous": "en dessous de ce qui vous resterait",
        },
        False: {
            "au-dessus": "au-dessus du prix le plus élevé",
            "proche": "proche du prix le plus élevé",
            "en dessous": "en dessous du prix le plus élevé",
        },
    }[avec_net].get(verdict or "proche", "proche du prix le plus élevé")
    segs = [
        Segment(
            langue="fr",
            texte=f"{en_lettres(montant)} {francs(montant)} {unite_court} : {prep_fr}.",
        )
    ]
    if concl:
        segs.append(Segment(langue="yo", texte=concl))
    return segs


def gabarit_offre_j2(
    marche: str,
    montant: int,
    date: str,
    *,
    avec_net: bool,
    transport_estime: bool = False,
) -> list[Segment]:
    if avec_net:
        estime = ", transport estimé" if transport_estime else ""
        return [
            Segment(langue="fr", texte="Le mieux :"),
            Segment(langue="fr", texte=_graphie(marche)),
            Segment(
                langue="fr",
                texte=(
                    f", il vous resterait {en_lettres(montant)} {francs(montant)}"
                    f"{estime}, relevé le {date_en_lettres(date)}."
                ),
            ),
        ]
    return [
        Segment(langue="fr", texte=f"{en_lettres(montant)} {francs(montant)}"),
        Segment(langue="fr", texte=f"à {_graphie(marche)}"),
        Segment(langue="fr", texte=f", relevé le {date_en_lettres(date)}."),
    ]


def gabarit_offre_detail(
    marche: str, ref: int, date: str, unite_court: str
) -> list[Segment]:
    return [
        Segment(langue="fr", texte=_graphie(marche)),
        Segment(
            langue="fr",
            texte=(
                f": {en_lettres(ref)} {francs(ref)} {unite_court}, "
                f"relevé le {date_en_lettres(date)}."
            ),
        ),
    ]


GABARITS = {
    "prix_resume": gabarit_prix_resume,
    "releve": gabarit_releve,
    "autre_marche": gabarit_autre_marche,
    "sac_100kg": gabarit_sac_100kg,
    "offre_j1": gabarit_offre_j1,
    "offre_j2": gabarit_offre_j2,
    "offre_detail": gabarit_offre_detail,
}


def ids_yo_manquant() -> list[str]:
    return list(YO_MANQUANT_FIXES) + ["PROD_mais_jaune"]


def exporter_a_traduire(chemin: Path = EXPORT) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "francais", "proposition_machine", "yo_valide", "remarque"])
        w.writerow(
            [
                "PROD_mais_jaune",
                "Maïs jaune",
                "",
                "",
                "pas de proposition yoruba — dit en français",
            ]
        )
        w.writerow(
            [
                "PLUS_ELEVE",
                "le plus élevé des N marchés",
                "",
                "",
                "ne pas inventer ; absent des gabarits yo",
            ]
        )
        for marche in ORDRE_MARCHES:
            w.writerow(
                [
                    f"MARCHE_{marche}",
                    marche,
                    GRAPHIES_VOIX.get(marche, marche),
                    "",
                    "noms officiels (pas de graphie yo inventée)",
                ]
            )
    return chemin


def main() -> None:
    if "--exporter" in sys.argv:
        print(f"export : {exporter_a_traduire()}")
        return
    print("Usage : python -m app.dialogue.textes_yo --exporter")


if __name__ == "__main__":
    main()
