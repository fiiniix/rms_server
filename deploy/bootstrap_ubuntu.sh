#!/usr/bin/env bash
set -euo pipefail

APP_USER="${APP_USER:-rms}"
APP_ROOT="${APP_ROOT:-/opt/rms}"
APP_CURRENT="${APP_CURRENT:-$APP_ROOT/current}"
VENV_DIR="${VENV_DIR:-$APP_ROOT/venv}"
ENV_DIR="${ENV_DIR:-/etc/rms}"
STATIC_DIR="${STATIC_DIR:-/var/www/rms/staticfiles}"
MEDIA_DIR="${MEDIA_DIR:-/var/www/rms/media}"
DOMAIN="${DOMAIN:-rms.fiiniix.com}"

if [[ $EUID -ne 0 ]]; then
  echo "Run this script with sudo on the Ubuntu VPS."
  exit 1
fi

apt-get update
apt-get install -y python3 python3-venv python3-pip python3-dev build-essential nginx redis-server postgresql postgresql-contrib libpq-dev mosquitto mosquitto-clients certbot python3-certbot-nginx

id -u "$APP_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash "$APP_USER"
mkdir -p "$APP_ROOT" "$ENV_DIR" "$STATIC_DIR" "$MEDIA_DIR"
chown -R "$APP_USER:$APP_USER" "$APP_ROOT"
chown -R "$APP_USER:www-data" /var/www/rms
chmod -R 775 /var/www/rms

if [[ ! -d "$APP_CURRENT" ]]; then
  echo "Place the project at $APP_CURRENT before running migrations."
  echo "Example: sudo git clone <your-repo-url> $APP_CURRENT"
  exit 1
fi

python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip wheel setuptools
"$VENV_DIR/bin/pip" install -r "$APP_CURRENT/requirements.txt"

if [[ ! -f "$ENV_DIR/rms.env" ]]; then
  cp "$APP_CURRENT/deploy/.env.production.example" "$ENV_DIR/rms.env"
  chmod 640 "$ENV_DIR/rms.env"
  chown root:"$APP_USER" "$ENV_DIR/rms.env"
  echo "Created $ENV_DIR/rms.env. Edit it before starting RMS."
fi

cp "$APP_CURRENT/deploy/rms.service" /etc/systemd/system/rms.service
cp "$APP_CURRENT/deploy/rms-mqtt.service" /etc/systemd/system/rms-mqtt.service
cp "$APP_CURRENT/deploy/nginx-rms.conf" /etc/nginx/sites-available/rms.conf
sed -i "s/server_name .*/server_name $DOMAIN;/" /etc/nginx/sites-available/rms.conf
ln -sf /etc/nginx/sites-available/rms.conf /etc/nginx/sites-enabled/rms.conf
rm -f /etc/nginx/sites-enabled/default

systemctl enable redis-server postgresql mosquitto
systemctl daemon-reload
nginx -t

echo "Bootstrap complete. Next: edit /etc/rms/rms.env, create the PostgreSQL database/user, then run:"
echo "  sudo -u $APP_USER $VENV_DIR/bin/python $APP_CURRENT/manage.py migrate"
echo "  sudo -u $APP_USER $VENV_DIR/bin/python $APP_CURRENT/manage.py collectstatic --noinput"
echo "  sudo systemctl restart rms rms-mqtt nginx"
echo "  sudo certbot --nginx -d $DOMAIN"
