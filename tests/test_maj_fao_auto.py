"""Mise à jour FAO régulière, fraîcheur, admin — aucun réseau."""

from __future__ import annotations

import csv
import os
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import bcrypt
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db.models import Base, Utilisateur
from app.db.session import get_engine, nouvelle_session, reinitialiser_moteur_pour_tests
from app.dialogue.moteur import Evenement, Moteur
from app.services.source_prix import (
    SourceFaoCsv,
    fixer_date_reference,
    fraicheur_max_jours,
)
from tests.fakes import services_fakes

CSV_EXEMPLE = Path(__file__).resolve().parent / "donnees" / "prix_fao_exemple.csv"


@pytest.fixture(autouse=True)
def _reset_intervalle(monkeypatch):
    monkeypatch.setenv("MAJ_FAO_AU_DEMARRAGE", "false")
    monkeypatch.setenv("MAJ_FAO_INTERVALLE_H", "0")
    get_settings.cache_clear()
    yield
    monkeypatch.setenv("MAJ_FAO_AU_DEMARRAGE", "false")
    monkeypatch.setenv("MAJ_FAO_INTERVALLE_H", "0")
    get_settings.cache_clear()


def test_boucle_intervalle_court_deux_appels(monkeypatch) -> None:
    monkeypatch.setenv("MAJ_FAO_AU_DEMARRAGE", "true")
    monkeypatch.setenv("MAJ_FAO_INTERVALLE_H", "0.0001")  # ~0,36 s
    get_settings.cache_clear()
    appels = {"n": 0}

    def faux_maj(**kwargs):
        appels["n"] += 1
        return {"succes": True, "nouveaux": 0, "chemin": str(CSV_EXEMPLE)}

    with patch("app.services.etat_maj_fao.lancer_maj_fao", side_effect=faux_maj):
        from app.main import app

        with TestClient(app) as client:
            assert client.get("/sante").status_code == 200
            for _ in range(80):
                if appels["n"] >= 2:
                    break
                time.sleep(0.05)
        assert appels["n"] >= 2


def test_intervalle_0_un_seul_appel_demarrage(monkeypatch) -> None:
    monkeypatch.setenv("MAJ_FAO_AU_DEMARRAGE", "true")
    monkeypatch.setenv("MAJ_FAO_INTERVALLE_H", "0")
    get_settings.cache_clear()
    with patch(
        "app.services.etat_maj_fao.lancer_maj_fao",
        return_value={"succes": True, "chemin": str(CSV_EXEMPLE)},
    ) as mock_maj:
        from app.main import app

        with TestClient(app) as client:
            assert client.get("/sante").json() == {"statut": "ok"}
            time.sleep(0.3)
        assert mock_maj.call_count == 1


def test_arret_app_annule_tache_sans_erreur(monkeypatch) -> None:
    monkeypatch.setenv("MAJ_FAO_AU_DEMARRAGE", "false")
    monkeypatch.setenv("MAJ_FAO_INTERVALLE_H", "24")
    get_settings.cache_clear()
    with patch("app.services.etat_maj_fao.lancer_maj_fao") as mock_maj:
        from app.main import app

        with TestClient(app) as client:
            assert client.get("/sante").status_code == 200
        # Sortie du context manager = arrêt propre.
        mock_maj.assert_not_called()


def test_verrou_deux_demandes_une_execution() -> None:
    from app.services import etat_maj_fao as etat

    barrier = threading.Barrier(2)
    appels = []

    def lent(**kwargs):
        appels.append(1)
        barrier.wait(timeout=2)
        time.sleep(0.05)
        return {"succes": True, "nouveaux": 0, "chemin": str(CSV_EXEMPLE)}

    with patch.object(etat, "lancer_maj_fao", side_effect=lent):
        resultats: list[dict] = []

        def run():
            resultats.append(etat.executer_maj_fao())

        t1 = threading.Thread(target=run)
        t2 = threading.Thread(target=run)
        t1.start()
        time.sleep(0.02)
        t2.start()
        t1.join(timeout=3)
        t2.join(timeout=3)
    assert len(appels) == 1
    raisons = {r.get("raison") for r in resultats}
    assert "deja_en_cours" in raisons
    assert any(r.get("lancee") for r in resultats)


def test_csv_maj_lu_sans_redemarrage(tmp_path: Path) -> None:
    chemin = tmp_path / "prix.csv"
    colonnes = [
        "pays",
        "marche",
        "departement",
        "commune",
        "produit",
        "type",
        "unite",
        "devise",
        "date",
        "prix",
        "source_serie_id",
        "periodicite",
        "source",
        "type_marche",
    ]

    def ecrire(prix: str, date_s: str) -> None:
        with chemin.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(colonnes)
            w.writerow(
                [
                    "Bénin",
                    "Bohicon",
                    "",
                    "",
                    "Maïs Blanc",
                    "detail",
                    "Kilogramme",
                    "XOF",
                    date_s,
                    prix,
                    "s1",
                    "daily",
                    "SIM",
                    "Secondaire",
                ]
            )

    ecrire("100", "2026-10-20")
    source = SourceFaoCsv(chemin)
    assert source.dernier_prix("Maïs Blanc", "Bohicon")["prix_kg"] == pytest.approx(100)
    time.sleep(0.05)
    ecrire("175", "2026-10-28")
    lu = source.dernier_prix("Maïs Blanc", "Bohicon")
    assert lu is not None
    assert lu["prix_kg"] == pytest.approx(175)
    assert lu["date_releve"] == "2026-10-28"


def test_fraicheur_61_jours_none_60_ok(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PRIX_FRAICHEUR_MAX_JOURS", "60")
    get_settings.cache_clear()
    assert fraicheur_max_jours() == 60
    chemin = tmp_path / "f.csv"
    ref = date(2026, 10, 29)
    fixer_date_reference(ref)
    vieux = (ref - timedelta(days=61)).isoformat()
    limite = (ref - timedelta(days=60)).isoformat()
    colonnes = [
        "pays",
        "marche",
        "departement",
        "commune",
        "produit",
        "type",
        "unite",
        "devise",
        "date",
        "prix",
        "source_serie_id",
        "periodicite",
        "source",
        "type_marche",
    ]
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(colonnes)
        w.writerow(
            [
                "Bénin",
                "Bohicon",
                "",
                "",
                "Maïs Blanc",
                "detail",
                "kg",
                "XOF",
                vieux,
                "100",
                "s",
                "d",
                "SIM",
                "",
            ]
        )
    source = SourceFaoCsv(chemin)
    assert source.dernier_prix("Maïs Blanc", "Bohicon") is None
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(colonnes)
        w.writerow(
            [
                "Bénin",
                "Bohicon",
                "",
                "",
                "Maïs Blanc",
                "detail",
                "kg",
                "XOF",
                limite,
                "120",
                "s",
                "d",
                "SIM",
                "",
            ]
        )
    time.sleep(0.05)
    lu = source.dernier_prix("Maïs Blanc", "Bohicon")
    assert lu is not None
    assert lu["date_releve"] == limite
    fixer_date_reference(date(2026, 10, 29))


def _admin_client(tmp_path: Path, role: str = "admin") -> TestClient:
    db_path = tmp_path / "admin.sqlite"
    url = f"sqlite+pysqlite:///{db_path}"
    os.environ["DATABASE_URL"] = url
    os.environ["ADMIN_SESSION_SECRET"] = "test-secret-maj-fao-auto"
    get_settings.cache_clear()
    reinitialiser_moteur_pour_tests()
    engine = get_engine()
    Base.metadata.create_all(engine)
    session = nouvelle_session()
    h = bcrypt.hashpw(b"secret", bcrypt.gensalt()).decode()
    session.add(
        Utilisateur(
            email=f"{role}@test.local",
            nom_affiche=role,
            mot_de_passe_hash=h,
            role=role,
            actif=True,
        )
    )
    session.commit()
    session.close()
    from app.main import app

    client = TestClient(app)
    r = client.post(
        "/api/admin/login",
        json={"email": f"{role}@test.local", "password": "secret"},
    )
    assert r.status_code == 200, r.text
    return client


def test_admin_get_sans_connexion_401() -> None:
    from app.main import app

    with TestClient(app) as client:
        r = client.get("/api/admin/maj-fao")
    assert r.status_code in (401, 403)


def test_admin_get_et_post(tmp_path: Path) -> None:
    from app.services import etat_maj_fao as etat

    client = _admin_client(tmp_path, "admin")
    with patch.object(
        etat,
        "lancer_maj_fao",
        return_value={"succes": True, "nouveaux": 0, "chemin": str(CSV_EXEMPLE)},
    ):
        g = client.get("/api/admin/maj-fao")
        assert g.status_code == 200
        body = g.json()
        assert "intervalle_h" in body
        assert "dates_par_marche" in body
        p = client.post("/api/admin/maj-fao")
        assert p.status_code == 200
        assert p.json().get("lancee") is True
        # Deuxième pendant verrou éventuel : accepter lancee ou deja_en_cours.
        time.sleep(0.05)
        # Forcer deja_en_cours
        assert etat._verrou.acquire(blocking=False)
        try:
            p2 = client.post("/api/admin/maj-fao")
            assert p2.json() == {"lancee": False, "raison": "deja_en_cours"}
        finally:
            etat._verrou.release()


def test_parole_releve_le_jamais_prix_du_jour() -> None:
    """Chaque prix annoncé contient « relevé le », jamais « prix du jour » / « aujourd'hui »."""
    source = SourceFaoCsv(CSV_EXEMPLE)
    m = Moteur(services_fakes(), langues=("fr",))
    for produit in (
        "mais blanc",
        "mais jaune",
        "soja",
        "haricot blanc",
        "haricot rouge",
        "haricot noir",
    ):
        # Source CSV directe
        for p in source.prix_du_jour(produit):
            blob = " ".join(str(v) for v in p.values()).casefold()
            assert "prix du jour" not in blob
            assert "aujourd'hui" not in blob
            assert p.get("date_releve")
        # Moteur + fakes (phrases)
        sess = m.nouvelle_session(produit)
        m.traiter(sess, Evenement(type="DECROCHE"))
        # Parcours court : produit direct
        touche = {
            "mais blanc": "1",
            "mais jaune": "2",
            "soja": "3",
            "haricot blanc": "4",
            "haricot rouge": "5",
            "haricot noir": "6",
        }[produit]
        tour = m.traiter(sess, Evenement(type="TOUCHE", valeur=touche))
        texte = " ".join(p.texte for p in tour.phrases).casefold()
        if "pas de prix" in texte or "pas de prix récent" in texte:
            continue
        assert "relevé le" in texte
        assert "prix du jour" not in texte
        assert "aujourd'hui" not in texte


def test_filtre_mvp_marches_exacts_toujours_vert() -> None:
    """Abomey / Zinvié exclus — sanity sur l'exemple versionné."""
    source = SourceFaoCsv(CSV_EXEMPLE)
    assert source.dernier_prix("Maïs Blanc", "Abomey") is None
    marches = {p["marche"] for p in source.prix_du_jour("Maïs Blanc")}
    assert "Zinvié" not in marches
    assert marches <= set(("Bohicon", "Houndjro (Abomey)", "Azogotchébou (Covè)"))
