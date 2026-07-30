# RMS Ubuntu VPS Production Deployment

This folder contains production-ready deployment templates for running RMS on an Ubuntu VPS with:

- Nginx as the public web server
- Daphne as the Django ASGI server for HTTP and WebSocket traffic
- Redis for Django Channels realtime fan-out
- Mosquitto for relay/gateway MQTT messages
- PostgreSQL for production data storage
- A separate systemd service for the RMS MQTT ingestion bridge

## 1. Server packages

On a fresh Ubuntu VPS:

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip python3-dev build-essential nginx redis-server postgresql postgresql-contrib libpq-dev mosquitto mosquitto-clients certbot python3-certbot-nginx
```

## 2. Project location

Recommended layout:

```bash
sudo useradd --system --create-home --shell /bin/bash rms || true
sudo mkdir -p /opt/rms /etc/rms /var/www/rms/staticfiles /var/www/rms/media
sudo chown -R rms:rms /opt/rms
sudo chown -R rms:www-data /var/www/rms
sudo chmod -R 775 /var/www/rms
sudo git clone <your-repo-url> /opt/rms/current
```

If you upload the project manually, place it at `/opt/rms/current`.

## 3. Python environment

```bash
sudo python3 -m venv /opt/rms/venv
sudo /opt/rms/venv/bin/pip install --upgrade pip wheel setuptools
sudo /opt/rms/venv/bin/pip install -r /opt/rms/current/requirements.txt
```

## 4. PostgreSQL database

```bash
sudo -u postgres psql
```

Inside PostgreSQL:

```sql
CREATE DATABASE rms;
CREATE USER rms WITH PASSWORD 'CHANGE_ME_strong_database_password';
ALTER ROLE rms SET client_encoding TO 'utf8';
ALTER ROLE rms SET default_transaction_isolation TO 'read committed';
ALTER ROLE rms SET timezone TO 'UTC';
GRANT ALL PRIVILEGES ON DATABASE rms TO rms;
\q
```

## 5. Environment file

```bash
sudo cp /opt/rms/current/deploy/.env.production.example /etc/rms/rms.env
sudo nano /etc/rms/rms.env
sudo chmod 640 /etc/rms/rms.env
sudo chown root:rms /etc/rms/rms.env
```

Change at least:

- `DJANGO_SECRET_KEY`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`
- `POSTGRES_PASSWORD`
- `MQTT_INGEST_TOKEN`
- `MQTT_BROKER_USERNAME` and `MQTT_BROKER_PASSWORD` if Mosquitto authentication is enabled

Generate a strong Django key with:

```bash
python3 - <<'PY'
import secrets
print(secrets.token_urlsafe(64))
PY
```

## 6. Django setup

```bash
cd /opt/rms/current
sudo -u rms /opt/rms/venv/bin/python manage.py migrate
sudo -u rms /opt/rms/venv/bin/python manage.py collectstatic --noinput
sudo -u rms /opt/rms/venv/bin/python manage.py createsuperuser
sudo -u rms /opt/rms/venv/bin/python manage.py check --deploy
```

## 7. systemd services

```bash
sudo cp /opt/rms/current/deploy/rms.service /etc/systemd/system/rms.service
sudo cp /opt/rms/current/deploy/rms-mqtt.service /etc/systemd/system/rms-mqtt.service
sudo systemctl daemon-reload
sudo systemctl enable --now rms rms-mqtt
```

Check logs:

```bash
sudo journalctl -u rms -f
sudo journalctl -u rms-mqtt -f
```

## 8. Nginx

```bash
sudo cp /opt/rms/current/deploy/nginx-rms.conf /etc/nginx/sites-available/rms.conf
sudo ln -sf /etc/nginx/sites-available/rms.conf /etc/nginx/sites-enabled/rms.conf
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
```

## 9. HTTPS certificate

Point your DNS A record to the VPS IP address first, then run:

```bash
sudo certbot --nginx -d rms.fiiniix.com
```

After HTTPS is working, keep these values enabled in `/etc/rms/rms.env`:

```env
DJANGO_DEBUG=False
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_SESSION_COOKIE_SECURE=True
DJANGO_CSRF_COOKIE_SECURE=True
```

## 10. MQTT firewall notes

For production, expose only what is needed:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

If field gateways connect directly to Mosquitto on the VPS, also open MQTT deliberately:

```bash
sudo ufw allow 1883/tcp
```

For real substations, prefer MQTT over TLS on port `8883` with username/password or certificates.

## 11. Updating production

```bash
cd /opt/rms/current
sudo -u rms git pull
sudo /opt/rms/venv/bin/pip install -r requirements.txt
sudo -u rms /opt/rms/venv/bin/python manage.py migrate
sudo -u rms /opt/rms/venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart rms rms-mqtt
```

## 12. Health checks

- Web app: `https://rms.fiiniix.com/`
- API health: `https://rms.fiiniix.com/api/v1/health/`
- Service status: `sudo systemctl status rms rms-mqtt redis-server mosquitto postgresql nginx`
- Realtime logs: `sudo journalctl -u rms -u rms-mqtt -f`
