#!/bin/bash
set -euo pipefail
exec > >(tee /var/log/payguard-bootstrap.log | logger -t payguard-bootstrap) 2>&1

echo "[PayGuard] Starting AL2023 bootstrap..."
dnf update -y -q
dnf install -y -q python3.11 python3.11-pip nginx tar gzip

id -u payguard >/dev/null 2>&1 || useradd --system --home /var/lib/payguard --create-home --shell /sbin/nologin payguard
mkdir -p /opt/payguard /var/lib/payguard /etc/payguard

aws s3 cp s3://__BUCKET__/__KEY__ /tmp/payguard-bundle.tar.gz --region __REGION__
tar -xzf /tmp/payguard-bundle.tar.gz -C /opt/payguard
rm -f /tmp/payguard-bundle.tar.gz

python3.11 -m venv /opt/payguard/.venv
/opt/payguard/.venv/bin/pip install --upgrade pip -q
/opt/payguard/.venv/bin/pip install -q -r /opt/payguard/requirements.txt
/opt/payguard/.venv/bin/pip install -q --no-deps -e /opt/payguard

# Discover public IPv4 via IMDSv2 for strict Host/Origin validation
TOKEN=$(curl -sS -X PUT "http://169.254.169.254/latest/api/token" -H "X-aws-ec2-metadata-token-ttl-seconds: 21600")
PUBLIC_IP=$(curl -sS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4 || echo "")
ALLOWED_HOSTS="127.0.0.1,127.0.0.1:8000,localhost,localhost:8000"
ALLOWED_ORIGINS="http://127.0.0.1,http://localhost"
if [ -n "$PUBLIC_IP" ]; then
  ALLOWED_HOSTS="${ALLOWED_HOSTS},${PUBLIC_IP},${PUBLIC_IP}:80"
  ALLOWED_ORIGINS="http://${PUBLIC_IP}"
fi

cat > /etc/payguard/payguard.env <<EOF
SIGNER_MODE=simulator
PG_HOST=127.0.0.1
PG_PORT=8000
PG_DATA_DIR=/var/lib/payguard
PG_DEMO_MODE=true
PG_ENVIRONMENT=demo
PG_OWNER_ID=owner01
PG_AGENT_ID=agent01
PG_LOCAL_DEMO_BOOTSTRAP=false
PG_WEB_DIST_DIR=/opt/payguard/web/dist
PG_ALLOWED_HOSTS=${ALLOWED_HOSTS}
PG_ALLOWED_ORIGINS=${ALLOWED_ORIGINS}
EOF
chmod 640 /etc/payguard/payguard.env
chown root:payguard /etc/payguard/payguard.env
chown -R payguard:payguard /opt/payguard /var/lib/payguard
command -v setsebool >/dev/null 2>&1 && setsebool -P httpd_can_network_connect 1 || true

# Run preflight check cleanly as service user
sudo -u payguard bash -c 'set -a && source /etc/payguard/payguard.env && set +a && cd /opt/payguard && /opt/payguard/.venv/bin/python -m payguard.preflight || true'

# systemd unit (single worker, private writable data dir)
cat > /etc/systemd/system/payguard.service <<'EOF'
[Unit]
Description=PayGuard Cloud Simulator Demo (Single-Worker FastAPI + SQLite)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=payguard
Group=payguard
WorkingDirectory=/opt/payguard
EnvironmentFile=/etc/payguard/payguard.env
ExecStart=/opt/payguard/.venv/bin/python -m payguard
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/var/lib/payguard

[Install]
WantedBy=multi-user.target
EOF

# Nginx single-origin reverse proxy (HTTP + WebSocket upgrade)
cat > /etc/nginx/conf.d/payguard.conf <<'EOF'
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 80 default_server;
    listen [::]:80 default_server;
    server_name _;
    client_max_body_size 4m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_read_timeout 60s;
    }
}
EOF
rm -f /etc/nginx/conf.d/default.conf || true

systemctl daemon-reload
systemctl enable --now payguard
systemctl enable --now nginx
nginx -t && systemctl reload nginx

echo "[PayGuard] Bootstrap COMPLETE at $(date -u)"
