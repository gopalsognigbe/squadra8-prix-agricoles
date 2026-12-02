"""PROVISOIRE : propositions machine issues de fiche_courte_fon.csv,
NON VALIDÉES par un locuteur fon, sauf GLOSSAIRE_CONFIRME.
À remplacer après validation.
"""

from __future__ import annotations

import csv
import logging
import re
import sys
from pathlib import Path

from app.dialogue.moteur import Segment
from app.dialogue.nombres import date_en_lettres, en_lettres, francs
from app.dialogue import textes_fr as T
from app.services.source_prix import ORDRE_MARCHES

log = logging.getLogger(__name__)

FICHE = Path(__file__).resolve().parent / "fon" / "fiche_courte_fon.csv"
EXPORT = Path(__file__).resolve().parent / "fon" / "a_traduire.csv"

# Seules entrées confirmées par Gopal (locuteur).
GLOSSAIRE_CONFIRME = {"haricot": "ayikún", "sac": "sáki"}

# Propositions machine — NON VALIDÉES.
PROPOSITIONS_NON_VALIDEES = {
    "maïs": "agbadé",
    "blanc": "wěwé",
    "jaune": "koklójónɔ",
    "rouge": "vɔvɔ",
    "noir": "wiwi",
    "soja": "soja",
    "à (lieu)": "ɖo",
}

# Graphies pour la synthèse vocale uniquement (affichage = noms exacts FR).
GRAPHIES_VOIX = {
    "Bohicon": "bɔ yí kɔn",
    "Houndjro (Abomey)": "Houndjro",
    "Azogotchébou (Covè)": "a zo go cé bu",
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

LIBELLES_PRODUIT_FON = {
    "mais blanc": "Agbadé wěwé",
    "mais jaune": "Agbadé koklójónɔ",
    "soja": "Soja",
    "haricot blanc": "Ayikún wěwé",
    "haricot rouge": "Ayikún vɔvɔ",
    "haricot noir": "Ayikún wiwi",
    "mais": "Agbadé wěwé",
    "haricot": "Ayikún wěwé",
}

# Menus : libellé fon + chiffre en français (les propositions fiche perdent les chiffres).
_MENUS_FON: dict[str, list[Segment]] = {
    "P10": [
        Segment(langue="fon", texte="Agbadé wěwé"),
        Segment(langue="fr", texte="un"),
        Segment(langue="fon", texte="Agbadé koklójónɔ"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="fon", texte="Soja"),
        Segment(langue="fr", texte="trois"),
        Segment(langue="fon", texte="Ayikún wěwé"),
        Segment(langue="fr", texte="quatre"),
        Segment(langue="fon", texte="Ayikún vɔvɔ"),
        Segment(langue="fr", texte="cinq"),
        Segment(langue="fon", texte="Ayikún wiwi"),
        Segment(langue="fr", texte="six"),
    ],
    "V10": [
        Segment(langue="fon", texte="wěwé"),
        Segment(langue="fr", texte="un"),
        Segment(langue="fon", texte="koklójónɔ"),
        Segment(langue="fr", texte="deux"),
    ],
    "V20": [
        Segment(langue="fon", texte="wěwé"),
        Segment(langue="fr", texte="un"),
        Segment(langue="fon", texte="vɔvɔ"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="fon", texte="wiwi"),
        Segment(langue="fr", texte="trois"),
    ],
    # R10 / R10B : libellés provisoires (fiche M02/M04 + glossaire), chiffres en FR.
    "R10": [
        Segment(langue="fon", texte="Axi ɖevo lɛ́ɛ"),
        Segment(langue="fr", texte="un"),
        Segment(langue="fon", texte="Kpɔ́n nǔxɔtɔ́ sín akwɛ́"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="fon", texte="Nǔsisa ɖevo"),
        Segment(langue="fr", texte="trois"),
        Segment(langue="fon", texte="Lɛ́ vɔ́ ɖótó"),
        Segment(langue="fr", texte="quatre"),
    ],
    "R10B": [
        Segment(langue="fon", texte="Kpɔ́n nǔxɔtɔ́ sín akwɛ́"),
        Segment(langue="fr", texte="deux"),
        Segment(langue="fon", texte="Nǔsisa ɖevo"),
        Segment(langue="fr", texte="trois"),
        Segment(langue="fon", texte="Lɛ́ vɔ́ ɖótó"),
        Segment(langue="fr", texte="quatre"),
    ],
}

# ID du parcours court sans proposition dans la fiche → dit en français.
FON_MANQUANT_FIXES = [
    "A10",
    "AV10",
    "O10",
    "C10",
    "R11",
    "X10",
    "E10",
    "L10",
]

# À traduire : mention « le plus élevé des N marchés » (non inventée en fon).
NOTE_PLUS_ELEVE = "le plus élevé des N marchés (non traduit en fon)"


def _appliquer_glossaire(texte: str) -> str:
    """Remplace cáki/caki par sáki (glossaire confirmé)."""
    return re.sub(r"\bc[aá]ki\b", "sáki", texte, flags=re.IGNORECASE)


def _charger_fiche() -> dict[str, dict]:
    """id → {francais, proposition, fon_valide, valide, remarque}."""
    out: dict[str, dict] = {}
    if not FICHE.exists():
        log.warning("Fiche fon absente : %s", FICHE)
        return out
    with FICHE.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            ident = (row.get("id") or "").strip()
            if not ident:
                continue
            prop = _appliquer_glossaire(
                (row.get("proposition_machine_A_CORRIGER") or "").strip().strip('"')
            )
            valide_txt = (row.get("fon_valide") or "").strip()
            out[ident] = {
                "francais": (row.get("francais") or "").strip(),
                "proposition": prop,
                "fon_valide": valide_txt,
                "valide": bool(valide_txt),
                "remarque": (row.get("remarque") or "").strip(),
                "texte_fon": valide_txt if valide_txt else prop,
            }
    return out


FICHE_PAR_ID = _charger_fiche()


def texte_fiche(identifiant: str) -> tuple[str, bool]:
    """(texte fon, valide). valide=True seulement si colonne fon_valide remplie."""
    entree = FICHE_PAR_ID.get(identifiant)
    if not entree or not entree["texte_fon"]:
        return "", False
    return entree["texte_fon"], entree["valide"]


def segments(identifiant: str, langues: list[str] | None = None) -> list[Segment]:
    """Segments pour une phrase fixe. Liste vide = fon_manquant (repli FR)."""
    if identifiant == "L10":
        return segments_l10(langues or ["fr", "fon"])
    if identifiant in _MENUS_FON:
        return list(_MENUS_FON[identifiant])
    # XR1 : pas de nouvelle phrase fon — on réutilise N01 (fiche).
    if identifiant == "XR1":
        return segments("N01", langues)
    if identifiant in FON_MANQUANT_FIXES:
        return []
    texte, _valide = texte_fiche(identifiant)
    # E10 : fiche a E01 ; on réutilise la proposition E01 si présente.
    if not texte and identifiant == "E10":
        texte, _valide = texte_fiche("E01")
    if not texte:
        return []
    return [Segment(langue="fon", texte=texte)]


def segments_l10(langues: list[str]) -> list[Segment]:
    """L10 : nom dans sa langue + chiffre en français."""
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


def affichage_fon(identifiant: str, langues: list[str] | None = None) -> str | None:
    """Texte d'écran pour une phrase fixe localisée, ou None si fon_manquant."""
    segs = segments(identifiant, langues)
    if not segs:
        return None
    return " ".join(s.texte for s in segs)


def _graphie(marche: str) -> str:
    return GRAPHIES_VOIX.get(marche, marche)


def _libelle_produit(produit: str) -> str:
    return LIBELLES_PRODUIT_FON.get(produit, T.NOMS_PRODUITS.get(produit, produit))


def gabarit_prix_resume(
    produit: str,
    prix_kg: int,
    marche: str,
    date: str,
    n_marches: int = 1,
    en_tete: bool = False,
) -> list[Segment]:
    """Prix résumé : produit fon, montant FR, lieu en graphie. Date = gabarit releve."""
    # « le plus élevé… » non traduit : laissé de côté (voir a_traduire.csv).
    # date : fournie par le moteur, dite une seule fois via gabarit_releve (comme en FR).
    _ = (date, n_marches, en_tete)
    return [
        Segment(langue="fon", texte=_libelle_produit(produit)),
        Segment(
            langue="fr",
            texte=f"{en_lettres(prix_kg)} {francs(prix_kg)} le kilo",
        ),
        Segment(langue="fon", texte=f"ɖo {_graphie(marche)}"),
    ]


def gabarit_releve(date: str) -> list[Segment]:
    return [Segment(langue="fr", texte=f"Relevé le {date_en_lettres(date)}.")]


def gabarit_autre_marche(marche: str, prix: int, date: str) -> list[Segment]:
    return [
        Segment(langue="fon", texte=_graphie(marche)),
        Segment(
            langue="fr",
            texte=f"{en_lettres(prix)} {francs(prix)}, relevé le {date_en_lettres(date)}.",
        ),
    ]


def gabarit_sac_100kg(marche: str, prix: int) -> list[Segment]:
    return [
        Segment(langue="fr", texte="Le"),
        Segment(langue="fon", texte="sáki"),
        Segment(langue="fr", texte="de cent kilos"),
        Segment(langue="fon", texte=f"ɖo {_graphie(marche)}"),
        Segment(langue="fr", texte=f": {en_lettres(prix)} {francs(prix)}."),
    ]


def gabarit_offre_j1(
    montant: int,
    unite_court: str,
    verdict: str,
    avec_net: bool,
) -> list[Segment]:
    """J1 : montant FR + conclusion fiche (proposition machine)."""
    cle = f"CONCL_{verdict}" if verdict else "CONCL_proche"
    concl, _ = texte_fiche(cle)
    if not concl:
        concl = T.TEXTES.get("AV01", "")  # repli improbable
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
    # Affichage : montant FR + verdict ; audio fon = proposition CONCL si dispo.
    segs = [
        Segment(
            langue="fr",
            texte=f"{en_lettres(montant)} {francs(montant)} {unite_court} : {prep_fr}.",
        )
    ]
    if concl:
        segs.append(Segment(langue="fon", texte=concl))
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
            Segment(langue="fon", texte=_graphie(marche)),
            Segment(
                langue="fr",
                texte=(
                    f", il vous resterait {en_lettres(montant)} {francs(montant)}"
                    f"{estime}, relevé le {date_en_lettres(date)}."
                ),
            ),
        ]
    return [
        Segment(
            langue="fr",
            texte=f"{en_lettres(montant)} {francs(montant)}",
        ),
        Segment(langue="fon", texte=f"ɖo {_graphie(marche)}"),
        Segment(langue="fr", texte=f", relevé le {date_en_lettres(date)}."),
    ]


def gabarit_offre_detail(
    marche: str, ref: int, date: str, unite_court: str
) -> list[Segment]:
    return [
        Segment(langue="fon", texte=_graphie(marche)),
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


def ids_fon_manquant() -> list[str]:
    """ID sans segments fon (repli français) + note sur « le plus élevé »."""
    return list(FON_MANQUANT_FIXES) + [NOTE_PLUS_ELEVE]


def exporter_a_traduire(chemin: Path = EXPORT) -> Path:
    """CSV pour la prochaine fiche du groupe (propositions machine à corriger)."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "francais", "proposition_machine", "fon_valide", "remarque"])
        for ident in FON_MANQUANT_FIXES:
            fr = T.TEXTES.get(ident, "")
            if ident == "L10":
                fr = "Français, un. Fɔngbe, deux."
            w.writerow([ident, fr, "", "", "fon_manquant — dit en français"])
        w.writerow(
            [
                "PLUS_ELEVE",
                "le plus élevé des N marchés",
                "",
                "",
                "ne pas inventer ; absent des gabarits fon",
            ]
        )
        # Produits / lieux pour relecture.
        for produit, fon in LIBELLES_PRODUIT_FON.items():
            if (
                " " not in produit
                or produit.startswith("mais ")
                or produit.startswith("haricot ")
            ):
                w.writerow(
                    [
                        f"PROD_{produit.replace(' ', '_')}",
                        T.NOMS_PRODUITS.get(produit, produit),
                        fon,
                        "",
                        "proposition machine sauf ayikún confirmé",
                    ]
                )
        for marche in ORDRE_MARCHES:
            w.writerow(
                [
                    f"MARCHE_{marche}",
                    marche,
                    GRAPHIES_VOIX.get(marche, ""),
                    "",
                    "graphie voix seulement",
                ]
            )
    return chemin


def main() -> None:
    args = sys.argv[1:]
    if "--exporter" in args:
        chemin = exporter_a_traduire()
        print(f"export : {chemin}")
        return
    print("Usage : python -m app.dialogue.textes_fon --exporter")


if __name__ == "__main__":
    main()
