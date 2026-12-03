"""Lit les variables d'environnement (fichier .env).

Responsable : Gopal.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)

_CODES_LANGUE = frozenset({"fr", "fon", "yo"})
_MODULES_LANGUE = frozenset({"fr", "fon", "yo"})


class Settings(BaseSettings):
    """Paramètres de l'application, lus depuis l'environnement."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = (
        "postgresql+psycopg://squadra8:squadra8@localhost:5432/prix_agricoles"
    )

    # IA principale : Groq (ou tout fournisseur compatible OpenAI).
    openai_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GROQ_API_KEY", "OPENAI_API_KEY"),
    )
    openai_base_url: str = "https://api.groq.com/openai/v1"
    openai_model: str = Field(
        default="openai/gpt-oss-120b",
        validation_alias=AliasChoices("OPENAI_MODEL", "LLM_MODEL"),
    )
    # Pour les modèles « reasoning » Groq (gpt-oss-*) : low | medium | high.
    llm_reasoning_effort: str | None = None

    # 2e secours : Gemini (API compatible OpenAI), optionnel.
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    gemini_model: str = "gemini-3.5-flash-lite"

    # Secours Azure (optionnel).
    azure_openai_endpoint: str = ""
    azure_openai_key: str = ""
    azure_openai_deployment: str = "gpt-4.1-mini"

    fernet_key: str = ""
    hash_pepper: str = ""
    admin_email: str = ""
    admin_password_initial: str = ""
    admin_session_secret: str = ""
    question_voix_active: bool = False
    # Silences du simulateur (ms) : entre deux phrases, et avant le menu.
    pause_phrases_ms: int = 300
    pause_menu_ms: int = 1000
    # Whisper local : « base » est le plus léger des deux modèles prévus (repli démo).
    whisper_modele: str = "base"
    whisper_modeles_dir: str = "models/whisper"
    whisper_beam: int = 1
    whisper_threads: int = 0
    # Transcription I2 (Groq Whisper en premier, puis local).
    groq_modele: str = "whisper-large-v3-turbo"
    groq_timeout_s: float = 6.0
    audio_max_s: float = 8.0
    # Budget total d'une question vocale (transcription + intention), sous les 6 s de G8.
    ia_delai_max_s: float = 5.5
    # Attente maximale avant l'unique réessai après un 429 Groq (quota).
    groq_reessai_max_s: float = 1.5
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    # URL publique https (tunnel Cloudflare, Hugging Face…), sans « / » final :
    # sert aux URL absolues du TwiML et à la vérification de X-Twilio-Signature.
    public_base_url: str = ""
    # False n'est accepté que pendant pytest (sinon la signature reste vérifiée).
    twilio_verifier_signature: bool = True
    # Touche voix au téléphone : "record" (enregistrement + Groq Whisper, défaut)
    # ou "speech" (reconnaissance vocale de Twilio, SpeechResult).
    twilio_voix_mode: str = "record"

    # Démo iPhone /telephone : relais signé (pas de vrai compte Twilio).
    demo_telephone: bool = False
    # Code à 4 chiffres optionnel demandé par la page avant d'appeler.
    demo_telephone_code: str = ""

    # Langues du menu d'accueil (ordre = touches 1..n). Codes : fr, fon, yo.
    langues_actives: str = "fr,fon,yo"
    langue_defaut: str = "fr"
    fon_tts_modele: str = "facebook/mms-tts-fon"
    fon_vitesse: float = 0.8
    fon_pause_ms: int = 300
    fon_max_mots: int = 4
    # ASR fon (faster-whisper + dépôt Hugging Face, hors CI).
    fon_asr_modele: str = "finanfa-tech/finanfa-fon-asr-v6"
    fon_asr_threads: int = 0
    # Yoruba (provisoire, non validé par un locuteur).
    yo_tts_modele: str = "facebook/mms-tts-yor"
    yo_vitesse: float = 0.9
    yo_pause_ms: int = 300
    yo_max_mots: int = 4
    yo_asr: str = "groq"  # groq | local
    yo_asr_modele_local: str = "CLEAR-Global/w2v-bert-2.0-yoruba_naijavoices_500h"

    # Mise à jour FAO (API FPMA) au démarrage, en tâche de fond.
    maj_fao_au_demarrage: bool = True
    maj_fao_tout_benin: bool = False
    # Heures entre deux mises à jour (0 = seulement au démarrage).
    maj_fao_intervalle_h: float = 24.0
    # Après une maj réussie : importer le CSV en base (en_attente) si SOURCE_PRIX=base.
    maj_fao_import_base: bool = False

    # Source des prix touche 1 : "fao" (CSV) ou "base" (prix validés).
    source_prix: str = "fao"
    prix_fao_csv: str = "data/raw/prix_fao.csv"
    # Relevé plus vieux que cette limite → pas de prix récent (D01/D02).
    prix_fraicheur_max_jours: int = 60

    @model_validator(mode="after")
    def _groq_defaults(self) -> "Settings":
        # Clé Groq (gsk_…) sans base URL explicite → endpoint Groq.
        if (
            "openai_base_url" not in self.model_fields_set
            and self.openai_api_key.startswith("gsk_")
        ):
            self.openai_base_url = "https://api.groq.com/openai/v1"
        return self

    @property
    def liste_langues(self) -> list[str]:
        """Langues actives nettoyées : « fr » toujours présent, sans doublon."""
        vus: list[str] = []
        for brut in self.langues_actives.split(","):
            code = brut.strip().lower()
            if not code:
                continue
            if code not in _CODES_LANGUE:
                log.warning("Code langue inconnu ignoré : %s", code)
                continue
            if code not in _MODULES_LANGUE:
                log.warning("Langue %s ignorée (module absent)", code)
                continue
            if code not in vus:
                vus.append(code)
        if "fr" not in vus:
            vus.insert(0, "fr")
        return vus


@lru_cache
def get_settings() -> Settings:
    """Retourne les paramètres (lus une seule fois)."""
    return Settings()
