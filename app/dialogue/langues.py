"""Localisation d'un Tour selon la langue de la session (sans état sur le Moteur)."""

from __future__ import annotations

import inspect

from app.dialogue.moteur import Phrase, Segment, Tour


def localiser(tour: Tour, langue: str) -> Tour:
    """« fr » → inchangé. « fon » / « yo » → segments + audio /audio/{langue}/{id}.wav."""
    if langue == "fr" or not langue:
        return tour
    if langue == "fon":
        from app.dialogue import textes_fon as TX
    elif langue == "yo":
        from app.dialogue import textes_yo as TX
    else:
        return tour

    phrases: list[Phrase] = []
    for p in tour.phrases:
        if p.gabarit:
            fabrique = TX.GABARITS.get(p.gabarit)
            if fabrique is None:
                phrases.append(p)
                continue
            noms = {
                n
                for n, p_ in inspect.signature(fabrique).parameters.items()
                if p_.kind
                in (
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.KEYWORD_ONLY,
                )
            }
            kwargs = {k: v for k, v in (p.valeurs or {}).items() if k in noms}
            segs = fabrique(**kwargs)
            phrases.append(
                p.model_copy(
                    update={
                        "segments": segs,
                        "audio": None,
                    }
                )
            )
            continue

        segs = TX.segments(p.id)
        if not segs:
            phrases.append(
                p.model_copy(
                    update={
                        "segments": [Segment(langue="fr", texte=p.texte)],
                        "audio": p.audio,
                    }
                )
            )
            continue
        affichage = " ".join(s.texte for s in segs)
        phrases.append(
            p.model_copy(
                update={
                    "texte": affichage,
                    "segments": segs,
                    "audio": f"/audio/{langue}/{p.id}.wav",
                }
            )
        )
    return tour.model_copy(update={"phrases": phrases})
