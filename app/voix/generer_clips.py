"""Génère les clips audio des phrases fixes (et, avec --dynamiques, des prix de démo).

Usage :
    python -m app.voix.generer_clips                 # génère ce qui manque ou a changé
    python -m app.voix.generer_clips --force         # refait tout
    python -m app.voix.generer_clips --dynamiques    # ajoute les phrases de prix (faux prix)
"""

import csv
import json
import sys
from pathlib import Path

from app.dialogue import textes_fr as T
from app.voix.piper_tts import PiperTTS

CSV_PATH = Path(__file__).with_name("phrases.csv")


def ecrire_csv(chemin=CSV_PATH):
    """phrases.csv : liste lisible par l'équipe (colonne vide pour l'écoute)."""
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["identifiant", "texte", "clip_ok"])
        for identifiant, texte in T.TEXTES.items():
            w.writerow([identifiant, texte, ""])


def generer(tts, force=False):
    """Génère les clips manquants ou modifiés. Renvoie (générés, ignorés)."""
    tts.dossier_clips.mkdir(parents=True, exist_ok=True)
    manifeste_chemin = tts.dossier_clips / "manifest.json"
    manifeste = {}
    if manifeste_chemin.exists():
        manifeste = json.loads(manifeste_chemin.read_text(encoding="utf-8"))
    generes = ignores = 0
    for identifiant, texte in T.TEXTES.items():
        chemin = tts.dossier_clips / f"{identifiant}.wav"
        empreinte = tts.empreinte(texte)
        if not force and chemin.exists() and manifeste.get(identifiant) == empreinte:
            ignores += 1
            continue
        tts.synthetiser_vers(texte, chemin)
        manifeste[identifiant] = empreinte
        generes += 1
    manifeste_chemin.write_text(json.dumps(manifeste, indent=1), encoding="utf-8")
    ecrire_csv()
    return generes, ignores


def phrases_dynamiques_demo():
    """Phrases de prix construites avec les faux prix (pour tester le cache)."""
    from tests.fakes import PRIX

    textes = []
    for produit, liste in PRIX.items():
        textes.append(T.phrase_entete_prix(produit))
        textes += [T.phrase_marche(p) for p in liste]
        textes.append(T.phrase_cent_kilos(liste[0]))
    return textes


def generer_fon(force: bool = False):
    """Génère voix/clips/fon/{ID}.wav pour les phrases fixes fon + morceaux gabarits."""
    from app.config import get_settings
    from app.dialogue import textes_fon as TF
    from app.voix.assembleur import _cache_morceau_fon, _ecrire_wav, _rechantillonner
    from app.voix.mms_tts import MmsTTS
    from app.voix.piper_tts import RACINE

    s = get_settings()
    tts = MmsTTS(s.fon_tts_modele, vitesse=s.fon_vitesse)
    dossier = RACINE / "voix" / "clips" / "fon"
    dossier.mkdir(parents=True, exist_ok=True)
    manifeste_chemin = dossier / "manifest.json"
    manifeste = {}
    if manifeste_chemin.exists():
        manifeste = json.loads(manifeste_chemin.read_text(encoding="utf-8"))
    generes = ignores = 0
    ids = set(TF.FICHE_PAR_ID) | set(TF._MENUS_FON) | {"L10"}
    for identifiant in sorted(ids):
        segs = TF.segments(identifiant, ["fr", "fon"])
        if not segs:
            continue
        texte = " ".join(s.texte for s in segs if s.langue == "fon")
        if not texte.strip():
            continue
        chemin = dossier / f"{identifiant}.wav"
        emp = f"fon|{s.fon_vitesse}|{texte}"
        if not force and chemin.exists() and manifeste.get(identifiant) == emp:
            ignores += 1
            continue
        audio, rate = tts.synthetiser_np(texte)
        _ecrire_wav(chemin, _rechantillonner(audio, rate), 16000)
        manifeste[identifiant] = emp
        generes += 1
    # Morceaux gabarits (libellés produits, « ɖo + marché »).
    for libelle in set(TF.LIBELLES_PRODUIT_FON.values()):
        _cache_morceau_fon(libelle, tts, s.fon_vitesse)
    for graphie in set(TF.GRAPHIES_VOIX.values()):
        _cache_morceau_fon(f"ɖo {graphie}", tts, s.fon_vitesse)
    manifeste_chemin.write_text(json.dumps(manifeste, indent=1), encoding="utf-8")
    return generes, ignores


def generer_yo(force: bool = False):
    """Génère voix/clips/yo/{ID}.wav (manifest séparé). Override : yo/humain/{ID}.wav."""
    from app.config import get_settings
    from app.dialogue import textes_yo as TY
    from app.voix.assembleur import _cache_morceau, _ecrire_wav, _rechantillonner
    from app.voix.mms_tts import MmsTTS
    from app.voix.piper_tts import RACINE

    s = get_settings()
    tts = MmsTTS(s.yo_tts_modele, vitesse=s.yo_vitesse)
    dossier = RACINE / "voix" / "clips" / "yo"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "humain").mkdir(parents=True, exist_ok=True)
    manifeste_chemin = dossier / "manifest.json"
    manifeste = {}
    if manifeste_chemin.exists():
        manifeste = json.loads(manifeste_chemin.read_text(encoding="utf-8"))
    generes = ignores = 0
    ids = set(TY.FICHE_PAR_ID) | set(TY._MENUS_YO) | {"L10"}
    for identifiant in sorted(ids):
        segs = TY.segments(identifiant, ["fr", "fon", "yo"])
        if not segs:
            continue
        texte = " ".join(s.texte for s in segs if s.langue == "yo")
        if not texte.strip():
            continue
        chemin = dossier / f"{identifiant}.wav"
        emp = f"yo|{s.yo_vitesse}|{texte}"
        if not force and chemin.exists() and manifeste.get(identifiant) == emp:
            ignores += 1
            continue
        audio, rate = tts.synthetiser_np(texte)
        _ecrire_wav(chemin, _rechantillonner(audio, rate), 16000)
        manifeste[identifiant] = emp
        generes += 1
    for libelle in set(TY.LIBELLES_PRODUIT_YO.values()):
        if libelle == "Maïs jaune":
            continue
        _cache_morceau(libelle, tts, s.yo_vitesse, langue="yo")
    manifeste_chemin.write_text(json.dumps(manifeste, indent=1), encoding="utf-8")
    return generes, ignores


def main():
    if "--langue" in sys.argv:
        try:
            i = sys.argv.index("--langue")
            langue = sys.argv[i + 1]
        except (ValueError, IndexError):
            langue = "fon"
        if langue == "fon":
            generes, ignores = generer_fon(force="--force" in sys.argv)
            print(f"clips fon générés : {generes}, déjà à jour : {ignores}")
            return
        if langue == "yo":
            generes, ignores = generer_yo(force="--force" in sys.argv)
            print(f"clips yo générés : {generes}, déjà à jour : {ignores}")
            return
    tts = PiperTTS()
    generes, ignores = generer(tts, force="--force" in sys.argv)
    print(f"clips générés : {generes}, déjà à jour : {ignores}")
    print(f"dossier : {tts.dossier_clips}")
    if "--dynamiques" in sys.argv:
        textes = phrases_dynamiques_demo()
        for t in textes:
            tts.fichier_dynamique(t)
        print(f"phrases de prix prêtes : {len(textes)}")


if __name__ == "__main__":
    main()
