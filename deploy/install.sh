#!/usr/bin/env bash
# Instalace na server (Debian/Ubuntu se systemd). Spusť z adresáře projektu:
#   bash deploy/install.sh
#   PORT=5050 bash deploy/install.sh   # jiný lokální port (výchozí 5000)
# Opakované spuštění je bezpečné (např. po nahrání nové verze kódu).
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="$(id -un)"
PORT="${PORT:-5000}"
# jako root sudo nepotřebujeme (a na minimálních serverech ani není nainstalované)
if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
cd "$DIR"

echo "==> Projekt: $DIR, uživatel: $USER_NAME, port: $PORT"

if command -v ss >/dev/null && ss -ltnH "sport = :$PORT" | grep -q . \
        && ! systemctl is-active --quiet jobhunter-web.service; then
    echo "Port $PORT už používá jiná aplikace:" >&2
    ss -ltnp "sport = :$PORT" >&2
    echo "Spusť s jiným portem, např.: PORT=5050 bash deploy/install.sh" >&2
    exit 1
fi

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "Je potřeba Python 3.10+ (máš $(python3 --version))." >&2
    exit 1
fi
if ! python3 -m venv --help >/dev/null 2>&1 || ! python3 -c 'import ensurepip' 2>/dev/null; then
    echo "==> Instaluji python3-venv"
    $SUDO apt-get update -q && $SUDO apt-get install -y -q python3-venv
fi

echo "==> venv + závislosti"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
mkdir -p data
[ -f profile.md ] || cp profile.example.md profile.md
if [ ! -f .env ]; then
    echo "!! Chybí .env – AI hodnocení bude vypnuté. Vytvoř ho: cp .env.example .env a doplň OPENAI_API_KEY"
fi

echo "==> systemd služby"
for unit in jobhunter-web.service jobhunter-scrape.service jobhunter-scrape.timer; do
    sed -e "s|__DIR__|$DIR|g" -e "s|__USER__|$USER_NAME|g" -e "s|__PORT__|$PORT|g" "deploy/$unit" \
        | $SUDO tee "/etc/systemd/system/$unit" >/dev/null
done
$SUDO systemctl daemon-reload
$SUDO systemctl enable --now jobhunter-web.service jobhunter-scrape.timer
$SUDO systemctl restart jobhunter-web.service

echo "==> Tailscale"
if ! command -v tailscale >/dev/null; then
    curl -fsSL https://tailscale.com/install.sh | sh
fi
if ! tailscale status >/dev/null 2>&1; then
    echo "Přihlas server do Tailscale (otevři odkaz, který se vypíše):"
    $SUDO tailscale up
fi
# HTTPS proxy na localhost:$PORT, dostupné jen v tvém tailnetu.
# Když už tailscale serve používá jiná aplikace (a ne my), nepřepisujeme ji a jdeme na :8443.
SERVE_STATUS="$($SUDO tailscale serve status 2>&1 || true)"
if echo "$SERVE_STATUS" | grep -qi "no serve config" || echo "$SERVE_STATUS" | grep -q "127.0.0.1:$PORT"; then
    $SUDO tailscale serve --bg "$PORT"
else
    echo "tailscale serve už má jinou konfiguraci – job hunter pouštím na HTTPS portu 8443"
    $SUDO tailscale serve --bg --https=8443 "$PORT"
fi

echo
echo "Hotovo. UI:"
$SUDO tailscale serve status 2>/dev/null | grep -o 'https://[^ ]*' || true
echo "První scraping: $SUDO systemctl start jobhunter-scrape.service  (log: journalctl -u jobhunter-scrape -f)"
