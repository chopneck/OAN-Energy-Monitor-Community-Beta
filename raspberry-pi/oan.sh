#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "Ejecute primero: bash instalar_pi.sh"
  exit 1
fi
[[ "${1:-}" == "help" ]] && set -- --help
if [[ "${1:-}" == "web" ]]; then
  shift
  umask 077
  exec .venv/bin/python visor_web.py "$@"
fi
exec .venv/bin/python oan_pi.py "$@"
