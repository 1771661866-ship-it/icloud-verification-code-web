#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/ubuntu/icloud-mail-web"
SERVICE_NAME="icloud-mail-web"

cd "$APP_DIR"

python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

sudo cp deploy/icloud-mail-web.service "/etc/systemd/system/${SERVICE_NAME}.service"
sudo cp deploy/icloud-mail-cleanup.service "/etc/systemd/system/icloud-mail-cleanup.service"
sudo cp deploy/icloud-mail-cleanup.timer "/etc/systemd/system/icloud-mail-cleanup.timer"
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME"
sudo systemctl enable --now icloud-mail-cleanup.timer
sudo systemctl restart "$SERVICE_NAME"

echo "后端检查：curl http://127.0.0.1:8880/health"
echo "反向代理示例：deploy/nginx.example.conf"
