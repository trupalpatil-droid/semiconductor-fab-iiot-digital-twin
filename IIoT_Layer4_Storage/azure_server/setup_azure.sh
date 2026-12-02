#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ $EUID != 0 ]]; then echo 'Run sudo bash setup_azure.sh YOUR_AZURE_FQDN'; exit 1; fi
HOST=${1:-}
if [[ ! $HOST =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$ ]]; then echo 'Supply the actual Azure public DNS hostname (not https:// or an IP).'; exit 1; fi
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y postgresql python3-venv caddy curl openssl
systemctl enable --now postgresql
id iiot-history >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin iiot-history
# Peer auth: PostgreSQL role and system user have same name. No DB password or external listener needed.
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='iiot-history'" | grep -q 1; then runuser -u postgres -- createuser --no-superuser --no-createdb --no-createrole iiot-history; fi
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='iiot_history'" | grep -q 1; then runuser -u postgres -- createdb -O iiot-history iiot_history; fi
install -d -m 0755 /opt/iiot-history
install -m 0644 server.py schema.sql requirements.txt /opt/iiot-history/
python3 -m venv /opt/iiot-history/.venv
/opt/iiot-history/.venv/bin/pip install -r /opt/iiot-history/requirements.txt
runuser -u iiot-history -- psql -v ON_ERROR_STOP=1 -d iiot_history -f /opt/iiot-history/schema.sql
install -d -m 0700 /etc/iiot-history
if [[ ! -f /etc/iiot-history/env ]]; then
  umask 077
  printf 'IIOT_DB_DSN="dbname=iiot_history user=iiot-history"\nIIOT_HISTORY_TOKEN=%s\nIIOT_INGEST_TOKEN=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > /etc/iiot-history/env
fi
chmod 600 /etc/iiot-history/env
cat >/etc/systemd/system/iiot-history.service <<'EOF'
[Unit]
Description=IIoT historical storage API
After=network.target postgresql.service
Requires=postgresql.service
[Service]
User=iiot-history
Group=iiot-history
EnvironmentFile=/etc/iiot-history/env
WorkingDirectory=/opt/iiot-history
ExecStart=/opt/iiot-history/.venv/bin/python /opt/iiot-history/server.py
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now iiot-history
systemctl restart iiot-history
# Dedicated fresh VM only; preserve previous Caddyfile.
[[ -f /etc/caddy/Caddyfile.before-iiot ]] || cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-iiot
cat >/etc/caddy/Caddyfile <<EOF
$HOST {
    reverse_proxy 127.0.0.1:8090
}
EOF
caddy validate --config /etc/caddy/Caddyfile
systemctl enable --now caddy
systemctl reload caddy
printf '\nLocal API health:\n'
curl --fail --retry 8 --retry-connrefused --retry-delay 2 http://127.0.0.1:8090/healthz
printf '\nSetup complete. Verify HTTPS from your Mac before starting collector.\nRetrieve tokens privately with sudo cat /etc/iiot-history/env\n'
