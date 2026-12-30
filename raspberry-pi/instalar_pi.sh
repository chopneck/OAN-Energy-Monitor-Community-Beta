#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
if [[ "$(id -u)" == 0 ]]; then
  echo "Ejecute como usuario normal, no con sudo. / Run as a regular user."
  exit 1
fi
umask 077
command -v python3 >/dev/null || { echo "Instale Python 3.10+ y python3-venv."; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv || { echo "Instale python3-venv: sudo apt install python3-venv"; exit 1; }
fi
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -c "import meshcore, serial, bleak, sqlite3; print('Dependencias OK')"
chmod +x oan.sh instalar_servicios.sh desinstalar_servicios.sh
mkdir -p datos
chmod 700 datos
echo "Instalación terminada. ./oan.sh setup para configurar."
