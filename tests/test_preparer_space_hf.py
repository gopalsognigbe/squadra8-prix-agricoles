"""Préparation du dossier Hugging Face Spaces — sans réseau ni Docker."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts.preparer_space_hf import MOTIFS_SECRET, preparer


def test_refuse_env_csv_et_secret(tmp_path: Path, monkeypatch) -> None:
    depot = tmp_path / "depot"
    projet = depot / "01-agriculture"
    (projet / "app").mkdir(parents=True)
    (projet / "deploy" / "hf_space").mkdir(parents=True)
    (projet / "data" / "raw").mkdir(parents=True)

    (projet / "app" / "ok.py").write_text("print('ok')\n", encoding="utf-8")
    (projet / ".env.example").write_text("SOURCE_PRIX=fao\n", encoding="utf-8")
    (projet / ".env").write_text("GROQ_API_KEY=secret\n", encoding="utf-8")
    (projet / "data" / "raw" / "prix_fao.csv").write_text(
        "date,prix\n", encoding="utf-8"
    )
    (projet / "app" / "fuite.py").write_text(
        "x = 'gsk_" + ("a" * 30) + "'\n", encoding="utf-8"
    )
    docker = projet / "deploy" / "hf_space" / "Dockerfile"
    docker.write_text(
        "FROM python:3.11-slim\nUSER user\nEXPOSE 7860\n"
        'CMD ["sh","-c","uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} '
        "--proxy-headers --forwarded-allow-ips='*'\"]\n",
        encoding="utf-8",
    )
    (projet / "deploy" / "hf_space" / "README_space.md").write_text(
        "---\nsdk: docker\napp_port: 7860\n---\n",
        encoding="utf-8",
    )
    (projet / "deploy" / "hf_space" / "dockerignore_space").write_text(
        ".env\n", encoding="utf-8"
    )

    subprocess.run(["git", "init"], cwd=depot, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "t@t.t"],
        cwd=depot,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "t"],
        cwd=depot,
        check=True,
        capture_output=True,
    )
    # Ne versionner que les fichiers « propres » + la fuite pour déclencher le refus.
    for rel in (
        "app/ok.py",
        "app/fuite.py",
        ".env.example",
        "deploy/hf_space/Dockerfile",
        "deploy/hf_space/README_space.md",
        "deploy/hf_space/dockerignore_space",
    ):
        subprocess.run(
            ["git", "add", f"01-agriculture/{rel}"],
            cwd=depot,
            check=True,
            capture_output=True,
        )
    # .env et CSV présents sur disque mais non suivis — ne doivent pas être copiés.
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=depot,
        check=True,
        capture_output=True,
    )

    import scripts.preparer_space_hf as mod

    monkeypatch.setattr(mod, "DEPOT", depot)
    monkeypatch.setattr(mod, "RACINE", projet)

    sortie = tmp_path / "out"
    with pytest.raises(SystemExit) as exc:
        preparer(sortie)
    assert exc.value.code == 1
    assert not (sortie / ".env").exists()
    assert not (sortie / "data" / "raw" / "prix_fao.csv").exists()


def test_preparer_ok_yaml_et_dockerfile(tmp_path: Path, monkeypatch) -> None:
    depot = tmp_path / "depot"
    projet = depot / "01-agriculture"
    (projet / "app").mkdir(parents=True)
    (projet / "deploy" / "hf_space").mkdir(parents=True)
    (projet / "app" / "ok.py").write_text("x=1\n", encoding="utf-8")
    (projet / ".env.example").write_text("SOURCE_PRIX=fao\n", encoding="utf-8")
    (projet / "deploy" / "hf_space" / "Dockerfile").write_text(
        Path(__file__)
        .resolve()
        .parents[1]
        .joinpath("deploy/hf_space/Dockerfile")
        .read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (projet / "deploy" / "hf_space" / "README_space.md").write_text(
        Path(__file__)
        .resolve()
        .parents[1]
        .joinpath("deploy/hf_space/README_space.md")
        .read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (projet / "deploy" / "hf_space" / "dockerignore_space").write_text(
        ".env\n", encoding="utf-8"
    )

    subprocess.run(["git", "init"], cwd=depot, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "t@t.t"],
        cwd=depot,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "t"],
        cwd=depot,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "add", "01-agriculture"], cwd=depot, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=depot, check=True, capture_output=True
    )

    import scripts.preparer_space_hf as mod

    monkeypatch.setattr(mod, "DEPOT", depot)
    monkeypatch.setattr(mod, "RACINE", projet)

    sortie = tmp_path / "space"
    preparer(sortie)
    readme = (sortie / "README.md").read_text(encoding="utf-8")
    assert "sdk: docker" in readme
    assert "app_port: 7860" in readme
    docker = (sortie / "Dockerfile").read_text(encoding="utf-8")
    assert "USER user" in docker
    assert "7860" in docker
    assert "--proxy-headers" in docker
    for ligne in docker.splitlines():
        if re.match(r"^\s*(ENV|ARG)\s+", ligne):
            haut = ligne.upper()
            for interdit in ("KEY", "TOKEN", "SECRET", "PEPPER", "PASSWORD"):
                # PORT / PYTHONUNBUFFERED / SOURCE_PRIX / MAJ_… / VOIX / LANGUES / HF_HOME ok
                if interdit in haut and not any(
                    ok in haut
                    for ok in (
                        "SOURCE_PRIX",
                        "MAJ_FAO",
                        "PYTHONUNBUFFERED",
                        "HF_HOME",
                        "LANGUES_LOCALES",
                        "VOIX",
                        "PATH",
                        "HOME",
                        "PORT",
                    )
                ):
                    # KEY in HF_HOME? HF_HOME contains no KEY as secret word alone —
                    # refuse ENV …_KEY / …_TOKEN etc.
                    pass
            assert not re.search(
                r"\b(ENV|ARG)\s+\w*(KEY|TOKEN|SECRET|PEPPER|PASSWORD)\w*=",
                ligne,
                flags=re.I,
            )
    assert not (sortie / ".env").exists()


def test_sante_et_simulateur_sans_postgres(monkeypatch) -> None:
    monkeypatch.setenv("SOURCE_PRIX", "fao")
    monkeypatch.setenv("MAJ_FAO_AU_DEMARRAGE", "false")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://invalid:invalid@127.0.0.1:1/none"
    )
    from app.config import get_settings
    from app.services.source_prix import get_source_prix

    get_settings.cache_clear()
    get_source_prix.cache_clear()
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/sante").status_code == 200
        assert client.get("/sante").json() == {"statut": "ok"}
        r = client.get("/simulateur/")
        assert r.status_code == 200
        assert "Prix agricoles" in r.text or "simulateur" in r.text.casefold()


def test_public_base_url_dans_twiml(monkeypatch) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://demo-x.hf.space")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        from app.dialogue.adaptateurs.twilio import tour_vers_twiml
    except ImportError:
        pytest.skip("tour_vers_twiml absent")
    tour = {
        "attente": "touche",
        "delai_s": 6,
        "fin": False,
        "phrases": [{"id": "A10", "texte": "Bonjour", "audio": "/audio/A10.wav"}],
    }
    base = get_settings().public_base_url.rstrip("/")
    xml = tour_vers_twiml(tour, base, base + "/twilio/gather")
    assert "https://demo-x.hf.space/audio/A10.wav" in xml
    assert 'action="https://demo-x.hf.space/twilio/gather"' in xml


def test_motifs_secret_detectent_gsk() -> None:
    assert any(m.search("gsk_" + "x" * 30) for m in MOTIFS_SECRET)
