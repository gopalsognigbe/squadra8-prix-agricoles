"""Adaptateur simulateur : traduit un tour du moteur en JSON (contrat 5.1).

Responsable : Guillaume.

Pour que le service soit audible dans le navigateur, chaque phrase reçoit :
- « audio » : URL d'un vrai clip (servi sous /audio) s'il existe sur le disque,
  ou s'il peut être fabriqué par Piper / assembleur ; sinon None ;
- « audio_source » : « clip » ou « navigateur » (le navigateur lit alors le texte).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

from app.dialogue.moteur import Tour
from app.voix.piper_tts import PiperTTS

log = logging.getLogger(__name__)


@lru_cache
def _tts() -> PiperTTS:
    return PiperTTS()


def _piper_pret() -> bool:
    """Piper installé et voix présente (re-vérifié : le modèle peut arriver après démarrage)."""
    tts = _tts()
    return (
        find_spec("piper") is not None
        and (tts.dossier_voix / f"{tts.nom_voix}.onnx").exists()
    )


def _mms_pret() -> bool:
    return find_spec("transformers") is not None and find_spec("torch") is not None


def _tts_fon():
    from app.config import get_settings
    from app.voix.mms_tts import MmsTTS

    s = get_settings()
    return MmsTTS(s.fon_tts_modele, vitesse=s.fon_vitesse)


def _tts_yo():
    from app.config import get_settings
    from app.voix.mms_tts import MmsTTS

    s = get_settings()
    return MmsTTS(s.yo_tts_modele, vitesse=s.yo_vitesse)


def _langues_segments(segs) -> set[str]:
    langs: set[str] = set()
    for s in segs:
        lang = s["langue"] if isinstance(s, dict) else s.langue
        if lang:
            langs.add(lang)
    return langs


def _langue_assembleur(langs: set[str]) -> str:
    """Réglages de pause MMS : yo si seulement yo, sinon fon dès qu'il apparaît."""
    if "yo" in langs and "fon" not in langs:
        return "yo"
    if "fon" in langs or "yo" in langs:
        return "fon"
    return "fr"


def _peut_assembler(langs: set[str]) -> bool:
    """N'exige Piper / MMS que pour les langues réellement présentes dans les segments."""
    if not langs:
        return _piper_pret()
    if "fr" in langs and not _piper_pret():
        return False
    if ("fon" in langs or "yo" in langs) and not _mms_pret():
        return False
    if langs <= {"fr"} and not _piper_pret():
        return False
    return True


def _chemin_sous_audio(tts: PiperTTS, url: str) -> Path | None:
    """Mappe /audio/rel/path.wav → dossier_clips/rel/path.wav."""
    if not url or not url.startswith("/audio/"):
        return None
    rel = url[len("/audio/") :]
    if not rel or ".." in Path(rel).parts:
        return None
    chemin = tts.dossier_clips / rel
    return chemin if chemin.is_file() else None


def _url_si_fichier(tts: PiperTTS, url: str | None) -> str | None:
    if not url:
        return None
    return url if _chemin_sous_audio(tts, url) is not None else None


def _clip_humain(tts: PiperTTS, ident: str, langs: set[str]) -> str | None:
    if not ident or ident == "DYN":
        return None
    ordre = [lg for lg in ("yo", "fon") if lg in langs] + ["fon", "yo"]
    vus: set[str] = set()
    for lg in ordre:
        if lg in vus:
            continue
        vus.add(lg)
        humain = tts.dossier_clips / lg / "humain" / f"{ident}.wav"
        if humain.is_file():
            return f"/audio/{lg}/humain/{ident}.wav"
    return None


def _clip_fixe_langue(tts: PiperTTS, ident: str, langue: str) -> str | None:
    if not ident or ident == "DYN" or langue not in ("fon", "yo"):
        return None
    candidat = tts.dossier_clips / langue / f"{ident}.wav"
    if candidat.is_file():
        return f"/audio/{langue}/{ident}.wav"
    return None


def _clip_racine(tts: PiperTTS, ident: str) -> str | None:
    if not ident or ident == "DYN":
        return None
    if (tts.dossier_clips / f"{ident}.wav").is_file():
        return f"/audio/{ident}.wav"
    return None


def _segments_normalises(segs) -> list[dict]:
    return [
        {
            "langue": s["langue"] if isinstance(s, dict) else s.langue,
            "texte": s["texte"] if isinstance(s, dict) else s.texte,
        }
        for s in segs
    ]


def _tts_map_pour(langs: set[str]) -> dict:
    tts_map: dict = {}
    if not langs or "fr" in langs:
        tts_map["fr"] = _tts()
    if "fon" in langs:
        tts_map["fon"] = _tts_fon()
    if "yo" in langs:
        tts_map["yo"] = _tts_yo()
    if not tts_map and _piper_pret():
        tts_map["fr"] = _tts()
    return tts_map


def _assembler(segs, langs: set[str]) -> str | None:
    from app.voix.assembleur import assembler

    return assembler(
        _segments_normalises(segs),
        _tts_map_pour(langs),
        langue=_langue_assembleur(langs),
    )


def _piper_texte(texte: str) -> str | None:
    if not (texte or "").strip() or not _piper_pret():
        return None
    try:
        return _tts().url_dynamique(texte)
    except Exception:  # noqa: BLE001
        log.warning("Clip Piper impossible pour texte dynamique", exc_info=True)
        return None


def _audio(phrase: dict) -> str | None:
    """Produit une URL /audio/... si possible ; None = dernier recours navigateur."""
    tts = _tts()
    ident = phrase.get("id") or ""
    segs = phrase.get("segments") or []
    langs = _langues_segments(segs)
    langue_pref = _langue_assembleur(langs)

    humain = _clip_humain(tts, ident, langs)
    if humain:
        return humain

    # Phrases à segments (fon/yo/L10/gabarits) : assembler dès que les moteurs utiles
    # sont là — le clip monolingue pré-généré ne couvre pas le FR intercalé.
    if segs:
        if len(langs) == 1:
            only = next(iter(langs))
            fixe = _clip_fixe_langue(tts, ident, only)
            if fixe:
                return fixe
        if _peut_assembler(langs):
            try:
                url = _assembler(segs, langs)
                if url:
                    return url
            except Exception:  # noqa: BLE001
                log.warning("Assemblage impossible pour %s", ident, exc_info=True)
        for lg in (langue_pref, "fon", "yo"):
            fixe = _clip_fixe_langue(tts, ident, lg)
            if fixe:
                return fixe
        existant = _url_si_fichier(tts, phrase.get("audio"))
        if existant:
            return existant
        # Dernier recours côté serveur : Piper lit le texte d'affichage (souvent FR).
        return _piper_texte(phrase.get("texte") or "")

    # Phrase FR fixe ou DYN sans segments.
    existant = _url_si_fichier(tts, phrase.get("audio"))
    if existant:
        return existant
    racine = _clip_racine(tts, ident)
    if racine:
        return racine
    return _piper_texte(phrase.get("texte") or "")


def tour_vers_json(tour: Tour) -> dict:
    """Le Tour du moteur a déjà le format du contrat : etat, phrases, attente..."""
    donnees = tour.model_dump()
    for phrase in donnees["phrases"]:
        phrase["audio"] = _audio(phrase)
        if phrase["audio"]:
            phrase["audio_source"] = "clip"
        else:
            phrase["audio_source"] = "navigateur"
            log.warning(
                "Pas de WAV serveur pour phrase id=%s — repli voix du navigateur",
                phrase.get("id"),
            )
    return donnees
