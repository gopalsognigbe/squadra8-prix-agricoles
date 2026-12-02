"""Transcription yoruba : Groq (language=yo) par défaut, ou w2v-bert local."""

from __future__ import annotations

import logging
import wave
from functools import lru_cache

from app.config import get_settings
from app.ia.transcription import AudioTropLong

log = logging.getLogger(__name__)


def _duree_s(chemin: str) -> float | None:
    try:
        with wave.open(chemin, "rb") as wav:
            return wav.getnframes() / float(wav.getframerate())
    except Exception:  # noqa: BLE001
        return None


def _controler_duree(chemin: str) -> None:
    s = get_settings()
    duree = _duree_s(chemin)
    if duree is not None and duree > s.audio_max_s:
        raise AudioTropLong(f"audio {duree:.1f}s > {s.audio_max_s}s")


def _transcrire_groq(chemin: str) -> str:
    from app.ia.transcription import _groq

    texte, _duree = _groq(chemin, language="yo")
    return (texte or "").strip()


@lru_cache
def _charger_local():
    import torch
    from transformers import AutoProcessor, Wav2Vec2BertForCTC

    s = get_settings()
    modele = s.yo_asr_modele_local
    processor = AutoProcessor.from_pretrained(modele)  # nosec B615
    model = Wav2Vec2BertForCTC.from_pretrained(modele)  # nosec B615
    model.eval()
    return processor, model, torch


def _transcrire_local(chemin: str) -> str:
    import numpy as np

    processor, model, torch = _charger_local()
    # Décodage via soundfile / av si besoin ; numpy mono 16 kHz.
    try:
        import soundfile as sf

        audio, rate = sf.read(chemin, dtype="float32")
    except Exception:  # noqa: BLE001
        from faster_whisper.audio import decode_audio

        audio = decode_audio(chemin, sampling_rate=16000)
        rate = 16000
    if getattr(audio, "ndim", 1) > 1:
        audio = np.mean(audio, axis=1)
    if rate != 16000:
        n_out = max(1, int(round(len(audio) * 16000 / rate)))
        x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
        audio = np.interp(x_new, x_old, audio).astype(np.float32)
    entrees = processor(audio, sampling_rate=16000, return_tensors="pt")
    with torch.no_grad():
        logits = model(**entrees).logits
    ids = torch.argmax(logits, dim=-1)
    return processor.batch_decode(ids)[0].strip()


def transcrire_yo(chemin: str) -> str:
    """Transcrit un fichier audio en yoruba. Ne télécharge rien en test unitaire."""
    _controler_duree(chemin)
    s = get_settings()
    if (s.yo_asr or "groq").lower() == "local":
        return _transcrire_local(chemin)
    return _transcrire_groq(chemin)
