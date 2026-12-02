# Image Hugging Face Spaces (Docker) — distincte du Dockerfile local (Postgres).
# Aucune clé / token / secret en ENV ici : secrets fournis par le Space.
FROM python:3.11-slim

ARG VOIX=1
ARG LANGUES_LOCALES=0

# ffmpeg seulement si on installe requirements-voix (av / faster-whisper).
RUN if [ "$LANGUES_LOCALES" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends ffmpeg \
      && rm -rf /var/lib/apt/lists/*; \
    fi

# Utilisateur uid 1000 exigé par Hugging Face Spaces.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    HF_HOME=/home/user/.cache/huggingface \
    PORT=7860 \
    SOURCE_PRIX=fao \
    MAJ_FAO_AU_DEMARRAGE=true \
    PYTHONUNBUFFERED=1

WORKDIR $HOME/app
COPY --chown=user . $HOME/app

RUN pip install --no-cache-dir --user -r requirements.txt

# Clips Piper FR (déjà prêts au premier appel Twilio / simulateur).
RUN if [ "$VOIX" = "1" ]; then \
      pip install --no-cache-dir --user "piper-tts==1.8.0" \
      && python -m piper.download_voices fr_FR-siwis-medium --download-dir models/piper \
      && python -m app.voix.generer_clips; \
    fi

# Modèles fon / yoruba (optionnel, image plus lourde ; licences CC-BY-NC).
RUN if [ "$LANGUES_LOCALES" = "1" ]; then \
      pip install --no-cache-dir --user \
        --index-url https://download.pytorch.org/whl/cpu \
        torch \
      && pip install --no-cache-dir --user -r requirements-voix.txt \
      && python -c "from huggingface_hub import snapshot_download; \
snapshot_download('facebook/mms-tts-fon'); \
snapshot_download('facebook/mms-tts-yor'); \
snapshot_download('finanfa-tech/finanfa-fon-asr-v6')"; \
    fi

EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers --forwarded-allow-ips='*'"]
