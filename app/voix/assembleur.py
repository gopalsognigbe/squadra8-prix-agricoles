"""Assemble des segments multilingues (fon + fr) en un seul WAV 16 kHz."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import wave
from pathlib import Path

from app.config import get_settings
from app.voix.piper_tts import RACINE, _chemin

log = logging.getLogger(__name__)

CIBLE_HZ = 16000
_SEPARATEURS = re.compile(r"(?<=[\.\,\;\:\!\?])\s+")


def decouper(texte: str, max_mots: int) -> list[str]:
    """Coupe aux signes . , ; : ! ? puis par paquets de max_mots."""
    texte = (texte or "").strip()
    if not texte:
        return []
    morceaux: list[str] = []
    for phrase in _SEPARATEURS.split(texte):
        phrase = phrase.strip()
        if not phrase:
            continue
        mots = phrase.split()
        if len(mots) <= max_mots:
            morceaux.append(phrase)
            continue
        for i in range(0, len(mots), max_mots):
            morceaux.append(" ".join(mots[i : i + max_mots]))
    return morceaux


def _rechantillonner(audio, rate: int, cible: int = CIBLE_HZ):
    import numpy as np

    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if rate == cible or len(audio) == 0:
        return audio
    n_out = max(1, int(round(len(audio) * cible / rate)))
    x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


def _normaliser(audio, cible_rms: float = 0.08):
    import numpy as np

    audio = np.asarray(audio, dtype=np.float32)
    rms = float(np.sqrt(np.mean(audio**2))) if len(audio) else 0.0
    if rms < 1e-6:
        return audio
    return (audio * (cible_rms / rms)).astype(np.float32)


def _ecrire_wav(chemin: Path, audio, rate: int = CIBLE_HZ) -> None:
    import numpy as np

    chemin.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(audio, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    tmp = chemin.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm.tobytes())
    os.replace(tmp, chemin)


def _dossier_clips() -> Path:
    return _chemin("VOIX_CLIPS_DIR", RACINE / "voix" / "clips")


def _empreinte(segments: list[dict], modeles: str, vitesse: float) -> str:
    brut = f"{modeles}|{vitesse}|{segments}".encode()
    return hashlib.sha1(brut, usedforsecurity=False).hexdigest()[:16]


def _humain(identifiant: str, langue: str = "fon") -> Path | None:
    p = _dossier_clips() / langue / "humain" / f"{identifiant}.wav"
    return p if p.exists() else None


def _cache_morceau(texte: str, tts, vitesse: float, *, langue: str = "fon") -> tuple:
    """Pré-génère et met en cache un morceau langue minoritaire seul."""
    import numpy as np

    dossier = _dossier_clips() / langue / "morceaux"
    dossier.mkdir(parents=True, exist_ok=True)
    emp = hashlib.sha1(
        f"{langue}|{vitesse}|{texte}".encode(), usedforsecurity=False
    ).hexdigest()[:16]
    chemin = dossier / f"{emp}.wav"
    if chemin.exists():
        with wave.open(str(chemin), "rb") as wav:
            rate = wav.getframerate()
            data = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
            audio = data.astype(np.float32) / 32768.0
        return audio, rate
    audio, rate = tts.synthetiser_np(texte)
    _ecrire_wav(chemin, _rechantillonner(audio, rate), CIBLE_HZ)
    return _rechantillonner(audio, rate), CIBLE_HZ


def _cache_morceau_fon(texte: str, tts_fon, vitesse: float) -> tuple:
    return _cache_morceau(texte, tts_fon, vitesse, langue="fon")


def assembler(
    segments: list[dict],
    tts_par_langue: dict,
    *,
    langue: str = "fon",
    pause_ms: int | None = None,
    max_mots: int | None = None,
    vitesse: float | None = None,
    modeles: str = "",
) -> str:
    """Synthétise les segments, assemble, écrit DYN-{langue}-{sha}.wav, renvoie l'URL."""
    import numpy as np

    s = get_settings()
    if langue == "yo":
        pause_ms = s.yo_pause_ms if pause_ms is None else pause_ms
        max_mots = s.yo_max_mots if max_mots is None else max_mots
        vitesse = s.yo_vitesse if vitesse is None else vitesse
        modeles = modeles or f"{s.yo_tts_modele}|piper"
    else:
        pause_ms = s.fon_pause_ms if pause_ms is None else pause_ms
        max_mots = s.fon_max_mots if max_mots is None else max_mots
        vitesse = s.fon_vitesse if vitesse is None else vitesse
        modeles = modeles or f"{s.fon_tts_modele}|piper"

    emp = _empreinte(segments, modeles, vitesse)
    dossier = _dossier_clips()
    nom = f"DYN-{langue}-{emp}.wav"
    chemin = dossier / nom
    if chemin.exists():
        return f"/audio/{nom}"

    silence = np.zeros(int(CIBLE_HZ * pause_ms / 1000.0), dtype=np.float32)
    parties: list = []
    for i, seg in enumerate(segments):
        lang = seg.get("langue", "fr")
        texte = (seg.get("texte") or "").strip()
        if not texte:
            continue
        tts = tts_par_langue.get(lang)
        if tts is None:
            continue
        for morceau in decouper(texte, max_mots):
            if lang in ("fon", "yo") and hasattr(tts, "synthetiser_np"):
                audio, rate = _cache_morceau(morceau, tts, vitesse, langue=lang)
            else:
                audio, rate = tts.synthetiser_np(morceau)
                audio = _rechantillonner(audio, rate)
            parties.append(_normaliser(audio))
            parties.append(silence)
    if parties:
        parties.pop()  # pas de pause finale
    if not parties:
        audio = np.zeros(CIBLE_HZ // 10, dtype=np.float32)
    else:
        audio = np.concatenate(parties)
    _ecrire_wav(chemin, audio, CIBLE_HZ)
    return f"/audio/{nom}"


def url_pour_phrase(
    phrase: dict, tts_par_langue: dict, *, langue: str = "fon"
) -> str | None:
    """Clip humain, clip fixe, ou assemblage à la demande."""
    ident = phrase.get("id") or ""
    humain = _humain(ident, langue) if ident and ident != "DYN" else None
    if humain is not None:
        return f"/audio/{langue}/humain/{ident}.wav"
    segs = phrase.get("segments") or []
    if not segs:
        return phrase.get("audio")
    audio = phrase.get("audio")
    if audio and (_dossier_clips() / audio.rsplit("/", 1)[-1]).exists():
        return audio
    if audio and audio.startswith(f"/audio/{langue}/"):
        cible = _dossier_clips() / langue / audio.rsplit("/", 1)[-1]
        if cible.exists():
            return f"/audio/{langue}/{cible.name}"
    try:
        return assembler(
            [
                (
                    {
                        "langue": s.get(
                            "langue", s["langue"] if isinstance(s, dict) else s.langue
                        ),
                        "texte": s.get(
                            "texte", s["texte"] if isinstance(s, dict) else s.texte
                        ),
                    }
                    if isinstance(s, dict)
                    else {"langue": s.langue, "texte": s.texte}
                )
                for s in segs
            ],
            tts_par_langue,
            langue=langue,
        )
    except Exception:  # noqa: BLE001
        log.warning("Assemblage audio impossible pour %s", ident, exc_info=True)
        return None
