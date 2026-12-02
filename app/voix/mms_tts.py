"""Synthèse MMS-TTS (fon / yoruba). Chargement paresseux, hors CI."""

from __future__ import annotations

import logging
import threading
import unicodedata

log = logging.getLogger(__name__)


def normaliser_texte_mms(texte: str) -> str:
    """NFC : limite les <unk> sur ẹ/ọ/ṣ. Documente la perte éventuelle des tons."""
    return unicodedata.normalize("NFC", texte or "")


class MmsTTS:
    """facebook/mms-tts-fon ou mms-tts-yor. Ne télécharge rien dans les tests unitaires."""

    def __init__(self, modele: str, vitesse: float = 0.8, graine: int = 0):
        self.modele = modele
        self.vitesse = float(vitesse)
        self.graine = int(graine)
        self._modele = None
        self._tokenizer = None
        self._verrou = threading.Lock()
        self._unk_id = None

    def _charger(self) -> None:
        if self._modele is not None:
            return
        import torch
        from transformers import AutoTokenizer, VitsModel

        # Modèle optionnel (requirements-voix) : pin local/cache, pas de téléchargement en CI.
        self._tokenizer = AutoTokenizer.from_pretrained(self.modele)  # nosec B615
        self._modele = VitsModel.from_pretrained(self.modele)  # nosec B615
        self._modele.speaking_rate = self.vitesse
        self._torch = torch
        self._unk_id = getattr(self._tokenizer, "unk_token_id", None)

    def tokenizer_preserve_yo(self, echantillon: str = "ẹọṣ") -> bool:
        """Vrai si ẹ, ọ, ṣ ne deviennent pas le jeton inconnu (après chargement)."""
        with self._verrou:
            self._charger()
            ids = (
                self._tokenizer(echantillon, return_tensors="pt").input_ids[0].tolist()
            )
            if self._unk_id is None:
                return True
            return self._unk_id not in ids

    def synthetiser_np(self, texte: str):
        """Renvoie (numpy float32 mono, sampling_rate)."""
        with self._verrou:
            self._charger()
            torch = self._torch
            torch.manual_seed(self.graine)
            # NFC limite les <unk> sur ẹ/ọ/ṣ ; les tons combinants peuvent rester perdus.
            brut = normaliser_texte_mms(texte)
            entrees = self._tokenizer(brut, return_tensors="pt")
            with torch.no_grad():
                sortie = self._modele(**entrees).waveform
            audio = sortie.squeeze().cpu().numpy().astype("float32")
            rate = int(getattr(self._modele.config, "sampling_rate", 16000))
            return audio, rate
