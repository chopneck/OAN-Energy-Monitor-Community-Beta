#!/usr/bin/env bash
# Generate a private local .env and bind directories without running Docker or changing the host.
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
if [[ "$(id -u)" == 0 ]]; then
  echo "Ejecute este script con su usuario normal, no sudo." >&2
  exit 1
fi
if [[ -e .env || -L .env ]]; then
  echo "Ya existe .env. Revise/edite sus valores; no se sobrescribió." >&2
  exit 1
fi
if [[ $# != 1 ]]; then
  echo "Uso: bash preparar_docker.sh /dev/ttyACM0  (o /dev/serial/by-id/...)" >&2
  echo "     bash preparar_docker.sh --ble" >&2
  exit 1
fi
umask 077
transport=usb
if [[ "$1" == "--ble" ]]; then
  transport=ble
  if [[ ! -S /run/dbus/system_bus_socket ]]; then
    echo "No se encontró el socket D-Bus del host. Instale/inicie BlueZ y D-Bus primero." >&2
    exit 1
  fi
else
  # Prevent ambiguous .env or Compose syntax; choose a normal Linux device path.
  if [[ ! "$1" =~ ^/dev/[a-zA-Z0-9_./-]+$ || ! -c "$1" ]]; then
    echo "Seleccione una ruta de dispositivo serial válida. Ejecute ls -l /dev/serial/by-id/." >&2
    exit 1
  fi
  serial_gid="$(stat -Lc %g -- "$1")"
fi
for dir in datos secrets; do
  if [[ -L "$dir" || ( -e "$dir" && ! -d "$dir" ) ]]; then
    echo "$dir debe ser una carpeta real del usuario." >&2; exit 1
  fi
  mkdir -p -- "$dir"
  if [[ "$(stat -c %u -- "$dir")" != "$(id -u)" ]]; then
    echo "$dir no pertenece al usuario. Revise permisos antes de continuar." >&2; exit 1
  fi
  chmod 700 -- "$dir"
done
# Atomic exclusive create; .env is local configuration but contains no passwords.
set -o noclobber
{
  echo "COMPOSE_PROJECT_NAME=oan-energy-monitor"
  echo "COMPOSE_FILE=compose.yaml:compose.$transport.yaml"
  echo "OAN_UID=$(id -u)"
  echo "OAN_GID=$(id -g)"
  echo "OAN_WEB_PORT=8765"
  echo "OAN_TZ=UTC"
  if [[ "$transport" == usb ]]; then
    echo "OAN_USB_DEVICE=$1"
    echo "OAN_SERIAL_GID=$serial_gid"
  else
    echo "OAN_DBUS_SOCKET=/run/dbus/system_bus_socket"
  fi
} > .env
chmod 600 .env
echo "Configuración preparada ($transport). Revise .env, luego: docker compose config"
echo "No se ha iniciado Docker ni se ha modificado la radio."
