"""Normalisation du fon écrit et calcul du taux d'erreur (WER, CER).

Les règles « avec tons / sans tons » suivent la carte du modèle
finanfa-tech/finanfa-fon-asr-v6 : minuscules, ponctuation retirée,
comparaison en Unicode NFD ; « sans tons » enlève les diacritiques.
"""

from __future__ import annotations

import re
import unicodedata

# Lettres fon fréquentes, conservées après nettoyage.
_LETTRES = (
    "abcdefghijklmnopqrstuvwxyz"
    "àáâãäèéêëìíîïòóôõöùúûüýÿ"
    "ǎěǐǒǔ"
    "ɛɔɖƒɣɲŋʋ"
    "đ"  # parfois présent dans des vocabulaires (MMS)
)


def preparer(texte: str, tons: bool = True) -> str:
    """Minuscules, NFD, ponctuation remplacée par des espaces, tons optionnels."""
    t = unicodedata.normalize("NFD", str(texte).lower())
    if not tons:
        t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    conserve = set(_LETTRES + _LETTRES.upper() + "0123456789'’ -")
    # Après NFD, les lettres de base restent, les tons sont des marques Mn.
    # On garde les lettres, chiffres, apostrophes, espaces ; le reste devient espace.
    out = []
    for c in t:
        cat = unicodedata.category(c)
        if cat == "Mn":
            if tons:
                out.append(c)
        elif (
            c in conserve
            or cat.startswith("L")
            or cat.startswith("N")
            or c in (" ", "\t")
        ):
            if c in ("’",):
                out.append("'")
            elif c == "-":
                out.append(" ")
            else:
                out.append(c)
        else:
            out.append(" ")
    t = re.sub(r"\s+", " ", "".join(out)).strip()
    return t


def mots(texte: str, tons: bool = True) -> list[str]:
    t = preparer(texte, tons=tons)
    return t.split() if t else []


def distance(a: str, b: str) -> int:
    """Distance d'édition (Levenshtein) entre deux chaînes."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if abs(len(a) - len(b)) > 8:
        return abs(len(a) - len(b))
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            ins, delete, sub = cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + (ca != cb)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


def _compte_operations(ref: list[str], hyp: list[str]) -> int:
    """Nombre d'insertions, suppressions et substitutions (alignement de mots)."""
    n, m = len(ref), len(hyp)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cout = 0 if ref[i - 1] == hyp[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cout)
    return dp[n][m]


def wer(reference: str, hypothese: str, tons: bool = True) -> dict:
    ref, hyp = mots(reference, tons), mots(hypothese, tons)
    n = len(ref)
    erreurs = _compte_operations(ref, hyp)
    return {
        "erreurs": erreurs,
        "mots_ref": n,
        "wer": (erreurs / n) if n else (0.0 if not hyp else 1.0),
    }


def cer(reference: str, hypothese: str, tons: bool = True) -> dict:
    ref = preparer(reference, tons).replace(" ", "")
    hyp = preparer(hypothese, tons).replace(" ", "")
    n = len(ref)
    erreurs = (
        distance(ref, hyp)
        if (n <= 400 and len(hyp) <= 400)
        else _compte_operations(list(ref), list(hyp))
    )
    return {
        "erreurs": erreurs,
        "caracteres_ref": n,
        "cer": (erreurs / n) if n else (0.0 if not hyp else 1.0),
    }


def wer_cer(reference: str, hypothese: str) -> dict:
    """Mesures avec et sans tons, comme sur la carte du modèle v6."""
    wt, wst = wer(reference, hypothese, True), wer(reference, hypothese, False)
    ct, cst = cer(reference, hypothese, True), cer(reference, hypothese, False)
    return {
        "wer_avec_tons": wt["wer"],
        "wer_sans_tons": wst["wer"],
        "cer_avec_tons": ct["cer"],
        "cer_sans_tons": cst["cer"],
        "mots_ref": wt["mots_ref"],
        "erreurs_mots_avec_tons": wt["erreurs"],
        "erreurs_mots_sans_tons": wst["erreurs"],
    }
