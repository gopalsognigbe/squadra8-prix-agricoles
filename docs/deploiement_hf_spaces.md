# Déploiement démo — Hugging Face Spaces

Démo **temporaire** (Docker Space, CPU basic gratuit). Pas un hébergement de production.

## 1. Créer le Space

1. https://huggingface.co/new-space  
2. SDK : **Docker**, template Blank, hardware **CPU basic**.  
3. Visibilité : **Public** (Twilio ne peut pas s’authentifier sur un Space privé).

## 2. Secrets et variables

**Secrets** (Settings → Variables and secrets → New secret) :

- `GROQ_API_KEY`, `GEMINI_API_KEY` (si utilisé)
- `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`
- `FERNET_KEY`, `HASH_PEPPER`
- `ADMIN_*` / `DATABASE_URL` seulement si une base Postgres externe est utilisée (optionnel)

**Variables** (non secrètes) :

- `SOURCE_PRIX=fao`
- `MAJ_FAO_AU_DEMARRAGE=true`
- `MAJ_FAO_INTERVALLE_H=24` (ou `0` = seulement au démarrage)
- `PUBLIC_BASE_URL=https://<compte>-<space>.hf.space`
- `QUESTION_VOIX_ACTIVE=false` hors démo vocale
- `LANGUES_ACTIVES=fr` (ou `fr,fon,yo` si l’image a été construite avec `--avec-langues`)

## 3. Préparer et envoyer le dossier

```bash
cd 01-agriculture
python scripts/preparer_space_hf.py
# option : --avec-langues  (image plus lourde : mms-tts fon/yoruba)
```

Le script crée `~/Desktop/space_hf_a_envoyer` (hors dépôt) et affiche les commandes `git push` vers le Space — **à lancer toi-même**.

Twilio (Voice / Messaging) :

- `https://<compte>-<space>.hf.space/twilio/voice`
- `https://<compte>-<space>.hf.space/twilio/gather`

## 4. Limites

- **Disque effacé** à chaque redémarrage : le CSV FAO est re-téléchargé au démarrage ; les clips dynamiques sont recréés.
- Le Space gratuit se **met en veille** après une période sans visite (~48 h). Le réveil peut dépasser **15 s** : Twilio abandonne alors le webhook. **Ouvrir l’URL du Space avant chaque démo.**
- L’URL est **publique** : n’importe qui peut utiliser le simulateur et consommer la clé Groq. Garder `QUESTION_VOIX_ACTIVE=false` hors démo, plafonner la clé côté Groq, **mettre le Space en pause** après la démo.
- Voix fon / yoruba (`mms-tts-*`) : licence **CC-BY-NC-4.0** (non commercial).
- Prix annoncés avec « relevé le &lt;date&gt; », jamais « prix du jour ».
