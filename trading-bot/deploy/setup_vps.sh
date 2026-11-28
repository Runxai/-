#!/usr/bin/env bash
# One-time setup on a fresh Ubuntu 22.04/24.04 VPS (EU/UA region - Binance blocks US servers).
# Usage (as root):  bash setup_vps.sh <git-repo-url> [branch]
# Afterwards: edit /opt/trading-bot/.env (API keys) and config.yaml, then follow docs/START_HERE.md.
set -euo pipefail
REPO="${1:?usage: setup_vps.sh <git-repo-url> [branch]}"
BRANCH="${2:-claude/binance-crypto-trading-automation-zgog1t}"

apt-get update -y
apt-get install -y git python3 python3-venv python3-pip docker.io docker-compose-v2 chrony
systemctl enable --now docker chrony          # chrony keeps the clock exact (Binance rejects drift)

id -u bot >/dev/null 2>&1 || useradd -m -s /bin/bash bot
rm -rf /opt/src && git clone --branch "$BRANCH" "$REPO" /opt/src
rm -rf /opt/trading-bot && cp -r /opt/src/trading-bot /opt/trading-bot
cd /opt/trading-bot
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
[ -f config.yaml ] || cp config.example.yaml config.yaml
[ -f .env ] || cp .env.example .env
[ -f events.yaml ] || cp events.example.yaml events.yaml
.venv/bin/python main.py events
chmod 600 .env
chown -R bot:bot /opt/trading-bot

echo
echo "Done. Next:"
echo "  1) nano /opt/trading-bot/.env         (API keys, Telegram)"
echo "  2) cd /opt/trading-bot && .venv/bin/python main.py preflight --mode paper"
echo "  3) .venv/bin/python main.py run --mode paper      (Ctrl+C to stop)"
echo "  4) 24/7: docker compose up -d --build   (or deploy/tradingbot.service with systemd)"
