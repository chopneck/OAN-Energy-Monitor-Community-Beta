#!/usr/bin/env bash
set -Eeuo pipefail
if [[ "$(id -u)" == 0 ]]; then
  echo "Ejecute como usuario normal."
  exit 1
fi
read -r -p "¿Detener y retirar únicamente los servicios OAN? Los datos y credenciales se conservan. [s/N] " response
[[ "$response" =~ ^([sS]|[yY])$ ]] || exit 0
for name in oan-monitor.service oan-web.service; do
  if [[ -e "/etc/systemd/system/$name" ]]; then
    sudo systemctl disable --now "$name"
    sudo rm -- "/etc/systemd/system/$name"
  fi
done
sudo systemctl daemon-reload
echo "Servicios retirados. El contenido local no se ha borrado."
