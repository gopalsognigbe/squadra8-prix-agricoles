"""Transcription fon via finanfa-fon-asr-v6 (faster-whisper). Pas de téléchargement en test."""

from __future__ import annotations

import logging
import wave
from functools import lru_cache

from app.config import get_settings
from app.ia.transcription import AudioTropLong

log = logging.getLogger(__name__)


@lru_cache
def charger():
    """Charge le modèle une fois (snapshot HF local + faster-whisper)."""
    from faster_whisper import WhisperModel
    from huggingface_hub import snapshot_download

    s = get_settings()
    try:
        dossier = snapshot_download(
            s.fon_asr_modele, local_files_only=True
        )  # nosec B615
    except Exception:  # noqa: BLE001 — cache absent : téléchargement une fois
        dossier = snapshot_download(s.fon_asr_modele)  # nosec B615
    threads = s.fon_asr_threads or None
    return WhisperModel(
        dossier,
        device="cpu",
        compute_type="int8",
        cpu_threads=threads or 0,
    )


def _duree_s(chemin: str) -> float | None:
    try:
        with wave.open(chemin, "rb") as wav:
            return wav.getnframes() / float(wav.getframerate())
    except Exception:  # noqa: BLE001 — webm/ogg : durée contrôlée autrement
        return None


def transcrire_fon(chemin: str) -> str:
    """Transcrit un fichier audio en fon. language=\"fr\" (consigne de la carte modèle)."""
    s = get_settings()
    duree = _duree_s(chemin)
    if duree is not None and duree > s.audio_max_s:
        raise AudioTropLong(f"audio {duree:.1f}s > {s.audio_max_s}s")
    model = charger()
    segments, _info = model.transcribe(
        chemin,
        language="fr",
        beam_size=1,
        without_timestamps=True,
        condition_on_previous_text=False,
    )
    return " ".join(seg.text.strip() for seg in segments if seg.text).strip()


def prechauffer_fon() -> None:
    """Précharge le modèle en fond (démarrage app uniquement)."""
    try:
        charger()
        log.info("ASR fon préchargé")
    except Exception:  # noqa: BLE001
        log.warning("Préchargement ASR fon impossible", exc_info=True)
