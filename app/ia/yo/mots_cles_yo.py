"""Repérage souple des mots-clés yoruba pour la touche 9.

Propositions non validées — à faire relire par un locuteur yoruba.
Normalisation et retrait des tons via app.ia.fon.texte.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app.ia.fon.texte import distance, mots, preparer

# Propositions NON VALIDÉES.
PRODUITS = {
    "maïs": {
        "formes": ("agbado", "àgbado", "agbado"),
        "source": "proposition non validée (àgbàdo)",
        "valide": False,
    },
    "haricot": {
        "formes": ("ewa", "ẹwa"),
        "source": "proposition non validée (ẹ̀wà)",
        "valide": False,
    },
    "soja": {
        "formes": ("soya", "soja", "sọya"),
        "source": "proposition non validée (sọ́yà)",
        "valide": False,
    },
}

VARIETES = {
    "blanc": {
        "formes": ("funfun",),
        "source": "proposition non validée",
        "valide": False,
        "produits": ("haricot", "maïs"),
    },
    "rouge": {
        "formes": ("pupa",),
        "source": "proposition non validée",
        "valide": False,
        "produits": ("haricot",),
    },
    "noir": {
        "formes": ("dudu",),
        "source": "proposition non validée (dúdú)",
        "valide": False,
        "produits": ("haricot",),
    },
}

MARCHES = {
    "Bohicon": {
        "formes": ("bohicon", "bowikon", "bohikon"),
        "marqueurs": ("boh", "bow"),
        "queue": ("kon", "con", "com", "ikon", "icon"),
        "source": "nom officiel",
    },
    "Houndjro": {
        "formes": ("houndjro", "hunjlo"),
        "marqueurs": ("hunj", "houndj"),
        "queue": (),
        "source": "nom officiel",
    },
    "Azogotchébou": {
        "formes": ("azogotcebu", "azogotchebou", "azogotchebu", "azogocebu"),
        "marqueurs": ("azog",),
        "queue": (),
        "source": "nom officiel",
    },
}

MARCHE_FAO = {
    "Bohicon": "Bohicon",
    "Houndjro": "Houndjro (Abomey)",
    "Azogotchébou": "Azogotchébou (Covè)",
}
PRODUIT_MOTEUR = {"maïs": "mais", "haricot": "haricot", "soja": "soja"}

COMMUNES_VERS_MARCHE = {
    "abomey": "Houndjro",
    "abome": "Houndjro",
    "cove": "Azogotchébou",
    "kowe": "Azogotchébou",
}

_FORMES_PRODUIT = tuple(f for info in PRODUITS.values() for f in info["formes"])

RELANCE_RIEN = "RIEN"
RELANCE_PRODUIT = "PRODUIT"
RELANCE_AMBIGU = "AMBIGU"
RELANCE_AUCUNE = None

MESSAGES_RELANCE = {
    RELANCE_RIEN: "Je n'ai pas compris. Dites seulement le nom du produit : maïs, soja ou haricot.",
    RELANCE_PRODUIT: "Dites seulement le nom du produit : maïs, soja ou haricot.",
    RELANCE_AMBIGU: "J'ai entendu plusieurs produits. Dites seulement le nom d'un produit.",
}


@dataclass
class Preuve:
    champ: str
    valeur: str
    forme_liste: str
    jeton: str
    distance: int
    source: str


@dataclass
class ResultatMotsCles:
    produit: str | None = None
    variete: str | None = None
    marche: str | None = None
    produits: list[str] = field(default_factory=list)
    preuves: list[Preuve] = field(default_factory=list)
    relance: str | None = None
    message_relance_fr: str | None = None
    ambigu: bool = False

    def en_dict(self) -> dict:
        return asdict(self)


def _seuil(forme: str, long_jeton: int | None = None, fusion: bool = False) -> int:
    n = len(forme)
    if n <= 4:
        if long_jeton is not None and long_jeton != n:
            return 1 if fusion and abs(long_jeton - n) == 1 else 0
        return 1
    if n <= 7:
        return 1
    return 2


def _prefixe_suffixe_ok(jeton: str, forme: str, *, produit: bool = False) -> bool:
    if jeton == forme:
        return True
    if forme not in jeton:
        return False
    i = jeton.find(forme)
    prefixe, suffixe = jeton[:i], jeton[i + len(forme) :]
    if len(forme) <= 4 and not produit:
        return jeton.startswith(forme) and len(suffixe) <= 3 and not prefixe
    return len(prefixe) <= 3 and len(suffixe) <= 8


def _plier(s: str) -> str:
    return (
        s.replace("ɔ", "o")
        .replace("ɛ", "e")
        .replace("ṣ", "s")
        .replace("ẹ", "e")
        .replace("ọ", "o")
    )


def _candidats_jeton(jeton: str, forme: str, fusion: bool = False) -> tuple[bool, int]:
    if not jeton or not forme:
        return False, 99
    jeton_n = preparer(jeton, tons=False)
    forme_n = preparer(forme, tons=False)
    if jeton_n == forme_n:
        return True, 0
    if _prefixe_suffixe_ok(jeton_n, forme_n, produit=forme_n in _FORMES_PRODUIT):
        return True, 0
    if abs(len(jeton_n) - len(forme_n)) <= _seuil(forme_n, len(jeton_n), fusion) + 1:
        d = distance(jeton_n, forme_n)
        if d <= _seuil(forme_n, len(jeton_n), fusion):
            return True, d
    jp, fp = _plier(jeton_n), _plier(forme_n)
    if jp != jeton_n or fp != forme_n:
        if jp == fp:
            return True, 0
        if _prefixe_suffixe_ok(jp, fp, produit=forme_n in _FORMES_PRODUIT):
            return True, 0
        if abs(len(jp) - len(fp)) <= _seuil(fp, len(jp), fusion) + 1:
            d = distance(jp, fp)
            if d <= _seuil(fp, len(jp), fusion):
                return True, d
    return False, 99


def jetons_avec_fusions(jetons: list[str], max_n: int = 3) -> list[tuple[str, bool]]:
    out = [(j, False) for j in jetons]
    for n in range(2, max_n + 1):
        for i in range(len(jetons) - n + 1):
            out.append(("".join(jetons[i : i + n]), True))
    return out


def _chercher(
    jetons: list[str],
    formes: tuple[str, ...] | list[str],
    *,
    max_fusion: int = 3,
) -> list[tuple[str, str, int]]:
    trouves = []
    vus = set()
    formes_n = tuple(preparer(f, tons=False) for f in formes)
    for jeton, fusion in jetons_avec_fusions(jetons, max_n=max_fusion):
        for forme in formes_n:
            ok, d = _candidats_jeton(jeton, forme, fusion=fusion)
            if ok:
                cle = (forme, jeton, d)
                if cle not in vus:
                    vus.add(cle)
                    trouves.append((forme, jeton, d))
                break
    return trouves


def reperer(texte_yo: str) -> ResultatMotsCles:
    """Prend un texte yoruba (transcription) et renvoie produit/variété/marché ou rien."""
    jetons = mots(texte_yo or "", tons=False)
    preuves: list[Preuve] = []

    produits_trouves: list[str] = []
    for nom, info in PRODUITS.items():
        hits = _chercher(jetons, info["formes"])
        if hits:
            if nom not in produits_trouves:
                produits_trouves.append(nom)
            for forme, jeton, d in hits:
                preuves.append(Preuve("produit", nom, forme, jeton, d, info["source"]))

    def _marche_ok(info: dict, jeton: str) -> bool:
        j = _plier(preparer(jeton, tons=False))
        if any(m in j for m in info.get("marqueurs") or ()):
            queues = info.get("queue") or ()
            return (not queues) or any(j.endswith(q) or q in j for q in queues)
        return False

    marches_trouves: list[str] = []
    for nom, info in MARCHES.items():
        hits = [
            h
            for h in _chercher(jetons, info["formes"], max_fusion=5)
            if _marche_ok(info, h[1])
        ]
        if hits:
            if nom not in marches_trouves:
                marches_trouves.append(nom)
            for forme, jeton, d in hits:
                preuves.append(Preuve("marche", nom, forme, jeton, d, info["source"]))

    texte_norm = preparer(texte_yo or "", tons=False)
    a_calavi = "calavi" in jetons or "calavi" in texte_norm
    for forme, marche in COMMUNES_VERS_MARCHE.items():
        if marche in marches_trouves:
            continue
        hits = []
        for jeton in jetons:
            j, f = _plier(preparer(jeton, tons=False)), _plier(
                preparer(forme, tons=False)
            )
            if j == f:
                hits.append((forme, jeton, 0))
        if not hits:
            continue
        if forme in ("abomey", "abome") and a_calavi:
            continue
        marches_trouves.append(marche)
        for f, jeton, d in hits:
            preuves.append(
                Preuve(
                    "marche",
                    marche,
                    f,
                    jeton,
                    d,
                    "commune associée (non validée)",
                )
            )

    varietes_trouvees: list[str] = []
    if produits_trouves:
        autorises = set()
        for p in produits_trouves:
            for nom, info in VARIETES.items():
                if p in info["produits"]:
                    autorises.add(nom)
        for nom, info in VARIETES.items():
            if nom not in autorises:
                continue
            hits = _chercher(jetons, info["formes"])
            if hits:
                if nom not in varietes_trouvees:
                    varietes_trouvees.append(nom)
                for forme, jeton, d in hits:
                    preuves.append(
                        Preuve("variete", nom, forme, jeton, d, info["source"])
                    )

    res = ResultatMotsCles(preuves=preuves, produits=list(produits_trouves))
    res.ambigu = (
        len(produits_trouves) > 1
        or len(marches_trouves) > 1
        or len(varietes_trouvees) > 1
    )
    if len(produits_trouves) == 1:
        res.produit = produits_trouves[0]
    if len(varietes_trouvees) == 1:
        res.variete = varietes_trouvees[0]
    if len(marches_trouves) == 1:
        res.marche = marches_trouves[0]

    if not produits_trouves:
        res.relance = RELANCE_PRODUIT if marches_trouves else RELANCE_RIEN
    elif len(produits_trouves) > 1:
        res.relance = RELANCE_AMBIGU
    else:
        res.relance = RELANCE_AUCUNE

    if res.relance:
        res.message_relance_fr = MESSAGES_RELANCE[res.relance]
    return res
