#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
root="$(pwd -P)"
user="$(id -un)"
if [[ "$(id -u)" == 0 ]]; then
  echo "Ejecute como usuario normal. El script usará sudo solo para instalar las unidades."
  exit 1
fi
if [[ ! "$root" =~ ^/[a-zA-Z0-9_./-]+$ || ! "$user" =~ ^[a-zA-Z0-9_-]+$ ]]; then
  echo "Use una carpeta sin espacios ni caracteres especiales, p. ej. ~/oan-monitor."
  exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
  echo "Ejecute primero: bash instalar_pi.sh"
  exit 1
fi
if [[ -e /etc/systemd/system/oan-monitor.service || -e /etc/systemd/system/oan-web.service ]]; then
  echo "Ya existen unidades OAN. Revise con systemctl cat oan-monitor oan-web."
  echo "Para sustituirlas, detenga y desinstale las existentes primero."
  exit 1
fi
./oan.sh check
echo "Se instalarán dos servicios systemd ejecutados como $user, no como root."
read -r -p "¿Continuar y habilitar al inicio? [s/N] " response
[[ "$response" =~ ^([sS]|[yY])$ ]] || exit 0
sudo -v
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
cat > "$temp/oan-monitor.service" <<UNIT
[Unit]
Description=OAN Energy Monitor - MeshCore collector
After=network.target bluetooth.service
StartLimitIntervalSec=0

[Service]
Type=simple
User=$user
WorkingDirectory=$root
ExecStart=$root/.venv/bin/python $root/oan_pi.py run
Environment=PYTHONUNBUFFERED=1
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
Restart=on-failure
RestartPreventExitStatus=2
RestartSec=30s
TimeoutStopSec=480s

[Install]
WantedBy=multi-user.target
UNIT
cat > "$temp/oan-web.service" <<UNIT
[Unit]
Description=OAN Energy Monitor - private read-only web viewer
After=network.target
StartLimitIntervalSec=0

[Service]
Type=simple
User=$user
WorkingDirectory=$root
ExecStart=$root/.venv/bin/python $root/visor_web.py
Environment=PYTHONUNBUFFERED=1
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
Restart=on-failure
RestartSec=30s
TimeoutStopSec=10s

[Install]
WantedBy=multi-user.target
UNIT
sudo install -m 0644 "$temp/oan-monitor.service" /etc/systemd/system/oan-monitor.service
sudo install -m 0644 "$temp/oan-web.service" /etc/systemd/system/oan-web.service
sudo systemctl daemon-reload
sudo systemctl enable --now oan-monitor.service oan-web.service
systemctl --no-pager --full status oan-monitor.service oan-web.service || true
echo "Compruebe el registro: journalctl -u oan-monitor -f"
