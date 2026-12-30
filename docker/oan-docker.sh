#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
if [[ $# == 0 || "${1:-}" == help ]]; then
  cat <<'EOF'
Uso: bash oan-docker.sh comando [argumentos]
Ejemplos: list, detected, add --key CLAVE, poll "Nombre RPT", pause "Nombre RPT",
resume, remove, alerts, rescan, export /app/datos/registro.csv.
Para setup o credentials: detenga el monitor antes de ejecutar el comando.
Administración local, no por HTTP.
EOF
  exit 0
fi
if [[ ! -f .env ]]; then
  echo "Ejecute preparar_docker.sh antes de utilizar Compose." >&2
  exit 1
fi
# Do not treat an unavailable daemon as a stopped service.
running="$(docker compose ps --status running --services)"
if grep -qx monitor <<< "$running"; then
  case "$1" in
    setup|credentials|run|devices)
      echo "Detenga primero el monitor: docker compose stop monitor" >&2; exit 1;;
  esac
  exec docker compose exec monitor python oan_pi.py "$@"
else
  exec docker compose run --rm --no-deps monitor "$@"
fi
