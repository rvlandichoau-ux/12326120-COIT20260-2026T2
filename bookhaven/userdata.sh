#!/bin/bash
# BookHaven EC2 bootstrap script (Amazon Linux 2023).
# Runs once at first boot via the launch template user data.
# Pulls the app from GitHub, installs dependencies, and starts it under
# systemd + gunicorn on port 8080. DB credentials come from SSM at runtime.
set -euxo pipefail

REPO_URL="https://github.com/rvlandichoau-ux/12326120-COIT20260-2026T2.git"
APP_DIR="/opt/bookhaven"
SSM_PREFIX="/bookhaven/db"

dnf update -y
dnf install -y python3.11 python3.11-pip git

id bookhaven &>/dev/null || useradd --system --home "$APP_DIR" --shell /sbin/nologin bookhaven

rm -rf /tmp/repo
git clone --depth 1 "$REPO_URL" /tmp/repo
mkdir -p "$APP_DIR"
cp -r /tmp/repo/bookhaven/. "$APP_DIR"/
chown -R bookhaven:bookhaven "$APP_DIR"

python3.11 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --upgrade pip
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"

cat > /etc/systemd/system/bookhaven.service << UNIT
[Unit]
Description=BookHaven Flask application
After=network-online.target
Wants=network-online.target

[Service]
User=bookhaven
Group=bookhaven
WorkingDirectory=$APP_DIR
Environment=AWS_DEFAULT_REGION=us-east-1
Environment=SSM_PREFIX=$SSM_PREFIX
ExecStart=$APP_DIR/venv/bin/gunicorn --workers 3 --bind 0.0.0.0:8080 --timeout 60 app:app
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now bookhaven

# Simple CPU load helper used only in the demo to trigger scale-out.
dnf install -y stress-ng || true
