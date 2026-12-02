"""Prépare un dossier à envoyer sur Hugging Face Spaces (sans secrets).

Usage :
  python scripts/preparer_space_hf.py
  python scripts/preparer_space_hf.py --sortie ../space_hf_a_envoyer --avec-langues

N'envoie rien : affiche les commandes d'envoi et la liste des secrets.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]  # 01-agriculture
DEPOT = RACINE.parent
DEFAUT_SORTIE = DEPOT.parent / "space_hf_a_envoyer"

MOTIFS_SECRET = [
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"AC[0-9a-fA-F]{32}"),
    re.compile(r"hf_[A-Za-z0-9]{30,}"),
    re.compile(r"-----BEGIN"),
]


def _git_ls_files() -> list[Path]:
    r = subprocess.run(
        ["git", "-C", str(DEPOT), "ls-files", "01-agriculture"],
        check=True,
        capture_output=True,
        text=True,
    )
    chemins: list[Path] = []
    for ligne in r.stdout.splitlines():
        ligne = ligne.strip()
        if not ligne.startswith("01-agriculture/"):
            continue
        rel = ligne[len("01-agriculture/") :]
        if not rel:
            continue
        chemins.append(Path(rel))
    return chemins


def _est_env_interdit(rel: Path) -> bool:
    nom = rel.name
    if nom == ".env.example":
        return False
    if nom == ".env" or nom.startswith(".env."):
        return True
    return False


def _est_csv_prix(rel: Path) -> bool:
    n = rel.name.casefold()
    return ("prix_fao" in n) and n.endswith((".csv", ".xlsx"))


def _exclure_du_space(rel: Path) -> bool:
    """Ne pas emporter tests, CI, caches, CSV de prix (le Space re-télécharge la FAO)."""
    parts = rel.parts
    if not parts:
        return True
    if parts[0] in {
        "tests",
        ".github",
        ".venv",
        ".pytest_cache",
        ".ruff_cache",
        ".vscode",
        ".impeccable",
        "models",
        "voix",
    }:
        return True
    if _est_csv_prix(rel):
        return True
    if rel.suffix.casefold() in {".docx", ".wav", ".pt", ".onnx", ".bin"}:
        return True
    return False


def _scanner_secrets(chemin: Path) -> str | None:
    try:
        brut = chemin.read_bytes()
    except OSError:
        return None
    if b"\0" in brut[:8000]:
        return None  # binaire
    try:
        texte = brut.decode("utf-8")
    except UnicodeDecodeError:
        return None
    for motif in MOTIFS_SECRET:
        if motif.search(texte):
            return motif.pattern
    return None


def preparer(sortie: Path, *, avec_langues: bool = False) -> Path:
    fichiers = _git_ls_files()
    if not fichiers:
        print("Aucun fichier suivi sous 01-agriculture/.", file=sys.stderr)
        sys.exit(1)

    # .env suivi (hors .env.example) = refus dur.
    interdits = [str(rel) for rel in fichiers if _est_env_interdit(rel)]
    if interdits:
        print("REFUS — fichier .env suivi par git :", file=sys.stderr)
        for msg in interdits:
            print(f"  - {msg}", file=sys.stderr)
        sys.exit(1)

    a_copier = [rel for rel in fichiers if not _exclure_du_space(rel)]
    exclus = [rel for rel in fichiers if _exclure_du_space(rel)]
    if exclus:
        print(f"Exclus du Space ({len(exclus)}) : tests/, CSV prix_fao*, caches…")

    if sortie.exists():
        shutil.rmtree(sortie)
    sortie.mkdir(parents=True)

    for rel in a_copier:
        src = RACINE / rel
        if not src.is_file():
            continue
        # Double garde : jamais d'env / CSV prix dans le dossier de sortie.
        if _est_env_interdit(rel) or _est_csv_prix(rel):
            print(f"REFUS — ne pas copier {rel}", file=sys.stderr)
            sys.exit(1)
        secret = _scanner_secrets(src)
        if secret:
            print(
                f"REFUS — motif secret « {secret} » dans {rel}",
                file=sys.stderr,
            )
            sys.exit(1)
        dest = sortie / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

    # Vérification finale du dossier produit.
    for trouve in sortie.rglob("*"):
        if not trouve.is_file():
            continue
        rel = trouve.relative_to(sortie)
        if _est_env_interdit(rel) or _est_csv_prix(rel):
            print(
                f"REFUS — fichier interdit présent après copie : {rel}", file=sys.stderr
            )
            sys.exit(1)

    # Dockerfile / README / .dockerignore à la racine du Space.
    docker_src = RACINE / "deploy" / "hf_space" / "Dockerfile"
    readme_src = RACINE / "deploy" / "hf_space" / "README_space.md"
    ignore_src = RACINE / "deploy" / "hf_space" / "dockerignore_space"
    if not docker_src.is_file() or not readme_src.is_file():
        print(
            "REFUS — deploy/hf_space/Dockerfile ou README_space.md manquant",
            file=sys.stderr,
        )
        sys.exit(1)
    shutil.copy2(docker_src, sortie / "Dockerfile")
    shutil.copy2(readme_src, sortie / "README.md")
    if ignore_src.is_file():
        shutil.copy2(ignore_src, sortie / ".dockerignore")

    # Marqueur pour le build (documentaire) : langues optionnelles.
    marqueur = sortie / ".hf_build_args"
    marqueur.write_text(
        f"VOIX=1\nLANGUES_LOCALES={'1' if avec_langues else '0'}\n",
        encoding="utf-8",
    )

    print(f"Dossier prêt : {sortie.resolve()}")
    print()
    print("Commandes d'envoi (à lancer toi-même, rien n'a été poussé) :")
    print(
        "  # Créer le Space sur https://huggingface.co/new-space (SDK Docker, public)"
    )
    print("  # Puis, depuis le dossier préparé :")
    print(f"  cd {sortie.resolve()}")
    print("  git init")
    print("  git add -A && git commit -m 'démo Space prix agricoles'")
    print("  git remote add origin https://huggingface.co/spaces/<compte>/<space>")
    print("  git push -u origin main")
    print()
    if avec_langues:
        print("Build avec langues : docker build --build-arg LANGUES_LOCALES=1 ...")
    print()
    print("Secrets à saisir dans le Space (Settings → Secrets) :")
    print("  GROQ_API_KEY, GEMINI_API_KEY (si utilisé),")
    print("  TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER,")
    print("  FERNET_KEY, HASH_PEPPER")
    print("  (+ ADMIN_* / DATABASE_URL seulement si base externe)")
    print()
    print("Variables (non secrètes) :")
    print("  SOURCE_PRIX=fao, MAJ_FAO_AU_DEMARRAGE=true,")
    print("  PUBLIC_BASE_URL=https://<compte>-<space>.hf.space,")
    print("  QUESTION_VOIX_ACTIVE, LANGUES_ACTIVES, MAJ_FAO_INTERVALLE_H")
    print()
    print("Twilio → Voice webhook :")
    print("  https://<compte>-<space>.hf.space/twilio/voice")
    print("  https://<compte>-<space>.hf.space/twilio/gather")
    return sortie


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--sortie",
        type=Path,
        default=DEFAUT_SORTIE,
        help=f"dossier de sortie (défaut : {DEFAUT_SORTIE})",
    )
    p.add_argument(
        "--avec-langues",
        action="store_true",
        help="noter LANGUES_LOCALES=1 pour le build (torch + mms-tts)",
    )
    args = p.parse_args()
    preparer(args.sortie, avec_langues=args.avec_langues)


if __name__ == "__main__":
    main()
