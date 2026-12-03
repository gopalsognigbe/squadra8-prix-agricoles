#!/usr/bin/env bash
# Lance la démo téléphone iPhone : uvicorn + tunnel HTTPS (cloudflared ou ngrok).
# Aucun secret n'est affiché. Ctrl-C arrête tout.
# L'adresse du quick tunnel change à chaque lancement : laisser PUBLIC_BASE_URL vide.

set -euo pipefail

RACINE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RACINE"

UVICORN_LOG="${UVICORN_LOG:-/tmp/demo_uvicorn.log}"
TUNNEL_LOG="${TUNNEL_LOG:-/tmp/demo_tunnel.log}"
PID_UVICORN=""
PID_TUNNEL=""
PID_CAFFEINE=""
MODE_NGROK=0

for arg in "$@"; do
  case "$arg" in
    --ngrok) MODE_NGROK=1 ;;
    -h|--help)
      echo "Usage: ./scripts/demo_mac.sh [--ngrok]"
      echo "  cloudflared quick tunnel par défaut ; --ngrok pour ngrok http 8000"
      exit 0
      ;;
  esac
done

nettoyer() {
  echo ""
  echo "Arrêt de la démo…"
  [[ -n "$PID_UVICORN" ]] && kill "$PID_UVICORN" 2>/dev/null || true
  [[ -n "$PID_TUNNEL" ]] && kill "$PID_TUNNEL" 2>/dev/null || true
  [[ -n "$PID_CAFFEINE" ]] && kill "$PID_CAFFEINE" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap nettoyer EXIT INT TERM

if [[ ! -f .env ]]; then
  echo "Fichier .env manquant. Copie .env.example puis remplis les valeurs."
  echo "  cp .env.example .env"
  exit 1
fi

if ! grep -qE '^TWILIO_AUTH_TOKEN=.+' .env ; then
  echo "TWILIO_AUTH_TOKEN est vide dans .env."
  echo "Génère un jeton de démo (à coller dans .env, ne pas l'afficher ici) :"
  echo "  python -c \"import secrets;print(secrets.token_hex(16))\""
  exit 1
fi

if [[ ! -f data/raw/prix_fao.csv ]]; then
  echo "Attention : data/raw/prix_fao.csv est absent."
  echo "Lance une mise à jour FAO avant la démo, par exemple :"
  echo "  MAJ_FAO_AU_DEMARRAGE=true uvicorn …   ou   python data/scripts/maj_fao.py"
  echo "On continue quand même (les prix pourront manquer)."
fi

# Important : PUBLIC_BASE_URL vide → l'origine du tunnel est prise automatiquement.
export DEMO_TELEPHONE=1
export LANGUES_ACTIVES=fr,fon,yo
export PUBLIC_BASE_URL=
export MAJ_FAO_AU_DEMARRAGE=false
export TWILIO_VERIFIER_SIGNATURE=true

if [[ -d .venv ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

if command -v caffeinate >/dev/null 2>&1; then
  caffeinate -dimsu &
  PID_CAFFEINE=$!
fi

echo "Démarrage uvicorn sur 127.0.0.1:8000…"
: >"$UVICORN_LOG"
uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips='*' \
  >"$UVICORN_LOG" 2>&1 &
PID_UVICORN=$!

echo -n "Attente /sante"
ok=0
for _ in $(seq 1 90); do
  if curl -sf http://127.0.0.1:8000/sante >/dev/null 2>&1; then
    ok=1
    break
  fi
  echo -n "."
  sleep 1
done
echo ""
if [[ "$ok" != 1 ]]; then
  echo "Échec : /sante n'a pas répondu. Voir $UVICORN_LOG"
  exit 1
fi
echo "Serveur prêt."

URL_PUBLIQUE=""
if [[ "$MODE_NGROK" == 1 ]]; then
  if ! command -v ngrok >/dev/null 2>&1; then
    echo "ngrok introuvable. Installe-le ou relance sans --ngrok."
    exit 1
  fi
  echo "Tunnel ngrok…"
  : >"$TUNNEL_LOG"
  ngrok http 8000 >"$TUNNEL_LOG" 2>&1 &
  PID_TUNNEL=$!
  for _ in $(seq 1 30); do
    URL_PUBLIQUE=$(curl -sf http://127.0.0.1:4040/api/tunnels 2>/dev/null \
      | python -c "import sys,json; d=json.load(sys.stdin); print(next((t['public_url'] for t in d.get('tunnels',[]) if t.get('public_url','').startswith('https')),''))" \
      2>/dev/null || true)
    [[ -n "$URL_PUBLIQUE" ]] && break
    sleep 1
  done
else
  if ! command -v cloudflared >/dev/null 2>&1; then
    echo "cloudflared introuvable."
    echo "Installe-le (brew install cloudflare/cloudflare/cloudflared) ou utilise --ngrok."
    echo "Le serveur local tourne déjà : http://127.0.0.1:8000/telephone/"
    echo "Secours terminal : python scripts/appel_simule.py --base-url http://127.0.0.1:8000"
    echo "Ctrl-C pour arrêter."
    wait "$PID_UVICORN"
    exit 0
  fi
  echo "Tunnel cloudflared (l'adresse change à chaque lancement)…"
  : >"$TUNNEL_LOG"
  cloudflared tunnel --url http://localhost:8000 >"$TUNNEL_LOG" 2>&1 &
  PID_TUNNEL=$!
  for _ in $(seq 1 45); do
    URL_PUBLIQUE=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$TUNNEL_LOG" 2>/dev/null | head -1 || true)
    [[ -n "$URL_PUBLIQUE" ]] && break
    sleep 1
  done
fi

if [[ -z "$URL_PUBLIQUE" ]]; then
  echo "Impossible de lire l'URL du tunnel. Voir $TUNNEL_LOG"
  echo "Local : http://127.0.0.1:8000/telephone/"
else
  # Attendre que le tunnel réponde
  for _ in $(seq 1 30); do
    if curl -sf "$URL_PUBLIQUE/sante" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  echo ""
  echo "=============================================="
  echo "  Tunnel : $URL_PUBLIQUE"
  echo "  Page   : $URL_PUBLIQUE/telephone/"
  echo "=============================================="
  echo "Note : l'adresse du quick tunnel change à chaque lancement."
  echo "PUBLIC_BASE_URL est vide → rien à reconfigurer."
  if command -v qrencode >/dev/null 2>&1; then
    echo ""
    qrencode -t ANSIUTF8 "$URL_PUBLIQUE/telephone/"
  else
    echo "(Installe qrencode pour afficher un QR code dans le terminal.)"
  fi
fi

echo ""
echo "Démo active. Ctrl-C pour tout arrêter (désactive l'accès distant)."
wait
