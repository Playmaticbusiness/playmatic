#!/usr/bin/env bash
# ==============================================================================
# Playmatic (playmatic.es) — Hetzner VPS Provisioning & Hardening Script
# Target OS: Ubuntu 24.04 LTS (Noble Numbat)
# Usage: sudo bash deploy/setup_vps.sh
# ==============================================================================

set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "[ERROR] Este script debe ejecutarse como root (sudo bash deploy/setup_vps.sh)." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive

echo "======================================================================"
echo " [1/6] Actualizando paquetes del sistema e instalando utilidades base"
echo "======================================================================"
apt-get update -y
apt-get upgrade -y
apt-get install -y --no-install-recommends \
  ca-certificates \
  curl \
  gnupg \
  lsb-release \
  ufw \
  fail2ban \
  git \
  htop \
  jq \
  unattended-upgrades

echo "======================================================================"
echo " [2/6] Configurando Swapfile de 2 GB y parámetros de Kernel (sysctl)"
echo "======================================================================"
if ! swapon --show | grep -q "/swapfile"; then
  if [[ ! -f /swapfile ]]; then
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
  fi
  swapon /swapfile
  if ! grep -q "/swapfile" /etc/fstab; then
    echo "/swapfile none swap sw 0 0" >> /etc/fstab
  fi
  echo "[OK] Swapfile de 2 GB activado."
else
  echo "[OK] Swapfile ya se encuentra activo."
fi

cat >/etc/sysctl.d/99-playmatic-prod.conf <<'EOF'
# Estabilidad de memoria para Redis (bgsave / AOF rewrite) y PostgreSQL
vm.swappiness = 10
vm.overcommit_memory = 1

# Optimización de red para conexiones concurrentes SSE/WebSockets y HTTP/3
net.core.somaxconn = 4096
net.ipv4.tcp_max_syn_backlog = 4096
net.ipv4.ip_local_port_range = 10240 65535
net.ipv4.tcp_tw_reuse = 1
net.core.default_qdisc = fq
net.ipv4.tcp_congestion_control = bbr
EOF
sysctl --system >/dev/null

echo "======================================================================"
echo " [3/6] Instalando Docker Engine oficial y Docker Compose v2 Plugin"
echo "======================================================================"
if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc

  echo \
    "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu \
    $(. /etc/os-release && echo "${VERSION_CODENAME}") stable" \
    >/etc/apt/sources.list.d/docker.list

  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
  echo "[OK] Docker y Docker Compose instalados correctamente."
else
  echo "[OK] Docker ya está instalado: $(docker --version)"
fi

# Configurar rotación de logs de contenedores Docker para evitar llenado de disco
mkdir -p /etc/docker
cat >/etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "25m",
    "max-file": "5"
  },
  "live-restore": true
}
EOF
systemctl reload docker || systemctl restart docker

echo "======================================================================"
echo " [4/6] Configurando Firewall UFW (SSH 22, HTTP 80, HTTPS/QUIC 443)"
echo "======================================================================"
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp comment 'SSH Admin Access'
ufw allow 80/tcp comment 'Caddy HTTP & ACME Challenge'
ufw allow 443/tcp comment 'Caddy HTTPS TLS'
ufw allow 443/udp comment 'Caddy HTTP/3 QUIC'
ufw --force enable
ufw status verbose

echo "======================================================================"
echo " [5/6] Configurando Fail2ban para protección contra fuerza bruta SSH"
echo "======================================================================"
cat >/etc/fail2ban/jail.d/playmatic-sshd.local <<'EOF'
[DEFAULT]
bantime = 1h
findtime = 10m
maxretry = 5
banaction = ufw

[sshd]
enabled = true
port = ssh
logpath = %(sshd_log)s
backend = systemd
EOF

systemctl enable --now fail2ban
systemctl restart fail2ban

echo "======================================================================"
echo " [6/6] Preparando directorio de despliegue (/opt/playmatic)"
echo "======================================================================"
mkdir -p /opt/playmatic/backups
chmod 750 /opt/playmatic

echo ""
echo "✅ Servidor Hetzner Ubuntu 24.04 aprovisionado y endurecido con éxito."
echo "Próximos pasos:"
echo "  1. Clona el repositorio en /opt/playmatic"
echo "  2. Copia .env.prod.example a .env.prod y configura las claves reales (chmod 600 .env.prod)"
echo "  3. Ejecuta: bash deploy/deploy.sh"
