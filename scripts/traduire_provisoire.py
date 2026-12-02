"""Traduction provisoire NLLB → CSV langue (hors ligne, hors CI).

Usage :
    python scripts/traduire_provisoire.py --langue yo

Ne remplace jamais une ligne dont yo_valide (ou fon_valide) est rempli.
Télécharge facebook/nllb-200-distilled-600M au premier usage.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from app.dialogue import textes_fr as T  # noqa: E402

IDS_YO = [
    "A10",
    "P10",
    "AV10",
    "R10",
    "R10B",
    "O10",
    "C10",
    "R11",
    "X10",
    "V10",
    "V20",
    "XR1",
    "E10",
    "S01",
    "N01",
    "F01",
    "D01",
    "D02",
    "O02",
    "O03",
    "X02",
    "A01",
    "E01",
    "V05",
    "O01",
    "X01",
    "X03",
    "AV01",
    "AV02",
    "CONCL_au-dessus",
    "CONCL_proche",
    "CONCL_en dessous",
]

CONCL_FR = {
    "CONCL_au-dessus": "Cette offre est avantageuse pour vous.",
    "CONCL_proche": "Cette offre est correcte.",
    "CONCL_en dessous": "Cette offre est trop basse.",
}

REMARQUE = "machine NLLB, non validé"


def _chemin_csv(langue: str) -> Path:
    if langue == "yo":
        return RACINE / "app" / "dialogue" / "yo" / "fiche_yo.csv"
    raise SystemExit(f"langue non supportée : {langue}")


def _colonne_valide(langue: str) -> str:
    return {"yo": "yo_valide", "fon": "fon_valide"}[langue]


def _charger_existant(chemin: Path, col_valide: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not chemin.exists():
        return out
    with chemin.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            ident = (row.get("id") or "").strip()
            if ident:
                out[ident] = row
    return out


def _traduire_nllb(textes: list[str]) -> list[str]:
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer, pipeline

    modele = "facebook/nllb-200-distilled-600M"
    tokenizer = AutoTokenizer.from_pretrained(modele)  # nosec B615
    model = AutoModelForSeq2SeqLM.from_pretrained(modele)  # nosec B615
    trad = pipeline(
        "translation",
        model=model,
        tokenizer=tokenizer,
        src_lang="fra_Latn",
        tgt_lang="yor_Latn",
        max_length=512,
    )
    sorties: list[str] = []
    for t in textes:
        if not t.strip():
            sorties.append("")
            continue
        r = trad(t)
        sorties.append(r[0]["translation_text"].strip())
    return sorties


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--langue", required=True, choices=["yo"])
    args = p.parse_args()
    chemin = _chemin_csv(args.langue)
    col_valide = _colonne_valide(args.langue)
    existant = _charger_existant(chemin, col_valide)

    lignes: list[dict] = []
    a_traduire: list[tuple[int, str]] = []
    for ident in IDS_YO:
        fr = T.TEXTES.get(ident) or CONCL_FR.get(ident, "")
        row = existant.get(ident) or {
            "id": ident,
            "francais": fr,
            "proposition_machine": "",
            col_valide: "",
            "remarque": "",
        }
        row["francais"] = fr or row.get("francais", "")
        if (row.get(col_valide) or "").strip():
            lignes.append(row)
            continue
        a_traduire.append((len(lignes), row["francais"]))
        lignes.append(row)

    if a_traduire:
        print(f"Traduction NLLB de {len(a_traduire)} phrases…", flush=True)
        trads = _traduire_nllb([t for _, t in a_traduire])
        for (idx, _), prop in zip(a_traduire, trads, strict=True):
            lignes[idx]["proposition_machine"] = prop
            lignes[idx]["remarque"] = REMARQUE
            lignes[idx][col_valide] = ""

    chemin.parent.mkdir(parents=True, exist_ok=True)
    champs = ["id", "francais", "proposition_machine", col_valide, "remarque"]
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=champs, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for row in lignes:
            w.writerow({c: row.get(c, "") for c in champs})
    print(f"écrit : {chemin}")


if __name__ == "__main__":
    main()
