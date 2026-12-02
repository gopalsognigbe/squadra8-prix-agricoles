# Test manuel Twilio (local)

## Étapes

1. Remplir `.env` : `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`,
   et `PUBLIC_BASE_URL` (URL https du tunnel, sans `/` final).
2. Lancer l’app (`uvicorn app.main:app --reload` ou Docker).
3. Exposer le serveur avec un tunnel Cloudflare (`cloudflared tunnel --url http://localhost:8000`)
   et coller l’URL https dans `PUBLIC_BASE_URL`.
4. Dans la console Twilio, pointer le webhook Voice du numéro vers
   `POST {PUBLIC_BASE_URL}/twilio/voice`.
5. Appeler le numéro : accueil A10+P10, produit 1–6, voix 9, offre via le menu R10.

Ne jamais journaliser le numéro de l’appelant (`From`). Les clés restent dans `.env`.

## Codes d’erreur Twilio utiles

| Code | Signification |
|------|----------------|
| **11200** | Téléchargement impossible (clip ou enregistrement injoignable) |
| **12100** | TwiML illisible (XML mal formé ou balise inattendue) |
| **11205** | Serveur injoignable (tunnel coupé, app arrêtée, timeout) |
