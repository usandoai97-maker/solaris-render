#!/usr/bin/env bash
# language: Bash, target: Ubuntu 22.04/24.04 (Oracle Cloud Always Free)
# Instala o portal Solaris Coin como servico 24/7.
set -euo pipefail

BASE=/opt/solaris
APP=$BASE/solaris-clientes

# Estrutura esperada:
#   /opt/solaris/solaris-coin
#   /opt/solaris/solaris-clientes
if [ ! -d "$BASE/solaris-coin" ] || [ ! -d "$APP" ]; then
  echo "Coloque as pastas solaris-coin e solaris-clientes em $BASE antes de rodar."
  exit 1
fi

apt-get update
apt-get install -y python3-venv python3-pip nginx ufw

python3 -m venv "$BASE/venv"
"$BASE/venv/bin/pip" install --upgrade pip
"$BASE/venv/bin/pip" install -r "$APP/requirements.txt"

mkdir -p "$APP/data"
if [ ! -f "$APP/data/.env" ]; then
  cp "$APP/deploy/.env.example" "$APP/data/.env"
  echo "ATENCAO: edite $APP/data/.env com o token e os dados do pagador."
fi

cat > /etc/systemd/system/solaris.service <<EOF
[Unit]
Description=Solaris Coin - Portal do Cliente
After=network.target

[Service]
Type=simple
WorkingDirectory=$APP
EnvironmentFile=$APP/data/.env
ExecStart=$BASE/venv/bin/python server.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now solaris

cat > /etc/nginx/sites-available/solaris <<EOF
server {
    listen 80;
    server_name _;
    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    }
}
EOF

ln -sf /etc/nginx/sites-available/solaris /etc/nginx/sites-enabled/solaris
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl restart nginx
ufw allow OpenSSH
ufw allow 80/tcp
ufw --force enable

systemctl status solaris --no-pager
echo "Portal no ar em http://SEU_IP"
echo "Para HTTPS: apt install certbot python3-certbot-nginx && certbot --nginx -d seu-dominio.com"
