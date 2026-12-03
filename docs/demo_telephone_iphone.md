# Démo téléphone iPhone (sans Twilio payant)

## Schéma

```
iPhone Safari (/telephone/)  →  tunnel HTTPS (cloudflared)  →  Mac (uvicorn :8000)
        │                              │                            │
   rôle « opérateur »            adresse publique            prix + voix (Piper / MMS)
   compose, appuie Appeler       change à chaque lancement    CSV FAO local
```

## Ce que fait un opérateur / Twilio

1. Un appel arrive → le serveur reçoit `POST /twilio/voice` (CallSid, From, To…).
2. Le serveur répond en **TwiML** : lire des sons (`<Play>`), attendre une touche (`<Gather>`).
3. L’appelant tape → `POST /twilio/gather` avec `Digits`.
4. Et ainsi de suite jusqu’à `<Hangup>`.

Ici, **l’iPhone joue le rôle de l’opérateur** : la page web appelle un **relais** (`/telephone/api/…`) qui signe lui-même (`X-Twilio-Signature`) avec le jeton du `.env`. Le navigateur **ne voit jamais** le jeton.

## Lancer la démo

```bash
cd .
# TWILIO_AUTH_TOKEN doit être renseigné dans .env (jeton inventé, pas un compte Twilio)
./scripts/demo_mac.sh
```

Le script active `DEMO_TELEPHONE=1`, laisse `PUBLIC_BASE_URL` **vide** (l’URL du tunnel est prise automatiquement), démarre uvicorn et un tunnel cloudflared (ou `./scripts/demo_mac.sh --ngrok`).

Sur l’iPhone : ouvrir `https://….trycloudflare.com/telephone/`, éventuellement **Partager → Sur l’écran d’accueil**.

**Important :** l’adresse du quick tunnel change à chaque lancement. Grâce à `PUBLIC_BASE_URL` vide et au relais qui signe avec l’origine visible, **rien à reconfigurer**. Si un jour tu définis `PUBLIC_BASE_URL`, il doit être égal à l’URL du tunnel, **sans** `/` final.

Arrêter le script (Ctrl-C) désactive la page (`DEMO_TELEPHONE` n’est plus exporté au prochain lancement manuel) et coupe le tunnel.

## Texte d’une minute (à dire)

« Sur mon téléphone, j’ouvre une page qui ressemble à un téléphone. Quand j’appelle, mon Mac reçoit l’appel comme le ferait Twilio : il renvoie des instructions TwiML — lire ce son, attendre une touche. Mes touches repartent en Digits. Le serveur lit les prix agricoles du Zou, en français, en fongbé ou en yoruba. Ce n’est pas une vraie ligne téléphonique : c’est le même moteur, exposé en HTTPS pour la démo. »

## Limites (phrase honnête)

- Pas de vraie ligne téléphonique ni de compte Twilio.
- La touche voix (enregistrement) n’est pas simulée sur l’iPhone.
- Si un clip audio manque, la secours `<Say>` utilise la **voix de l’iPhone**, pas celle du service.

## Plan B (sans iPhone)

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers
python scripts/appel_simule.py --base-url http://127.0.0.1:8000 --auto 1,1
```

## Sécurité

- `DEMO_TELEPHONE=1` **uniquement** pendant la démo.
- Jeton et clés uniquement dans `.env` (ignoré par Git).
- Option `DEMO_TELEPHONE_CODE` : code à quatre chiffres demandé par la page.
