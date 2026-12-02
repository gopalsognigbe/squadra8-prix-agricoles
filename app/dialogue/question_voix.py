"""Touche 3 : de l'audio de l'appelant à une demande comprise (sans aucun prix).

    analyser_question(valeur) -> dict

valeur : chemin d'un fichier audio, ou « texte:... » pour tester sans audio
(console, simulateur). Le résultat ne contient jamais de prix de référence :
seulement l'intention, le produit, la couleur, le marché (nom FAO exact)
et, pour une offre, le montant dit par l'appelant.

Clés renvoyées :
    erreur    : None | "trop_long" | "vide" | "transcription" | "ia"

Chaque précision vient de l'IA ET d'une règle de secours lue dans la phrase.
Si les deux se contredisent (couleur, marché, montant, unité), la valeur est
None : le moteur demande à l'appelant au lieu de deviner.
    texte     : transcription
    intention : "prix" | "juger_offre" | "autre" | "inconnu"
    famille   : "mais" | "soja" | "haricot" | None
    variete   : "blanc" | "jaune" | "noir" | "rouge" | None
    marche    : "Bohicon" | "Houndjro (Abomey)" | "Azogotchébou (Covè)" | None
    montant   : int | None   (francs, tel que dit)
    unite     : "kg" | "100kg" | "sac" | None
    commune   : commune de départ dite (« je suis à Zagnanado »), sinon None
"""

from __future__ import annotations

import logging

from app.ia.delais import nouvelle_echeance
from app.ia.intention import comprendre
from app.ia.regles import (
    PRODUITS,
    VARIETES,
    extraire_offre,
    groupes_nombres,
    resoudre_ville_marche,
    trouver_produit,
    trouver_variete,
)
from app.ia.transcription import AudioTropLong, transcrire
from app.services.transport import trouver_commune

logger = logging.getLogger(__name__)

PREFIXE_TEXTE = "texte:"


def _resultat(erreur: str | None, texte: str = "", **autres) -> dict:
    base = {
        "erreur": erreur,
        "texte": texte,
        "intention": "inconnu",
        "famille": None,
        "variete": None,
        "marche": None,
        "montant": None,
        "unite": None,
        "commune": None,
    }
    base.update(autres)
    return base


def analyser_question(valeur: str, langue: str = "fr") -> dict:
    """Transcrit puis comprend la question. Ne lève jamais d'exception."""
    if (langue or "fr") == "fon":
        return analyser_question_fon(valeur)
    if (langue or "fr") == "yo":
        return analyser_question_yo(valeur)
    valeur = (valeur or "").strip()
    # Un seul budget (IA_DELAI_MAX_S) pour transcription + intention : réponse < 6 s.
    echeance = nouvelle_echeance()
    if valeur.startswith(PREFIXE_TEXTE):
        texte = valeur[len(PREFIXE_TEXTE) :].strip()
    else:
        try:
            texte = transcrire(valeur, echeance=echeance)
        except AudioTropLong as exc:
            logger.info("Question trop longue : %s", exc)
            return _resultat("trop_long")
        except Exception as exc:  # noqa: BLE001 — l'appel ne doit jamais planter
            logger.warning("Transcription impossible : %s", exc)
            return _resultat("transcription")

    if not texte.strip():
        return _resultat("vide")

    try:
        compris = comprendre(texte, echeance=echeance)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Intention impossible : %s", exc)
        return _resultat("ia", texte)

    return _fusionner(texte, compris)


def analyser_question_fon(valeur: str) -> dict:
    """Comprend une question en fon (mots-clés), sans Groq ni traduction."""
    from app.ia.fon.mots_cles_fon import (
        MARCHE_FAO,
        PRODUIT_MOTEUR,
        reperer,
    )
    from app.ia.fon.transcription_fon import transcrire_fon

    valeur = (valeur or "").strip()
    if valeur.startswith(PREFIXE_TEXTE):
        texte = valeur[len(PREFIXE_TEXTE) :].strip()
    else:
        try:
            texte = transcrire_fon(valeur)
        except AudioTropLong as exc:
            logger.info("Question fon trop longue : %s", exc)
            return _resultat("trop_long", relance=None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Transcription fon impossible : %s", exc)
            return _resultat("transcription", relance=None)

    if not texte.strip():
        return _resultat("vide", texte="", relance="RIEN")

    try:
        r = reperer(texte)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Repérage fon impossible : %s", exc)
        return _resultat("transcription", texte, relance=None)

    famille = PRODUIT_MOTEUR.get(r.produit) if r.produit else None
    marche = MARCHE_FAO.get(r.marche) if r.marche else None
    intention = "prix" if famille and not r.relance else "inconnu"
    return _resultat(
        None,
        texte,
        intention=intention,
        famille=famille,
        variete=r.variete,
        marche=marche,
        montant=None,
        unite=None,
        commune=None,
        relance=r.relance,
    )


def analyser_question_yo(valeur: str) -> dict:
    """Comprend une question en yoruba (mots-clés), sans traduction ni prix."""
    from app.ia.yo.mots_cles_yo import (
        MARCHE_FAO,
        PRODUIT_MOTEUR,
        reperer,
    )
    from app.ia.yo.transcription_yo import transcrire_yo

    valeur = (valeur or "").strip()
    if valeur.startswith(PREFIXE_TEXTE):
        texte = valeur[len(PREFIXE_TEXTE) :].strip()
    else:
        try:
            texte = transcrire_yo(valeur)
        except AudioTropLong as exc:
            logger.info("Question yo trop longue : %s", exc)
            return _resultat("trop_long", relance=None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Transcription yo impossible : %s", exc)
            return _resultat("transcription", relance=None)

    if not texte.strip():
        return _resultat("vide", texte="", relance="RIEN")

    try:
        r = reperer(texte)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Repérage yo impossible : %s", exc)
        return _resultat("transcription", texte, relance=None)

    famille = PRODUIT_MOTEUR.get(r.produit) if r.produit else None
    marche = MARCHE_FAO.get(r.marche) if r.marche else None
    intention = "prix" if famille and not r.relance else "inconnu"
    return _resultat(
        None,
        texte,
        intention=intention,
        famille=famille,
        variete=r.variete,
        marche=marche,
        montant=None,
        unite=None,
        commune=None,
        relance=r.relance,
    )


def _accord(ia, regle):
    """IA et règle d'accord, ou une seule des deux. En désaccord → None (on demande)."""
    if ia is not None and regle is not None and ia != regle:
        return None
    return ia if ia is not None else regle


def _fusionner(texte: str, compris: dict) -> dict:
    """Croise la réponse de l'IA avec la règle de secours lue dans la phrase."""
    # Produit : l'IA d'abord (« mais » est aussi un mot courant), la règle en secours.
    ia_famille = compris.get("produit") if compris.get("produit") in PRODUITS else None
    famille = ia_famille or trouver_produit(texte)

    ia_variete = compris.get("variete")
    if ia_variete not in VARIETES.get(famille or "", {}):
        ia_variete = None
    variete = _accord(ia_variete, trouver_variete(texte, famille))

    marche = _accord(
        resoudre_ville_marche(compris.get("marche")), resoudre_ville_marche(texte)
    )

    regle = extraire_offre(texte)
    ia_montant = compris.get("montant_offre")
    if not isinstance(ia_montant, int) or ia_montant <= 0 or not groupes_nombres(texte):
        ia_montant = None  # aucun nombre dans la phrase : montant de l'IA refusé
    montant = _accord(ia_montant, regle["montant"])
    ia_unite = compris.get("unite_offre")
    if regle["unite"] is None:
        ia_unite = None  # aucun mot d'unité (kilo, sac) dans la phrase : on demandera
    unite = _accord(ia_unite, regle["unite"])

    return _resultat(
        None,
        texte,
        intention=compris.get("intention") or "inconnu",
        famille=famille,
        variete=variete,
        marche=marche,
        montant=montant,
        unite=unite,
        # Commune de départ : règle seule (tournure « je suis à … »), jamais devinée.
        commune=trouver_commune(texte),
    )
