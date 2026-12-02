"""Toutes les phrases du service. Rien n'est écrit en dur dans moteur.py."""

from __future__ import annotations

from app.dialogue.nombres import date_en_lettres, en_lettres, francs
from app.services.calculs import (
    arrondir_au_franc,
    marche_net_le_plus_eleve,
    marche_prix_le_plus_eleve,
    vers_100kg,
)
from app.services.source_prix import ORDRE_MARCHES
from app.services.transport import (  # noqa: F401 — réexporté pour le moteur
    TOUCHE_COMMUNE,
)


def _texte_commune_c10() -> str:
    """C10 aligné sur TOUCHE_COMMUNE (touche 1 = 1re commune, …, 0 = autre)."""
    parties = [f"{TOUCHE_COMMUNE[str(i)]} {i}" for i in range(1, 10)]
    return "Votre commune ? " + ", ".join(parties) + ", autre 0."


# Phrases fixes (mêmes identifiants que app/voix/phrases.csv)
TEXTES = {
    # Ancien parcours (gardé pour tests / clips) — le moteur ne les joue plus.
    "A01": "Bonjour. Ici le service des prix agricoles. Nos prix viennent du système public d'information sur les marchés et sont vérifiés par une personne.",
    "P00": "Pour le maïs, tapez 1. Pour le soja, tapez 2. Pour le haricot, tapez 3.",
    "M01": "Pour les prix sur 3 marchés, Bohicon, Houndjro (Abomey) et Azogotchébou (Covè), tapez 1.",
    "M02": "Pour juger l'offre d'un acheteur, tapez 2.",
    "M03": "Pour poser votre question à voix haute, tapez 3.",
    "M03B": "Pour poser votre question à voix haute, tapez 3 : bientôt disponible.",
    "M04": "Pour réécouter, tapez 4.",
    "V05": "Cette fonction arrive bientôt.",
    "AV01": "Ce prix est un repère, pas une garantie.",
    "AV02": "Source : le système public d'information sur les marchés du Bénin.",
    "E01": "Cette touche n'est pas valide.",
    "S01": "Je n'ai rien entendu.",
    "N01": "Je n'ai pas compris.",
    "F01": "Merci de votre appel. Au revoir.",
    "O01": "Tapez le prix proposé pour un sac de 100 kilos, puis dièse.",
    "O02": "Ce montant n'est pas valide.",
    "X01": "Posez votre question après le bip.",
    "D01": "Il n'y a pas de prix récent pour ce produit.",
    "X02": "Votre question est trop longue. Posez-la en une phrase courte.",
    "X03": "Je peux donner le prix du maïs, du soja ou du haricot, ou juger l'offre d'un acheteur.",
    "V01": "Pour le maïs blanc, tapez 1. Pour le maïs jaune, tapez 2.",
    "V02": "Pour le haricot blanc, tapez 1. Pour le haricot noir, tapez 2. Pour le haricot rouge, tapez 3.",
    "O03": "Je n'ai pas bien compris le montant.",
    "O04": "Si c'est un sac de 100 kilos, tapez 1. Sinon, tapez 2.",
    "D02": "Il n'y a pas de prix récent pour ce produit sur ce marché.",
    "C01": "Pour compter le transport, d'où partez-vous ? Abomey, tapez 1. Agbangnizoun, tapez 2. Bohicon, tapez 3. Covè, tapez 4. Djidja, tapez 5. Ouinhi, tapez 6. Zagnanado, tapez 7. Za-Kpota, tapez 8. Zogbodomey, tapez 9. Autre commune, tapez 0.",
    "O05": "Si c'est le prix d'un kilo, tapez 1. Si c'est le prix d'un sac de 100 kilos, tapez 2. Pour un autre sac, tapez 3.",
    # Parcours court
    "A10": "Prix agricoles du Zou. Tapez votre produit, ou 9 pour parler.",
    "P10": "Maïs blanc, 1. Maïs jaune, 2. Soja, 3. Haricot blanc, 4. Haricot rouge, 5. Haricot noir, 6.",
    "AV10": "Source : système public des marchés.",
    "R10": "Autres marchés, 1. Juger une offre, 2. Autre produit, 3. Réécouter, 4.",
    "R10B": "Juger une offre, 2. Autre produit, 3. Réécouter, 4.",
    "O10": "Prix de l'acheteur pour un sac de 100 kilos, puis dièse.",
    "C10": _texte_commune_c10(),
    "R11": "Détail par marché, 1. Autre offre, 2. Autre produit, 3. Réécouter, 4.",
    "X10": "Après le bip, dites le produit et le marché.",
    "V10": "Blanc, 1. Jaune, 2.",
    "V20": "Blanc, 1. Rouge, 2. Noir, 3.",
    "XR1": "Je n'ai pas compris. Dites seulement le produit.",
    "E10": "Touche non valide.",
}

NOMS_PRODUITS = {
    "mais": "Maïs blanc",
    "soja": "Soja",
    "haricot": "Haricot blanc",
    "mais blanc": "Maïs blanc",
    "mais jaune": "Maïs jaune",
    "haricot blanc": "Haricot blanc",
    "haricot noir": "Haricot noir",
    "haricot rouge": "Haricot rouge",
}
TOUCHE_PRODUIT = {"1": "mais", "2": "soja", "3": "haricot"}
TOUCHE_PRODUIT_DIRECT = {
    "1": "mais blanc",
    "2": "mais jaune",
    "3": "soja",
    "4": "haricot blanc",
    "5": "haricot rouge",
    "6": "haricot noir",
}

# Couleur demandée quand l'appelant ne l'a pas dite (jamais devinée).
CHOIX_VARIETES = {
    "mais": ("V10", {"1": "blanc", "2": "jaune"}),
    "haricot": ("V20", {"1": "blanc", "2": "rouge", "3": "noir"}),
}


def _prix_annonce_kg(p: dict) -> int:
    """Prix au kilo annoncé : franc le plus proche (pas aux 5 F)."""
    brut = p["prix_kg"] if p.get("prix_kg") is not None else p["prix_fcfa"]
    return arrondir_au_franc(brut)


def phrase_entete_prix(produit: str) -> str:
    return f"{NOMS_PRODUITS[produit]}, prix au kilo."


def phrase_marche(p: dict) -> str:
    prix = _prix_annonce_kg(p)
    return (
        f"{p['marche']} : {en_lettres(prix)} {francs(prix)}, "
        f"relevé le {date_en_lettres(p['date_releve'])}."
    )


def phrase_cent_kilos(p: dict) -> str:
    if p.get("prix_100kg") is not None:
        total = int(p["prix_100kg"])
    else:
        total = vers_100kg(float(p.get("prix_kg", p["prix_fcfa"])))
    return (
        f"Prix au sac de cent kilos à {p['marche']} : "
        f"environ {en_lettres(total)} {francs(total)}."
    )


# Unité de la réponse = unité de l'offre : "kg" (franc par kilo) ou "sac" (sac de 100 kg).
# (unité longue, unité courte, « par … »)
_UNITES = {
    "kg": ("le kilo", "le kilo", "par kilo"),
    "sac": ("le sac de cent kilos", "le sac", "par sac"),
}


def _en_unite(valeur_kg: float, unite: str) -> int:
    """Montant annoncé, arrondi au franc : au kilo, ou ×100 pour un sac de 100 kg."""
    return arrondir_au_franc(valeur_kg * 100 if unite == "sac" else valeur_kg)


def _f(n: int) -> str:
    return f"{en_lettres(n)} {francs(n)}"


def phrase_offre_kilo(offre_kg: float, unite: str = "kg") -> str:
    offre = _en_unite(offre_kg, unite)
    return f"L'acheteur propose {_f(offre)} {_UNITES[unite][0]}."


# Conclusion dite en premier : l'offre comparée au marché qui rapporte le plus.
CONCLUSIONS_OFFRE = {
    "au-dessus": "Cette offre est avantageuse pour vous.",
    "proche": "Cette offre est correcte.",
    "en dessous": "Cette offre est trop basse.",
}

# Verdict court pour les autres marchés (mêmes seuils ±5 % que juger_offre).
_VERDICTS_COURTS = {
    "au-dessus": "l'offre est meilleure",
    "proche": "à peu près comme l'offre",
    "en dessous": "mieux que l'offre",
}


def _avec_net(c: dict, commune: str | None) -> bool:
    return bool(commune) and c.get("net_kg") is not None


def _valeur_kg(c: dict, commune: str | None) -> float:
    """Ce que le paysan gagne au marché : net (prix − transport) si connu, sinon prix."""
    return c["net_kg"] if _avec_net(c, commune) else c["reference_kg"]


def marche_le_plus_rentable(
    marches: list[dict], commune: str | None, unite: str = "kg"
) -> dict | None:
    """Marché qui rapporte le plus (au franc, dans l'unité annoncée).

    Avec la commune : comparé après transport (seulement les marchés dont le
    transport est connu, s'il y en a). Égalité : le premier dans l'ordre
    (marché dit en premier). Aucun marché avec prix : None.
    """
    avec_prix = [c for c in marches if c.get("reference_kg") is not None]
    nets = [c for c in avec_prix if _avec_net(c, commune)]
    candidats = nets or avec_prix
    if not candidats:
        return None
    return max(candidats, key=lambda c: _en_unite(_valeur_kg(c, commune), unite))


def _phrase_ecart(offre: int, gain: int) -> str:
    ecart = offre - gain
    if ecart > 0:
        return f"Avec l'acheteur, vous gagnez {_f(ecart)} de plus."
    if ecart < 0:
        return f"Avec l'acheteur, vous gagnez {_f(-ecart)} de moins."
    return "Avec l'acheteur, vous gagnez autant."


def _detail_un_marche(
    c: dict, offre_kg: float, commune: str | None, unite: str = "kg"
) -> list[str]:
    """Explication complète pour un marché : prix, date, transport, gain, écart."""
    _, court, par = _UNITES[unite]
    ref = _en_unite(c["reference_kg"], unite)
    phrases = [
        f"Si vous vendez vous-même à {c['marche']}, {court} se vend {_f(ref)}, "
        f"relevé le {date_en_lettres(c['date_releve'])}."
    ]
    gain = ref
    if _avec_net(c, commune):
        cout = _en_unite(c["transport_kg"], unite)
        gain = _en_unite(c["net_kg"], unite)
        estime = c.get("statut_transport") != "verifie"
        phrases.append(
            f"Le transport depuis {commune} coûte environ {_f(cout)} {court}"
            + (", c'est une estimation." if estime else ".")
        )
        phrases.append(f"Il vous reste donc environ {_f(gain)} {par}.")
    elif commune:
        phrases.append("Le coût du transport vers ce marché n'est pas connu.")
    phrases.append(_phrase_ecart(_en_unite(offre_kg, unite), gain))
    return phrases


# Alias conservé pour les tests de clarté (ancienne signature).
phrases_offre_detail_marche = _detail_un_marche


def marche_en_tete(liste: list[dict]) -> dict:
    """Marché au prix le plus élevé (au franc) ; sinon le premier dans ORDRE_MARCHES."""
    avec_prix = [
        p
        for p in liste
        if p.get("prix_kg") is not None or p.get("prix_fcfa") is not None
    ]
    comparaisons = [
        {
            "marche": p["marche"],
            "reference_kg": float(p.get("prix_kg", p["prix_fcfa"])),
        }
        for p in avec_prix
    ]
    nom = marche_prix_le_plus_eleve(comparaisons)
    if nom is not None:
        return next(p for p in avec_prix if p["marche"] == nom)
    par_nom = {p["marche"]: p for p in avec_prix}
    for marche in ORDRE_MARCHES:
        if marche in par_nom:
            return par_nom[marche]
    return avec_prix[0]


def phrase_prix_resume(produit: str, p: dict, n_marches: int, en_tete: bool) -> str:
    """Résumé d'un prix au kilo (avec mention « le plus élevé » si pertinent)."""
    prix = _prix_annonce_kg(p)
    base = (
        f"{NOMS_PRODUITS[produit]} : {en_lettres(prix)} {francs(prix)} le kilo, "
        f"à {p['marche']}"
    )
    if en_tete and n_marches >= 2:
        return f"{base}, le plus élevé des {n_marches} marchés."
    return f"{base}."


def phrase_releve(p: dict) -> str:
    return f"Relevé le {date_en_lettres(p['date_releve'])}."


def phrases_autres_marches(liste: list[dict], tete: dict) -> list[str]:
    """Autres marchés + sac de 100 kg au marché en tête."""
    phrases: list[str] = []
    for p in liste:
        if p["marche"] == tete["marche"]:
            continue
        prix = _prix_annonce_kg(p)
        phrases.append(
            f"{p['marche']} : {en_lettres(prix)} {francs(prix)}, "
            f"relevé le {date_en_lettres(p['date_releve'])}."
        )
    if tete.get("prix_100kg") is not None:
        total = int(tete["prix_100kg"])
    else:
        total = vers_100kg(float(tete.get("prix_kg", tete["prix_fcfa"])))
    phrases.append(
        f"Le sac de cent kilos à {tete['marche']} : "
        f"{en_lettres(total)} {francs(total)}."
    )
    return phrases


_VERDICT_RESTERAIT = {
    "au-dessus": "au-dessus de",
    "proche": "proche de",
    "en dessous": "en dessous de",
}
_VERDICT_PRIX_ELEVE = {
    "au-dessus": "au-dessus du",
    "proche": "proche du",
    "en dessous": "en dessous du",
}


def _marche_retenu_net(marches: list[dict]) -> dict | None:
    nom = marche_net_le_plus_eleve(marches)
    if nom:
        return next(c for c in marches if c["marche"] == nom)
    return next((c for c in marches if c.get("net_kg") is not None), None)


def _marche_retenu_prix(marches: list[dict]) -> dict | None:
    nom = marche_prix_le_plus_eleve(marches)
    if nom:
        return next(c for c in marches if c["marche"] == nom)
    return next((c for c in marches if c.get("reference_kg") is not None), None)


def phrases_offre_resume(o: dict, unite: str = "kg") -> list[str]:
    """Deux phrases : verdict court, puis le marché retenu."""
    if unite not in _UNITES:
        unite = "kg"
    marches = o.get("marches") or [
        {
            "marche": o["marche"],
            "reference_kg": o["reference_kg"],
            "date_releve": o["date_releve"],
            "verdict": o.get("verdict"),
        }
    ]
    offre = _en_unite(o["offre_kg"], unite)
    court = _UNITES[unite][1]
    commune = o.get("commune")
    avec_net = bool(commune) and any(c.get("net_kg") is not None for c in marches)

    if avec_net:
        retenu = _marche_retenu_net(marches)
        if retenu is None:
            return [f"{_f(offre)} {court}."]
        prep = _VERDICT_RESTERAIT.get(retenu.get("verdict"), "proche de")
        j1 = f"{_f(offre)} {court} : l'offre est {prep} ce qui vous resterait."
        net = _en_unite(retenu["net_kg"], unite)
        estime = (
            ", transport estimé" if retenu.get("statut_transport") != "verifie" else ""
        )
        j2 = (
            f"Le mieux : {retenu['marche']}, il vous resterait {_f(net)}"
            f"{estime}, relevé le {date_en_lettres(retenu['date_releve'])}."
        )
        return [j1, j2]

    retenu = _marche_retenu_prix(marches)
    if retenu is None:
        return [f"{_f(offre)} {court}."]
    prep = _VERDICT_PRIX_ELEVE.get(retenu.get("verdict"), "proche du")
    j1 = f"{_f(offre)} {court} : l'offre est {prep} prix le plus élevé."
    prix = _en_unite(retenu["reference_kg"], unite)
    j2 = (
        f"{_f(prix)} à {retenu['marche']}, "
        f"relevé le {date_en_lettres(retenu['date_releve'])}."
    )
    return [j1, j2]


def phrase_offre_marche(c: dict, commune: str | None = None, unite: str = "kg") -> str:
    """Détail d'un marché pour le menu « détail par marché »."""
    if c.get("reference_kg") is None:
        return f"À {c['marche']}, pas de prix récent."
    court = _UNITES[unite][1]
    date = date_en_lettres(c["date_releve"])
    ref = _en_unite(c["reference_kg"], unite)
    if _avec_net(c, commune):
        cout = _en_unite(c["transport_kg"], unite)
        net = _en_unite(c["net_kg"], unite)
        estime = (
            ", c'est une estimation" if c.get("statut_transport") != "verifie" else ""
        )
        return (
            f"{c['marche']} : {_f(ref)} {court}, relevé le {date}. "
            f"Transport {_f(cout)}{estime} ; il vous resterait {_f(net)}."
        )
    return f"{c['marche']} : {_f(ref)} {court}, relevé le {date}."


def phrases_offre_detail(o: dict, unite: str = "kg") -> list[str]:
    """Détail par marché (parcours court, touche 1 après une offre)."""
    marches = o.get("marches") or [
        {
            "marche": o["marche"],
            "reference_kg": o.get("reference_kg"),
            "date_releve": o.get("date_releve"),
        }
    ]
    return [phrase_offre_marche(c, o.get("commune"), unite) for c in marches]


def phrase_offre_autre_marche(c: dict, commune: str | None, unite: str = "kg") -> str:
    """Une phrase courte pour un autre marché (ou « pas de prix récent »)."""
    if c.get("reference_kg") is None:
        return f"À {c['marche']}, pas de prix récent."
    court = _UNITES[unite][1]
    date = date_en_lettres(c["date_releve"])
    verdict = _VERDICTS_COURTS.get(c.get("verdict"), "l'offre a été comparée")
    if _avec_net(c, commune):
        net = _en_unite(c["net_kg"], unite)
        estime = " estimé" if c.get("statut_transport") != "verifie" else ""
        return (
            f"À {c['marche']}, relevé le {date}, il vous reste "
            f"environ {_f(net)} après transport{estime} : {verdict}."
        )
    ref = _en_unite(c["reference_kg"], unite)
    return (
        f"À {c['marche']}, {court} se vend {_f(ref)}, " f"relevé le {date} : {verdict}."
    )


def phrase_meilleur_choix(
    meilleur: dict, offre_kg: float, commune: str | None, unite: str = "kg"
) -> str:
    """Dernière phrase : le choix qui arrange le paysan.

    Offre avantageuse ou correcte (±5 % du marché qui rapporte le plus) :
    vendre à l'acheteur, sans transport ni déplacement. Offre trop basse :
    le marché qui rapporte le plus, avec ce qu'il gagne de plus.
    Même verdict que la conclusion du début : les deux ne se contredisent pas.
    """
    if meilleur.get("verdict") == "en dessous":
        par = _UNITES[unite][2]
        offre = _en_unite(offre_kg, unite)
        gain = _en_unite(_valeur_kg(meilleur, commune), unite)
        return (
            f"Le meilleur choix pour vous : vendre à {meilleur['marche']}. "
            f"Vous gagneriez environ {_f(gain - offre)} de plus {par}."
        )
    # Le transport n'est cité que s'il a été compté (commune connue).
    evite = "le transport et le déplacement" if commune else "le déplacement"
    if meilleur.get("verdict") == "au-dessus":
        raison = f"Il paie plus que le marché, et vous évitez {evite}."
    else:
        raison = f"L'écart est petit, et vous évitez {evite}."
    return f"Le meilleur choix pour vous : vendre à l'acheteur. {raison}"


def phrases_offre(o: dict, unite: str = "kg") -> list[str]:
    """Verdict d'offre, clair pour le paysan, dans l'unité de l'offre.

    1. l'offre redite ; 2. la conclusion (avantageuse, correcte, trop basse)
    face au marché qui rapporte le plus après transport (seuils ±5 % de
    juger_offre) ; 3. le calcul chiffré pour ce marché ; 4. une phrase courte
    par autre marché, dans l'ordre (marché dit en premier) ; 5. le meilleur
    choix, cohérent avec la conclusion.
    ``unite`` : "kg" ou "sac" (sac de 100 kilos).
    """
    if unite not in _UNITES:
        unite = "kg"
    marches = o.get("marches")
    if not marches:
        # Ancien format (un seul marché) : services qui ne renvoient pas « marches ».
        marches = [
            {
                "marche": o["marche"],
                "reference_kg": o["reference_kg"],
                "date_releve": o["date_releve"],
                "verdict": o.get("verdict"),
            }
        ]
    commune = o.get("commune")
    offre_kg = o["offre_kg"]
    phrases = [phrase_offre_kilo(offre_kg, unite)]
    meilleur = marche_le_plus_rentable(marches, commune, unite)
    if meilleur is None:
        phrases += [phrase_offre_autre_marche(c, commune, unite) for c in marches]
        return phrases
    dit = next((c for c in marches if c["marche"] == o.get("marche_dit")), None)
    if dit is not None and dit.get("reference_kg") is None:
        # Marché dit sans prix : on le dit tout de suite (marché cité en premier).
        phrases.append(phrase_offre_autre_marche(dit, commune, unite))
    else:
        dit = None
    conclusion = CONCLUSIONS_OFFRE.get(meilleur.get("verdict"))
    if conclusion:
        phrases.append(conclusion)
    phrases += _detail_un_marche(meilleur, offre_kg, commune, unite)
    phrases += [
        phrase_offre_autre_marche(c, commune, unite)
        for c in marches
        if c is not meilleur and c is not dit
    ]
    if conclusion:
        phrases.append(phrase_meilleur_choix(meilleur, offre_kg, commune, unite))
    return phrases


def phrase_offre_sac(montant: int) -> str:
    """Rappelle le montant dit pour un sac dont le poids n'est pas précisé."""
    return f"L'acheteur propose {en_lettres(montant)} {francs(montant)} le sac."


def phrase_offre_montant(montant: int) -> str:
    """Rappelle le montant dit quand l'unité (kilo ou sac) n'est pas précisée."""
    return f"L'acheteur propose {en_lettres(montant)} {francs(montant)}."
