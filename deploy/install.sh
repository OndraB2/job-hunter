#!/usr/bin/env bash
# Instalace na server (Debian/Ubuntu se systemd). Spusť z adresáře projektu:
#   bash deploy/install.sh
# Opakované spuštění je bezpečné (např. po nahrání nové verze kódu).
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="$(id -un)"
cd "$DIR"

echo "==> Projekt: $DIR, uživatel: $USER_NAME"

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "Je potřeba Python 3.10+ (máš $(python3 --version))." >&2
    exit 1
fi
if ! python3 -m venv --help >/dev/null 2>&1 || ! python3 -c 'import ensurepip' 2>/dev/null; then
    echo "==> Instaluji python3-venv"
    sudo apt-get update -q && sudo apt-get install -y -q python3-venv
fi

echo "==> venv + závislosti"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
mkdir -p data

echo "==> systemd služby"
for unit in jobhunter-web.service jobhunter-scrape.service jobhunter-scrape.timer; do
    sed -e "s|__DIR__|$DIR|g" -e "s|__USER__|$USER_NAME|g" "deploy/$unit" \
        | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --now jobhunter-web.service jobhunter-scrape.timer
sudo systemctl restart jobhunter-web.service

echo "==> Tailscale"
if ! command -v tailscale >/dev/null; then
    curl -fsSL https://tailscale.com/install.sh | sh
fi
if ! tailscale status >/dev/null 2>&1; then
    echo "Přihlas server do Tailscale (otevři odkaz, který se vypíše):"
    sudo tailscale up
fi
# HTTPS proxy na localhost:5000, dostupné jen v tvém tailnetu
sudo tailscale serve --bg 5000

echo
echo "Hotovo. UI:"
tailscale serve status 2>/dev/null | grep -o 'https://[^ ]*' | head -1 || true
echo "První scraping: sudo systemctl start jobhunter-scrape.service  (log: journalctl -u jobhunter-scrape -f)"
