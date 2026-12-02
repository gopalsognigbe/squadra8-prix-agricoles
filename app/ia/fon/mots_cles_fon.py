"""Repérage souple des mots-clés fon pour la touche 3 (sans traduction).

Le texte transcrit (fon) est comparé à une liste fermée de mots déjà
présents dans les données JML, dans la fiche de validation, ou confirmés
par Gopal. Rien n'est inventé ici.

Sortie : produit / variété / marché, ou rien, plus un code de relance
si l'écoute ne suffit pas à répondre.

Mots confirmés par Gopal : ayikún (haricot), sáki (sac).
Propositions machine, non validées par un locuteur : agbadé (maïs),
wěwé (blanc), et les autres noms de la fiche.
Graphies voix actuelles : « bɔ yí kɔn », « Houndjro », « a zo go cé bu ».
Les noms affichés restent Bohicon, Houndjro (Abomey), Azogotchébou (Covè).

Attention : reconnaître ces mots dans une transcription ne dit pas si
le paysan les prononce ainsi. Un locuteur fon doit encore valider
les formes parlées (surtout soja, maïs, et les noms de marchés).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app.ia.fon.texte import distance, mots, preparer

# Produits : formes normalisées SANS tons. Aliases observés dans JML ou la fiche.
PRODUITS = {
    "haricot": {
        "formes": ("ayikun",),
        "source": "confirmé par Gopal ; nombreux exemples JML ; fiche (Ayikún)",
        "valide": True,
    },
    "maïs": {
        "formes": ("agbade",),
        "source": "proposition machine (fiche) ; nombreux exemples JML ; non validé par un locuteur du projet",
        "valide": False,
    },
    "soja": {
        "formes": ("soja", "soya"),  # JML a soja, sojá, Sóyá
        "source": "formes présentes dans JML (soja, sojá, Sóyá) et fiche (Soja) ; non validé par un locuteur du projet",
        "valide": False,
    },
}

# Variétés : ne sont retenues que si un produit est aussi reconnu.
# kokló tout seul veut souvent dire « poule » en fon : on n'accepte que
# les formes longues vues dans la fiche / JML (koklójónɔ, koklójó).
VARIETES = {
    "blanc": {
        "formes": ("wewe",),
        "source": "fiche et JML (wěwé) ; non validé par un locuteur du projet",
        "valide": False,
        "produits": ("haricot", "maïs"),
    },
    "noir": {
        "formes": ("wiwi",),
        "source": "fiche (Ayikún wiwi) et JML (wiwi) ; non validé par un locuteur du projet",
        "valide": False,
        "produits": ("haricot",),
    },
    "rouge": {
        "formes": ("vɔvɔ", "vovo"),
        "source": "fiche (Ayikún vɔvɔ) et JML (vɔvɔ et vovo) ; non validé par un locuteur du projet",
        "valide": False,
        "produits": ("haricot",),
    },
    "jaune": {
        "formes": ("koklojonɔ", "koklojon", "koklojo"),
        "source": "fiche (Agbadé koklójónɔ) ; JML a aussi agbadé koklójó ; non validé",
        "valide": False,
        "produits": ("maïs",),
    },
}

# Noms de marchés du service, plus les graphies voix choisies par Gopal.
MARCHES = {
    "Bohicon": {
        "formes": ("bohicon", "bowikon", "bohikon"),
        "racines": (
            "bohicon",
            "bowikon",
            "bohikon",
            "boyikon",
        ),  # boyikon : « bɔ yí kɔn » entendu par v6
        "marqueurs": ("boh", "bow", "boyi"),
        "queue": ("kon", "con", "com", "ikon", "icon"),
        "source": "nom officiel ; JML contient « Bohicon » ; graphie voix choisie : Bowikɔn",
    },
    "Houndjro": {
        "formes": ("houndjro", "hunjlo"),
        # « hunjo » est retiré : trop proche de « hun », mot fréquent en fon.
        "racines": ("houndjro", "hunjlo"),
        "marqueurs": ("hunj", "houndj"),
        "queue": (),
        "source": "nom officiel du marché ; graphie voix retenue : Houndjro ; absent de JML",
    },
    "Azogotchébou": {
        "formes": ("azogotcebu", "azogotchebou", "azogotchebu", "azogocebu"),
        "racines": ("azogotcebu", "azogotchebou", "azogotchebu", "azogocebu"),
        "marqueurs": ("azog",),
        "queue": (),
        "source": "nom officiel ; graphie voix choisie : Azogotcebu ; absent de JML",
    },
}

# Communes associées aux marchés — à confirmer par un locuteur.
# On ne retient « Abomey » que s'il n'est pas suivi de Calavi.
# On ne retient pas « akɔwé » (vu dans JML dans un autre sens possible).
MARCHE_FAO = {
    "Bohicon": "Bohicon",
    "Houndjro": "Houndjro (Abomey)",
    "Azogotchébou": "Azogotchébou (Covè)",
}
PRODUIT_MOTEUR = {"maïs": "mais", "haricot": "haricot", "soja": "soja"}

COMMUNES_VERS_MARCHE = {
    "abomey": "Houndjro",
    "abome": "Houndjro",  # abomɛ après retrait des tons
    "cove": "Azogotchébou",
    "kowe": "Azogotchébou",  # Kɔwé dans la fiche, après retrait des tons
}

_FORMES_PRODUIT = tuple(f for info in PRODUITS.values() for f in info["formes"])

# Codes de relance : le libellé fon devra être validé, on ne l'invente pas ici.
RELANCE_RIEN = "RIEN"
RELANCE_PRODUIT = "PRODUIT"
RELANCE_AMBIGU = "AMBIGU"
RELANCE_AUCUNE = None

# Suggestions en français seulement (texte de consigne interne).
MESSAGES_RELANCE = {
    RELANCE_RIEN: "Je n'ai pas compris. Dites seulement le nom du produit : maïs, soja ou haricot.",
    RELANCE_PRODUIT: "Dites seulement le nom du produit : maïs, soja ou haricot.",
    RELANCE_AMBIGU: "J'ai entendu plusieurs produits. Dites seulement le nom d'un produit : maïs, soja ou haricot.",
}


@dataclass
class Preuve:
    champ: str  # produit | variete | marche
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
        d = asdict(self)
        return d


def _seuil(forme: str, long_jeton: int | None = None, fusion: bool = False) -> int:
    """Distance d'édition maximale acceptée, selon la longueur du mot."""
    n = len(forme)
    if n <= 4:
        # Substitution seulement : « sota » ~ « soja », mais pas « akowe » ~ « kowe ».
        # Exception : mot coupé recollé (« wě e » → wee ~ wewe).
        if long_jeton is not None and long_jeton != n:
            return 1 if fusion and abs(long_jeton - n) == 1 else 0
        return 1
    if n <= 7:
        return 1
    return 2


def _prefixe_suffixe_ok(jeton: str, forme: str, *, produit: bool = False) -> bool:
    """Autorise un composé (ayikunlinfin, sojalinfin, gbayikun) sans tout accepter."""
    if jeton == forme:
        return True
    if forme not in jeton:
        return False
    i = jeton.find(forme)
    prefixe, suffixe = jeton[:i], jeton[i + len(forme) :]
    # Couleurs courtes : pas d'infixe trop libre.
    if len(forme) <= 4 and not produit:
        return jeton.startswith(forme) and len(suffixe) <= 3 and not prefixe
    return len(prefixe) <= 3 and len(suffixe) <= 8


def _plier(s: str) -> str:
    """Rapproche les graphies instables des noms propres (ɔ/o, ɛ/e, ɖ/d)."""
    return s.replace("ɔ", "o").replace("ɛ", "e").replace("ɖ", "d")


def _candidats_jeton(jeton: str, forme: str, fusion: bool = False) -> tuple[bool, int]:
    """Le jeton correspond-il à la forme ? Retourne (ok, distance)."""
    if not jeton or not forme:
        return False, 99
    if jeton == forme:
        return True, 0
    if _prefixe_suffixe_ok(jeton, forme, produit=forme in _FORMES_PRODUIT):
        return True, 0
    # Distance d'édition, sans composés longs : on compare au jeton entier
    # seulement s'il est proche en longueur, pour éviter les faux positifs.
    if abs(len(jeton) - len(forme)) <= _seuil(forme, len(jeton), fusion) + 1:
        d = distance(jeton, forme)
        if d <= _seuil(forme, len(jeton), fusion):
            return True, d
    # Seconde passe : ɔ/o, ɛ/e, ɖ/d (noms de marchés surtout).
    jp, fp = _plier(jeton), _plier(forme)
    if jp != jeton or fp != forme:
        if jp == fp:
            return True, 0
        if _prefixe_suffixe_ok(jp, fp, produit=forme in _FORMES_PRODUIT):
            return True, 0
        if abs(len(jp) - len(fp)) <= _seuil(fp, len(jp), fusion) + 1:
            d = distance(jp, fp)
            if d <= _seuil(fp, len(jp), fusion):
                return True, d
    return False, 99


def jetons_avec_fusions(jetons: list[str], max_n: int = 3) -> list[tuple[str, bool]]:
    """Jetons originaux, plus les concatenations de 2 ou 3 jetons suivis (mots coupés par l'ASR)."""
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
    trouvés = []
    vus = set()
    for jeton, fusion in jetons_avec_fusions(jetons, max_n=max_fusion):
        for forme in formes:
            ok, d = _candidats_jeton(jeton, forme, fusion=fusion)
            if ok:
                cle = (forme, jeton, d)
                if cle not in vus:
                    vus.add(cle)
                    trouvés.append((forme, jeton, d))
                break
    return trouvés


def forme_presente(texte_fon: str, forme: str) -> bool:
    """La forme (déjà sans tons de préférence) apparaît-elle, y compris mot coupé ?"""
    from app.ia.fon.texte import mots, preparer

    cible = preparer(forme, tons=False)
    if not cible:
        return False
    return bool(_chercher(mots(texte_fon or "", tons=False), (cible,)))


def reperer(texte_fon: str) -> ResultatMotsCles:
    """Prend un texte fon (transcription) et renvoie produit/variété/marché ou rien."""
    jetons = mots(texte_fon or "", tons=False)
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
        j = _plier(jeton)
        if any(m in j for m in info.get("marqueurs") or ()):
            queues = info.get("queue") or ()
            return (not queues) or any(j.endswith(q) or q in j for q in queues)
        return False

    marches_trouves: list[str] = []
    for nom, info in MARCHES.items():
        # Fusion jusqu'à 5 jetons UNIQUEMENT pour les marchés (« a zo go cé bu »).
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

    # Communes, avec garde-fou Abomey-Calavi.
    texte_norm = preparer(texte_fon or "", tons=False)
    a_calavi = "calavi" in jetons or "calavi" in texte_norm
    for forme, marche in COMMUNES_VERS_MARCHE.items():
        if marche in marches_trouves:
            continue
        hits = []
        for jeton in jetons:  # pas de fusion : trop de faux amis (alɔ mɛ ~ abomɛ)
            j, f = _plier(jeton), _plier(forme)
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
                    "commune associée au marché (à faire valider par un locuteur)",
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
        if marches_trouves:
            res.relance = RELANCE_PRODUIT
        else:
            res.relance = RELANCE_RIEN
    elif len(produits_trouves) > 1:
        res.relance = RELANCE_AMBIGU
    else:
        res.relance = RELANCE_AUCUNE

    if res.relance:
        res.message_relance_fr = MESSAGES_RELANCE[res.relance]
    return res


def reperer_dict(texte_fon: str) -> dict:
    """Même chose, sous forme de dictionnaire (pratique pour les scripts)."""
    return reperer(texte_fon).en_dict()
