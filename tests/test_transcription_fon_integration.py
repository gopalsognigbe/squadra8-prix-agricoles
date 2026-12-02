"""ASR fon réel : sauté si faster-whisper ou le modèle sont absents."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from app.ia.fon.mots_cles_fon import MARCHE_FAO, PRODUIT_MOTEUR, reperer

DONNEES = Path(__file__).resolve().parent / "donnees" / "fon"

CAS = [
    (
        "01_voix_reelle_ayikun_wewe_tr_033284.wav",
        {"famille": "haricot", "variete": "blanc"},
    ),
    ("02_voix_reelle_agbade_tr_003345.wav", {"famille": "mais"}),
    (
        "04_voix_reelle_bohicon_tr_022000.wav",
        {"marche": "Bohicon", "relance": "PRODUIT"},
    ),
]


def _modele_dispo() -> bool:
    try:
        import faster_whisper  # noqa: F401
        from huggingface_hub import try_to_load_from_cache

        from app.config import get_settings

        modele = get_settings().fon_asr_modele
        return try_to_load_from_cache(modele, "model.bin") is not None
    except Exception:
        return False


@pytest.fixture(scope="module")
def asr_fon_pret():
    pytest.importorskip("faster_whisper")
    if not _modele_dispo():
        pytest.skip("modèle finanfa-fon-asr-v6 non installé")
    from app.ia.fon.transcription_fon import charger

    charger()  # hors chrono : chargement ~0,4–1 s une fois en cache


@pytest.mark.integration
@pytest.mark.parametrize("fichier,attendu", CAS)
def test_transcrire_fon_demo(asr_fon_pret, fichier, attendu) -> None:
    from app.ia.fon.transcription_fon import transcrire_fon

    chemin = DONNEES / fichier
    assert chemin.exists()
    t0 = time.perf_counter()
    texte = transcrire_fon(str(chemin))
    # Budget 4 s : ~1–3 s typique CPU 8 cœurs ; marge pour charge machine / audio long.
    assert time.perf_counter() - t0 < 4.0
    r = reperer(texte)
    if "famille" in attendu:
        assert PRODUIT_MOTEUR.get(r.produit) == attendu["famille"]
    if "variete" in attendu:
        assert r.variete == attendu["variete"]
    if "marche" in attendu:
        assert (
            MARCHE_FAO.get(r.marche) == attendu["marche"]
            or r.marche == attendu["marche"]
        )
    if "relance" in attendu:
        assert r.relance == attendu["relance"]
