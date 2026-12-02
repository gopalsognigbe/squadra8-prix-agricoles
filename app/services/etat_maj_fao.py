"""État et verrou de la mise à jour FAO (pas d'appel réseau ici)."""

from __future__ import annotations

import csv
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from data.scripts.maj_fao import MARCHES_MVP, PRODUITS_MVP, lancer_maj_fao

log = logging.getLogger(__name__)

_verrou = threading.Lock()
_en_cours = False
_dernier: dict[str, Any] | None = None


def en_cours() -> bool:
    return _en_cours


def dernier() -> dict[str, Any] | None:
    """Dernier résumé enrichi, ou None."""
    return dict(_dernier) if _dernier else None


def enregistrer(resume: dict[str, Any]) -> dict[str, Any]:
    global _dernier
    _dernier = dict(resume)
    return dict(_dernier)


def dates_releve_csv(chemin: Path | str | None = None) -> dict[str, Any]:
    """Date de relevé la plus récente par marché MVP et par produit (CSV)."""
    from app.config import get_settings

    path = Path(chemin) if chemin else Path(get_settings().prix_fao_csv)
    par_marche: dict[str, str] = {}
    par_produit: dict[str, str] = {}
    if not path.is_file():
        return {"par_marche": par_marche, "par_produit": par_produit}
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                marche = (row.get("marche") or "").strip()
                produit = (row.get("produit") or "").strip()
                date = (row.get("date") or "").strip()[:10]
                if not date:
                    continue
                if marche in MARCHES_MVP:
                    if marche not in par_marche or date > par_marche[marche]:
                        par_marche[marche] = date
                if produit in PRODUITS_MVP:
                    if produit not in par_produit or date > par_produit[produit]:
                        par_produit[produit] = date
    except OSError as exc:
        log.warning("Lecture CSV pour dates relevé : %s", exc)
    return {"par_marche": par_marche, "par_produit": par_produit}


def _apres_succes(resume: dict[str, Any]) -> None:
    """Import base optionnel (prix en_attente, jamais auto-validés)."""
    from app.config import get_settings

    s = get_settings()
    if not s.maj_fao_import_base:
        return
    if (s.source_prix or "").strip().casefold() not in {"base", "db", "sql"}:
        return
    try:
        from app.db.session import session_scope
        from data.scripts.import_fpma import CSV_DEFAUT, importer_lignes, lire_csv

        chemin = Path(resume.get("chemin") or CSV_DEFAUT)
        if not chemin.is_file():
            return
        with session_scope() as db:
            detail = importer_lignes(db, lire_csv(chemin))
            db.commit()
        resume["import_base"] = detail
        log.info("Import base après maj FAO : %s", detail)
    except Exception:  # noqa: BLE001
        log.exception("Import base après maj FAO impossible")


def _corps_maj(
    *,
    chemin_csv: Path | str | None = None,
    tout_benin: bool | None = None,
) -> dict[str, Any]:
    """Exécute la maj (appelant détient déjà le verrou)."""
    global _en_cours
    from app.config import get_settings

    s = get_settings()
    debut = datetime.now(timezone.utc)
    _en_cours = True
    try:
        resume = lancer_maj_fao(
            chemin_csv=chemin_csv,
            tout_benin=(
                s.maj_fao_tout_benin if tout_benin is None else bool(tout_benin)
            ),
        )
        fin = datetime.now(timezone.utc)
        dates = dates_releve_csv(resume.get("chemin"))
        enrichi = {
            **resume,
            "lancee": True,
            "debut": debut.isoformat(),
            "fin": fin.isoformat(),
            "dates_par_marche": dates["par_marche"],
            "dates_par_produit": dates["par_produit"],
        }
        if resume.get("succes"):
            _apres_succes(enrichi)
        enregistrer(enrichi)
        return enrichi
    except Exception as exc:  # noqa: BLE001 — ne jamais faire tomber l'app
        fin = datetime.now(timezone.utc)
        enrichi = {
            "lancee": True,
            "succes": False,
            "erreur": str(exc),
            "debut": debut.isoformat(),
            "fin": fin.isoformat(),
            "dates_par_marche": {},
            "dates_par_produit": {},
        }
        log.exception("Maj FAO : échec inattendu")
        enregistrer(enrichi)
        return enrichi
    finally:
        _en_cours = False


def executer_maj_fao(
    *,
    chemin_csv: Path | str | None = None,
    tout_benin: bool | None = None,
) -> dict[str, Any]:
    """Lance une maj sous verrou. Si déjà en cours → deja_en_cours (pas d'attente)."""
    if not _verrou.acquire(blocking=False):
        log.info("Maj FAO déjà en cours — demande ignorée")
        return {"lancee": False, "raison": "deja_en_cours"}
    try:
        return _corps_maj(chemin_csv=chemin_csv, tout_benin=tout_benin)
    finally:
        _verrou.release()


def relancer_en_fond() -> dict[str, Any]:
    """Pour POST admin : démarre un thread si le verrou est libre."""
    if not _verrou.acquire(blocking=False):
        log.info("Maj FAO déjà en cours — POST ignoré")
        return {"lancee": False, "raison": "deja_en_cours"}

    def _run() -> None:
        try:
            _corps_maj()
        finally:
            _verrou.release()

    threading.Thread(target=_run, daemon=True, name="maj-fao-admin").start()
    return {"lancee": True}
