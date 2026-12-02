"""Moteur de dialogue : machine à états, indépendante du canal.

Il reçoit un Evenement et renvoie un Tour. Il ne lit ni la base ni le réseau :
les données arrivent par l'objet Services.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.dialogue import textes_fr as T
from app.services.calculs import arrondir_au_franc, vers_100kg

MAX_ERREURS = 3
MAX_CHIFFRES = 7
# Silences (millisecondes) joués APRÈS une phrase : entre deux phrases, et avant
# le menu (ou la relance) qui suit une réponse.
PAUSE_PHRASES_MS = 300
PAUSE_MENU_MS = 1000
CHIFFRES = list("0123456789")


class Segment(BaseModel):
    langue: Literal["fr", "fon", "yo"]
    texte: str


class Phrase(BaseModel):
    id: str
    texte: str
    audio: str | None = None
    # Silence à observer après la phrase (0 pour la dernière du tour).
    pause_ms: int = 0
    gabarit: str | None = None
    valeurs: dict[str, Any] = Field(default_factory=dict)
    segments: list[Segment] | None = None


class Tour(BaseModel):
    etat: str
    phrases: list[Phrase]
    attente: str  # touche | voix | montant | fin
    touches_valides: list[str] = []
    delai_s: int = 6
    fin: bool = False
    # False seulement pour le tour de fin : une touche pendant l'audio est acceptée.
    interruptible: bool = True


class Evenement(BaseModel):
    type: str  # DECROCHE | TOUCHE | VOIX | SILENCE | RACCROCHE
    valeur: str | None = None


@dataclass
class Services:
    prix: Callable[[str], list[dict]]
    # offre(produit, montant_sac_100kg, marche=None) : marche = nom FAO exact ou None.
    offre: Callable[..., dict | None]
    journal: Callable[[str, str, str], None] = lambda appel_id, etape, entree: None
    # Question vocale : question(valeur, langue="fr") -> dict (voir question_voix.py).
    # None = pas d'IA branchée → « bientôt disponible ».
    question: Callable[..., dict] | None = None
    # Coûts de transport branchés : on demande la commune avant de juger une offre.
    transport_actif: bool = False


@dataclass
class Session:
    appel_id: str
    etat: str = "ACCUEIL"
    langue: str = "fr"
    produit: str | None = None
    tour_courant: Tour | None = None
    repetition: list[Phrase] | None = None
    dernier_tour: Tour | None = None
    nb_erreurs: int = 0
    nb_silences: int = 0
    montant: str = ""
    avertissement_dit: bool = False
    voix: dict | None = None
    marche_offre: str | None = None
    # Après choix produit : "offre" → OFFRE_MONTANT au lieu de _prix.
    apres_produit: str | None = None
    commune: str | None = None
    offre_en_attente: int | None = None
    unite_offre: str | None = None
    # Parcours court : liste et tête pour « autres marchés » / réécoute.
    derniers_prix: list[dict] = field(default_factory=list)
    marche_tete: dict | None = None
    derniere_offre: dict | None = None
    unite_derniere_offre: str | None = None
    nb_voix_echecs: int = 0


class Moteur:
    def __init__(
        self,
        services: Services,
        voix_active: bool = False,
        delai_voix: int = 8,
        pause_phrases_ms: int = PAUSE_PHRASES_MS,
        pause_menu_ms: int = PAUSE_MENU_MS,
        langues: Sequence[str] = ("fr",),
        langue_defaut: str = "fr",
    ):
        self.services = services
        self.voix_active = voix_active
        self.delai_voix = delai_voix
        self.pause_phrases_ms = max(0, int(pause_phrases_ms))
        self.pause_menu_ms = max(0, int(pause_menu_ms))
        # Langue sur la Session uniquement (le Moteur est partagé entre appels).
        self.langues = tuple(langues) or ("fr",)
        self.langue_defaut = langue_defaut if langue_defaut in self.langues else "fr"

    def nouvelle_session(self, appel_id: str) -> Session:
        return Session(appel_id=appel_id)

    # ---------- point d'entrée ----------
    def traiter(self, sess: Session, ev: Evenement) -> Tour:
        self.services.journal(sess.appel_id, sess.etat, f"{ev.type}:{ev.valeur or ''}")
        if sess.etat == "FIN" or ev.type == "RACCROCHE":
            return self._fin(sess)
        if ev.type == "DECROCHE" and sess.etat == "ACCUEIL":
            return self._decroche(sess)
        if ev.type == "SILENCE":
            return self._silence(sess)
        if ev.type == "TOUCHE":
            return self._touche(sess, ev.valeur or "")
        if ev.type == "VOIX" and sess.etat == "QUESTION_VOIX":
            return self._question_voix(sess, ev.valeur or "")
        return self._erreur(sess)

    @property
    def _voix_prete(self) -> bool:
        return self.voix_active and self.services.question is not None

    def _decroche(self, sess: Session) -> Tour:
        """Si plusieurs langues : L10 d'abord. Un chiffre pendant L10 = langue, pas produit."""
        if len(self.langues) > 1:
            touches = [str(i) for i in range(1, len(self.langues) + 1)]
            return self._tour(
                sess,
                "CHOIX_LANGUE",
                [self._phrase_l10()],
                touches=touches,
                delai=4,
                repetition=[self._phrase_l10()],
            )
        sess.langue = self.langues[0]
        return self._accueil(sess)

    def _accueil(self, sess: Session) -> Tour:
        return self._tour(
            sess,
            "CHOIX_PRODUIT",
            [self._p("A10"), self._p("P10")],
            touches=["1", "2", "3", "4", "5", "6", "9"],
            repetition=[self._p("P10")],
        )

    def _choisir_langue(self, sess: Session, t: str) -> Tour:
        try:
            idx = int(t) - 1
        except ValueError:
            return self._erreur(sess)
        if 0 <= idx < len(self.langues):
            self._ok(sess)
            sess.langue = self.langues[idx]
            return self._accueil(sess)
        return self._erreur(sess)

    # ---------- touches ----------
    def _touche(self, sess, t):
        if sess.etat == "CHOIX_LANGUE":
            return self._choisir_langue(sess, t)

        if sess.etat == "CHOIX_PRODUIT":
            if t in T.TOUCHE_PRODUIT_DIRECT:
                self._ok(sess)
                sess.produit = T.TOUCHE_PRODUIT_DIRECT[t]
                action = sess.apres_produit
                sess.apres_produit = None
                if action == "offre":
                    sess.montant = ""
                    sess.marche_offre = None
                    sess.unite_offre = "sac"
                    return self._tour(
                        sess,
                        "OFFRE_MONTANT",
                        [self._p("O10")],
                        attente="montant",
                        touches=CHIFFRES + ["#"],
                        repetition=[self._p("O10")],
                    )
                return self._prix(sess)
            if t == "9":
                self._ok(sess)
                return self._demander_voix(sess)
            return self._erreur(sess)

        if sess.etat == "APRES_PRIX":
            return self._apres_prix(sess, t)

        if sess.etat == "APRES_OFFRE":
            return self._apres_offre(sess, t)

        if sess.etat == "OFFRE_MONTANT":
            return self._montant(sess, t)

        if sess.etat == "QUESTION_VOIX":
            # Une touche pendant la question : retour au choix produit.
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )

        if sess.etat == "CHOIX_VARIETE":
            return self._variete(sess, t)

        if sess.etat == "CONFIRMER_SAC":
            return self._confirmer_sac(sess, t)

        if sess.etat == "CHOISIR_UNITE":
            return self._choisir_unite(sess, t)

        if sess.etat == "CHOIX_COMMUNE":
            return self._choisir_commune(sess, t)

        return self._erreur(sess)

    def _demander_voix(self, sess: Session) -> Tour:
        if not self._voix_prete:
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("V05"), self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )
        return self._tour(
            sess,
            "QUESTION_VOIX",
            [self._p("X10")],
            attente="voix",
            delai=self.delai_voix,
            repetition=[self._p("X10")],
        )

    def _apres_prix(self, sess, t):
        if t == "1":
            self._ok(sess)
            liste = sess.derniers_prix
            tete = sess.marche_tete
            if not liste or tete is None:
                return self._accueil(sess)
            phrases = self._phrases_autres_marches(liste, tete)
            menu = [self._p("R10B")]
            return self._reponse_courte(
                sess,
                "APRES_PRIX",
                phrases,
                menu,
                touches=["2", "3", "4", "9"],
            )
        if t == "2":
            self._ok(sess)
            sess.montant = ""
            sess.unite_offre = "sac"
            return self._tour(
                sess,
                "OFFRE_MONTANT",
                [self._p("O10")],
                attente="montant",
                touches=CHIFFRES + ["#"],
                repetition=[self._p("O10")],
            )
        if t == "3":
            self._ok(sess)
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )
        if t == "4" and sess.dernier_tour is not None:
            self._ok(sess)
            rejoue = sess.dernier_tour
            sess.tour_courant = rejoue
            return rejoue
        if t == "9":
            self._ok(sess)
            return self._demander_voix(sess)
        return self._erreur(sess)

    def _apres_offre(self, sess, t):
        if t == "1":
            self._ok(sess)
            offre = sess.derniere_offre
            if offre is None:
                return self._accueil(sess)
            unite = sess.unite_derniere_offre or "sac"
            phrases = self._phrases_offre_detail(offre, unite)
            menu = [self._p("R11")]
            return self._reponse_courte(
                sess,
                "APRES_OFFRE",
                phrases,
                menu,
                touches=["1", "2", "3", "4", "9"],
            )
        if t == "2":
            self._ok(sess)
            sess.montant = ""
            sess.unite_offre = "sac"
            return self._tour(
                sess,
                "OFFRE_MONTANT",
                [self._p("O10")],
                attente="montant",
                touches=CHIFFRES + ["#"],
                repetition=[self._p("O10")],
            )
        if t == "3":
            self._ok(sess)
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )
        if t == "4" and sess.dernier_tour is not None:
            self._ok(sess)
            rejoue = sess.dernier_tour
            sess.tour_courant = rejoue
            return rejoue
        if t == "9":
            self._ok(sess)
            return self._demander_voix(sess)
        return self._erreur(sess)

    # ---------- question à voix haute ----------
    def _relance_voix(self, sess):
        """1er échec → XR1 (+ X10) ; 2e → P10 au clavier."""
        sess.nb_voix_echecs += 1
        if sess.nb_voix_echecs >= 2:
            self._ok(sess)
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )
        return self._tour(
            sess,
            "QUESTION_VOIX",
            [self._p("XR1"), self._p("X10")],
            attente="voix",
            delai=self.delai_voix,
            repetition=[self._p("X10")],
        )

    def _question_voix(self, sess, valeur):
        if not self._voix_prete:
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("V05"), self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )
        try:
            res = self.services.question(valeur, langue=sess.langue)
        except TypeError:
            # Anciens fakes : question(valeur) sans langue.
            try:
                res = self.services.question(valeur)
            except Exception:  # noqa: BLE001
                res = {"erreur": "ia"}
        except Exception:  # noqa: BLE001 — l'appel ne doit jamais planter
            res = {"erreur": "ia"}
        erreur = res.get("erreur")
        if erreur in ("trop_long", "vide"):
            sess.nb_erreurs += 1
            if sess.nb_erreurs >= MAX_ERREURS:
                return self._fin(sess, [self._p("N01"), self._p("F01")])
            msg = "X02" if erreur == "trop_long" else "N01"
            return self._tour(
                sess,
                "QUESTION_VOIX",
                [self._p(msg), self._p("X10")],
                attente="voix",
                delai=self.delai_voix,
                repetition=[self._p("X10")],
            )
        if erreur:
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("V05"), self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )

        if res.get("relance"):
            return self._relance_voix(sess)

        intention = res.get("intention")
        if intention not in ("prix", "juger_offre"):
            return self._relance_voix(sess)

        self._ok(sess)
        sess.nb_voix_echecs = 0
        famille = res.get("famille") or (sess.produit or "").split(" ")[0] or None
        if famille not in T.TOUCHE_PRODUIT.values():
            return self._relance_voix(sess)
        if res.get("commune") and sess.commune is None:
            sess.commune = res["commune"]
        sess.voix = {
            "intention": intention,
            "famille": famille,
            "marche": res.get("marche"),
            "montant": res.get("montant"),
            "unite": res.get("unite"),
        }
        variete = res.get("variete")
        if (
            famille in T.CHOIX_VARIETES
            and variete not in T.CHOIX_VARIETES[famille][1].values()
        ):
            phrase, choix = T.CHOIX_VARIETES[famille]
            return self._tour(
                sess, "CHOIX_VARIETE", [self._p(phrase)], touches=sorted(choix)
            )
        return self._suite_voix(sess, f"{famille} {variete}" if variete else famille)

    def _variete(self, sess, t):
        famille = (sess.voix or {}).get("famille")
        if famille not in T.CHOIX_VARIETES:
            return self._tour(
                sess,
                "CHOIX_PRODUIT",
                [self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
                repetition=[self._p("P10")],
            )
        choix = T.CHOIX_VARIETES[famille][1]
        if t not in choix:
            return self._erreur(sess)
        self._ok(sess)
        return self._suite_voix(sess, f"{famille} {choix[t]}")

    def _suite_voix(self, sess, produit):
        demande = sess.voix or {}
        sess.produit = produit
        marche = demande.get("marche")
        if demande.get("intention") == "prix":
            sess.voix = None
            return self._prix(sess, marche=marche)

        sess.marche_offre = marche
        montant, unite = demande.get("montant"), demande.get("unite")
        if montant and unite == "kg":
            sess.voix = None
            sess.unite_offre = "kg"
            return self._juger(sess, montant * 100)
        if montant and unite == "100kg":
            sess.voix = None
            sess.unite_offre = "sac"
            return self._juger(sess, montant)
        if montant and unite == "sac":
            return self._tour(
                sess,
                "CONFIRMER_SAC",
                [self._d(T.phrase_offre_sac(montant)), self._p("O04")],
                touches=["1", "2"],
            )
        if montant and unite is None:
            return self._tour(
                sess,
                "CHOISIR_UNITE",
                [self._d(T.phrase_offre_montant(montant)), self._p("O05")],
                touches=["1", "2", "3"],
            )
        sess.voix = None
        sess.montant = ""
        return self._tour(
            sess,
            "OFFRE_MONTANT",
            [self._p("O03"), self._p("O10")],
            attente="montant",
            touches=CHIFFRES + ["#"],
            repetition=[self._p("O10")],
        )

    def _choisir_unite(self, sess, t):
        montant = (sess.voix or {}).get("montant")
        if t in ("1", "2") and montant:
            self._ok(sess)
            sess.voix = None
            sess.unite_offre = "kg" if t == "1" else "sac"
            return self._juger(sess, montant * 100 if t == "1" else montant)
        if t == "3":
            self._ok(sess)
            sess.voix = None
            sess.montant = ""
            return self._tour(
                sess,
                "OFFRE_MONTANT",
                [self._p("O10")],
                attente="montant",
                touches=CHIFFRES + ["#"],
                repetition=[self._p("O10")],
            )
        return self._erreur(sess)

    def _confirmer_sac(self, sess, t):
        demande = sess.voix or {}
        if t == "1" and demande.get("montant"):
            self._ok(sess)
            sess.voix = None
            sess.unite_offre = "sac"
            return self._juger(sess, demande["montant"])
        if t == "2":
            self._ok(sess)
            sess.voix = None
            sess.montant = ""
            return self._tour(
                sess,
                "OFFRE_MONTANT",
                [self._p("O10")],
                attente="montant",
                touches=CHIFFRES + ["#"],
                repetition=[self._p("O10")],
            )
        return self._erreur(sess)

    @staticmethod
    def _est_seul_en_tete(liste: list[dict]) -> bool:
        """True s'il y a un unique marché au prix le plus élevé (au franc)."""
        from app.services.calculs import marche_prix_le_plus_eleve

        comparaisons = [
            {
                "marche": p["marche"],
                "reference_kg": float(p.get("prix_kg", p["prix_fcfa"])),
            }
            for p in liste
            if p.get("prix_kg") is not None or p.get("prix_fcfa") is not None
        ]
        return marche_prix_le_plus_eleve(comparaisons) is not None

    def _avec_av10(self, sess: Session, phrases: list[Phrase]) -> list[Phrase]:
        if sess.avertissement_dit:
            return phrases
        sess.avertissement_dit = True
        return [self._p("AV10")] + phrases

    def _prix(self, sess, marche=None):
        liste = self.services.prix(sess.produit)
        if not liste:
            phrases = self._avec_av10(sess, [self._p("D01")])
            return self._reponse_courte(
                sess,
                "CHOIX_PRODUIT",
                phrases,
                [self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
            )

        phrases: list[Phrase] = []
        if marche is not None:
            du_marche = [p for p in liste if p["marche"] == marche]
            if du_marche:
                tete = du_marche[0]
                en_tete = False
            else:
                phrases.append(self._p("D02"))
                tete = T.marche_en_tete(liste)
                en_tete = self._est_seul_en_tete(liste)
        else:
            tete = T.marche_en_tete(liste)
            en_tete = self._est_seul_en_tete(liste)

        n_marches = sum(
            1
            for p in liste
            if p.get("prix_kg") is not None or p.get("prix_fcfa") is not None
        )
        prix = arrondir_au_franc(tete.get("prix_kg", tete["prix_fcfa"]))
        phrases.append(
            self._g(
                "prix_resume",
                produit=sess.produit,
                prix_kg=prix,
                marche=tete["marche"],
                date=tete["date_releve"],
                n_marches=n_marches,
                en_tete=en_tete,
            )
        )
        phrases.append(self._g("releve", date=tete["date_releve"]))
        phrases = self._avec_av10(sess, phrases)

        sess.derniers_prix = list(liste)
        sess.marche_tete = tete
        menu = [self._p("R10")]
        return self._reponse_courte(
            sess,
            "APRES_PRIX",
            phrases,
            menu,
            touches=["1", "2", "3", "4", "9"],
        )

    def _montant(self, sess, t):
        if len(t) == 1 and t.isdigit():
            if len(sess.montant) >= MAX_CHIFFRES:
                return self._montant_invalide(sess)
            self._ok(sess)
            sess.montant += t
            return self._tour(
                sess,
                "OFFRE_MONTANT",
                [],
                attente="montant",
                touches=CHIFFRES + ["#"],
                repetition=[self._p("O10")],
            )
        if t == "#":
            valeur = int(sess.montant) if sess.montant else 0
            sess.montant = ""
            if valeur <= 0:
                return self._montant_invalide(sess)
            self._ok(sess)
            return self._juger(sess, valeur)
        return self._erreur(sess)

    def _juger(self, sess, montant_sac):
        """Juge un montant pour 100 kg (touche 2 ou voix)."""
        if self.services.transport_actif and sess.commune is None:
            sess.offre_en_attente = montant_sac
            return self._tour(
                sess,
                "CHOIX_COMMUNE",
                [self._p("C10")],
                touches=list(T.TOUCHE_COMMUNE) + ["0"],
            )
        options = {}
        if sess.marche_offre:
            options["marche"] = sess.marche_offre
        if sess.commune and sess.commune != "autre":
            options["commune"] = sess.commune
        offre = self.services.offre(sess.produit, montant_sac, **options)
        sess.marche_offre = None
        if offre is None:
            phrases = self._avec_av10(sess, [self._p("D01")])
            return self._reponse_courte(
                sess,
                "CHOIX_PRODUIT",
                phrases,
                [self._p("P10")],
                touches=["1", "2", "3", "4", "5", "6", "9"],
            )
        unite = sess.unite_offre or "sac"
        sess.unite_offre = None
        sess.derniere_offre = offre
        sess.unite_derniere_offre = unite
        phrases = self._avec_av10(sess, self._phrases_offre_resume(offre, unite))
        menu = [self._p("R11")]
        return self._reponse_courte(
            sess,
            "APRES_OFFRE",
            phrases,
            menu,
            touches=["1", "2", "3", "4", "9"],
        )

    def _choisir_commune(self, sess, t):
        montant = sess.offre_en_attente
        if montant is None:
            return self._accueil(sess)
        if t in T.TOUCHE_COMMUNE or t == "0":
            self._ok(sess)
            sess.commune = T.TOUCHE_COMMUNE.get(t, "autre")
            sess.offre_en_attente = None
            return self._juger(sess, montant)
        return self._erreur(sess)

    def _montant_invalide(self, sess):
        sess.montant = ""
        sess.nb_erreurs += 1
        if sess.nb_erreurs >= MAX_ERREURS:
            return self._fin(sess, [self._p("O02"), self._p("F01")])
        return self._tour(
            sess,
            "OFFRE_MONTANT",
            [self._p("O02"), self._p("O10")],
            attente="montant",
            touches=CHIFFRES + ["#"],
            repetition=[self._p("O10")],
        )

    # ---------- erreurs, silences, fin ----------
    def _erreur(self, sess):
        sess.nb_erreurs += 1
        if sess.nb_erreurs >= MAX_ERREURS:
            return self._fin(sess, [self._p("E10"), self._p("F01")])
        return self._repeter(sess, [self._p("E10")])

    def _silence(self, sess):
        if sess.etat == "CHOIX_LANGUE":
            # Pas d'erreur : langue par défaut puis accueil parcours court.
            sess.langue = self.langue_defaut
            self._ok(sess)
            return self._accueil(sess)
        sess.nb_silences += 1
        if sess.nb_silences >= 2:
            return self._fin(sess, [self._p("F01")])
        return self._repeter(sess, [self._p("S01")])

    def _repeter(self, sess, prefixe):
        if sess.tour_courant is None:
            return self._fin(sess)
        repetition = sess.repetition or []
        phrases = self._pauses(
            prefixe + repetition,
            debut_menu=len(prefixe) if prefixe and repetition else None,
        )
        tour = sess.tour_courant.model_copy(update={"phrases": phrases})
        sess.tour_courant = tour
        return tour

    def _fin(self, sess, phrases=None):
        sess.etat = "FIN"
        return Tour(
            etat="FIN",
            phrases=self._pauses(phrases or []),
            attente="fin",
            fin=True,
            interruptible=False,
        )

    def _ok(self, sess):
        sess.nb_erreurs = 0
        sess.nb_silences = 0

    # ---------- outils ----------
    def _reponse_courte(self, sess, etat, phrases, menu, touches):
        """Réponse + petit menu (R10 / R10B / R11 / P10)."""
        tour = self._tour(
            sess,
            etat,
            phrases + menu,
            touches=touches,
            repetition=menu,
            debut_menu=len(phrases),
        )
        sess.dernier_tour = tour
        return tour

    def _pauses(self, phrases, debut_menu=None):
        sortie = []
        for i, p in enumerate(phrases):
            if i == len(phrases) - 1:
                pause = 0
            elif debut_menu is not None and i == debut_menu - 1:
                pause = self.pause_menu_ms
            else:
                pause = self.pause_phrases_ms
            sortie.append(p.model_copy(update={"pause_ms": pause}))
        return sortie

    def _tour(
        self,
        sess,
        etat,
        phrases,
        attente="touche",
        touches=None,
        delai=6,
        repetition=None,
        debut_menu=None,
        interruptible=True,
    ):
        sess.etat = etat
        sess.repetition = repetition if repetition is not None else phrases
        tour = Tour(
            etat=etat,
            phrases=self._pauses(phrases, debut_menu),
            attente=attente,
            touches_valides=touches or [],
            delai_s=delai,
            interruptible=interruptible,
        )
        sess.tour_courant = tour
        return tour

    def _p(self, identifiant):
        return Phrase(
            id=identifiant,
            texte=T.TEXTES[identifiant],
            audio=f"/audio/{identifiant}.wav",
        )

    def _d(self, texte):
        return Phrase(id="DYN", texte=texte)

    def _phrase_l10(self) -> Phrase:
        from app.dialogue import textes_fon as TF

        segs = TF.segments_l10(list(self.langues))
        texte = " ".join(s.texte for s in segs)
        return Phrase(id="L10", texte=texte, audio="/audio/L10.wav", segments=segs)

    def _g(self, gabarit: str, **valeurs: Any) -> Phrase:
        """Phrase calculée : texte FR + gabarit/valeurs pour la localisation."""
        texte = self._texte_gabarit_fr(gabarit, valeurs)
        return Phrase(id="DYN", texte=texte, gabarit=gabarit, valeurs=dict(valeurs))

    @staticmethod
    def _texte_gabarit_fr(gabarit: str, v: dict) -> str:
        if gabarit == "prix_resume":
            p = {
                "marche": v["marche"],
                "prix_kg": v["prix_kg"],
                "date_releve": v["date"],
            }
            return T.phrase_prix_resume(
                v["produit"], p, v.get("n_marches", 1), bool(v.get("en_tete"))
            )
        if gabarit == "releve":
            return T.phrase_releve({"date_releve": v["date"]})
        if gabarit == "autre_marche":
            return (
                f"{v['marche']} : {T.en_lettres(v['prix'])} {T.francs(v['prix'])}, "
                f"relevé le {T.date_en_lettres(v['date'])}."
            )
        if gabarit == "sac_100kg":
            return (
                f"Le sac de cent kilos à {v['marche']} : "
                f"{T.en_lettres(v['prix'])} {T.francs(v['prix'])}."
            )
        if gabarit == "offre_j1":
            return T.phrases_offre_resume(
                {
                    "offre_kg": v["_offre_kg"],
                    "marches": v.get("_marches"),
                    "commune": v.get("_commune"),
                    "marche": v.get("_marche_ref"),
                    "reference_kg": v.get("_reference_kg"),
                    "date_releve": v.get("_date"),
                    "verdict": v.get("verdict"),
                },
                unite=v.get("_unite", "sac"),
            )[0]
        if gabarit == "offre_j2":
            return T.phrases_offre_resume(
                {
                    "offre_kg": v["_offre_kg"],
                    "marches": v.get("_marches"),
                    "commune": v.get("_commune"),
                    "marche": v.get("_marche_ref"),
                    "reference_kg": v.get("_reference_kg"),
                    "date_releve": v.get("_date"),
                    "verdict": v.get("verdict"),
                },
                unite=v.get("_unite", "sac"),
            )[1]
        if gabarit == "offre_detail":
            return (
                f"{v['marche']} : {T.en_lettres(v['ref'])} {T.francs(v['ref'])} "
                f"{v['unite_court']}, relevé le {T.date_en_lettres(v['date'])}."
            )
        return ""

    def _phrases_autres_marches(self, liste: list[dict], tete: dict) -> list[Phrase]:
        phrases: list[Phrase] = []
        for p in liste:
            if p["marche"] == tete["marche"]:
                continue
            prix = arrondir_au_franc(p.get("prix_kg", p["prix_fcfa"]))
            phrases.append(
                self._g(
                    "autre_marche",
                    marche=p["marche"],
                    prix=prix,
                    date=p["date_releve"],
                )
            )
        if tete.get("prix_100kg") is not None:
            total = int(tete["prix_100kg"])
        else:
            total = vers_100kg(float(tete.get("prix_kg", tete["prix_fcfa"])))
        phrases.append(self._g("sac_100kg", marche=tete["marche"], prix=total))
        return phrases

    def _phrases_offre_resume(self, offre: dict, unite: str) -> list[Phrase]:
        fr = T.phrases_offre_resume(offre, unite=unite)
        marches = offre.get("marches") or []
        commune = offre.get("commune")
        avec_net = bool(commune) and any(c.get("net_kg") is not None for c in marches)
        from app.dialogue.textes_fr import (
            _UNITES,
            _en_unite,
            _marche_retenu_net,
            _marche_retenu_prix,
        )

        if avec_net:
            retenu = _marche_retenu_net(marches)
        else:
            retenu = _marche_retenu_prix(marches)
        if retenu is None:
            return [self._d(x) for x in fr]
        montant_j1 = _en_unite(offre["offre_kg"], unite)
        if avec_net:
            montant_j2 = _en_unite(retenu["net_kg"], unite)
            transport_estime = retenu.get("statut_transport") != "verifie"
        else:
            montant_j2 = _en_unite(retenu["reference_kg"], unite)
            transport_estime = False
        base = {
            "_offre_kg": offre["offre_kg"],
            "_marches": marches,
            "_commune": commune,
            "_marche_ref": retenu.get("marche") or offre.get("marche"),
            "_reference_kg": retenu.get("reference_kg") or offre.get("reference_kg"),
            "_date": retenu.get("date_releve") or offre.get("date_releve"),
            "_unite": unite,
            "verdict": retenu.get("verdict") or offre.get("verdict"),
        }
        j1 = self._g(
            "offre_j1",
            montant=montant_j1,
            unite_court=_UNITES[unite][1],
            avec_net=avec_net,
            **base,
        )
        j2 = self._g(
            "offre_j2",
            marche=retenu["marche"],
            montant=montant_j2,
            date=retenu["date_releve"],
            avec_net=avec_net,
            transport_estime=transport_estime,
            **base,
        )
        # texte FR exact des helpers existants
        j1 = j1.model_copy(update={"texte": fr[0]})
        j2 = j2.model_copy(update={"texte": fr[1]})
        return [j1, j2]

    def _phrases_offre_detail(self, offre: dict, unite: str) -> list[Phrase]:
        from app.dialogue.textes_fr import _UNITES, _en_unite

        phrases: list[Phrase] = []
        for c in offre.get("marches") or []:
            texte = T.phrase_offre_marche(c, offre.get("commune"), unite)
            if c.get("reference_kg") is None:
                phrases.append(self._d(texte))
                continue
            phrases.append(
                self._g(
                    "offre_detail",
                    marche=c["marche"],
                    ref=_en_unite(c["reference_kg"], unite),
                    date=c["date_releve"],
                    unite_court=_UNITES[unite][1],
                ).model_copy(update={"texte": texte})
            )
        return phrases
