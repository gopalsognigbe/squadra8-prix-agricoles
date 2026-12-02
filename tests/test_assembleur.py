"""Assembleur audio : faux TTS (sinus), pas de téléchargement de modèle."""

from __future__ import annotations

import math
import wave

import numpy as np
import pytest

from app.voix import assembleur as A


class FauxTTS:
    def __init__(self, duree_s: float = 0.1, rate: int = 16000):
        self.duree_s = duree_s
        self.rate = rate
        self.appels: list[str] = []

    def synthetiser_np(self, texte: str):
        self.appels.append(texte)
        n = int(self.rate * self.duree_s)
        t = np.arange(n, dtype=np.float32) / self.rate
        return (0.2 * np.sin(2 * math.pi * 440 * t)).astype(np.float32), self.rate


def test_decouper_max_4_mots() -> None:
    morceaux = A.decouper("un deux trois quatre cinq six sept", 4)
    assert all(len(m.split()) <= 4 for m in morceaux)
    assert morceaux == ["un deux trois quatre", "cinq six sept"]


def test_assembler_pauses_et_cache(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("VOIX_CLIPS_DIR", str(tmp_path))
    monkeypatch.setenv("FON_PAUSE_MS", "300")
    monkeypatch.setenv("FON_MAX_MOTS", "4")
    from app.config import get_settings

    get_settings.cache_clear()

    fr = FauxTTS(0.1)
    fon = FauxTTS(0.2)
    segs = [
        {"langue": "fon", "texte": "Ayikún wěwé"},
        {"langue": "fr", "texte": "cent francs"},
    ]
    url1 = A.assembler(segs, {"fr": fr, "fon": fon}, modeles="faux")
    assert url1.startswith("/audio/DYN-fon-")
    chemin = tmp_path / url1.rsplit("/", 1)[-1]
    assert chemin.exists()
    with wave.open(str(chemin), "rb") as wav:
        assert wav.getframerate() == 16000
        assert wav.getnchannels() == 1
        n = wav.getnframes()
    # 0.2 + 0.3 + 0.1 = 0.6 s (±)
    assert 0.55 * 16000 <= n <= 0.65 * 16000
    n_appels = len(fr.appels) + len(fon.appels)
    url2 = A.assembler(segs, {"fr": fr, "fon": fon}, modeles="faux")
    assert url2 == url1
    assert len(fr.appels) + len(fon.appels) == n_appels  # cache
    get_settings.cache_clear()


@pytest.mark.integration
def test_mms_tts_fon_rapide() -> None:
    transformers = pytest.importorskip("transformers")
    pytest.importorskip("torch")
    from app.voix.mms_tts import MmsTTS

    # Sauté si le modèle n'est pas déjà en cache local.
    try:
        from huggingface_hub import try_to_load_from_cache
        from app.config import get_settings

        modele = get_settings().fon_tts_modele
        if try_to_load_from_cache(modele, "config.json") is None:
            pytest.skip("modèle MMS fon non installé")
    except Exception:
        pytest.skip("huggingface_hub / modèle indisponible")

    import time

    tts = MmsTTS(modele, vitesse=0.8, graine=0)
    t0 = time.perf_counter()
    audio, rate = tts.synthetiser_np("Ayikún wěwé")
    assert time.perf_counter() - t0 < 2.0
    assert rate > 0 and len(audio) > 0
    _ = transformers
