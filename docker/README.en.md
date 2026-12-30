# OAN Energy Monitor · Docker Compose 1.7.0-docker.1

[Español](README.md) · [Changelog](CHANGELOG.md)

Headless Docker packaging of OAN Energy Monitor Raspberry Pi 1.7. One image runs two services: the MeshCore telemetry collector (`monitor`) and the read-only dashboard (`web`). Designed for native Linux ARM64/AMD64; Docker Desktop, 32-bit and rootless environments have not been validated. No prebuilt image is included: build it locally.

## Requirements

Linux 64-bit, Docker Engine 28+ and current Docker Compose v2 with access to the daemon; Python is installed inside the image. Raspberry Pi OS 64-bit can follow [Docker's Debian install guide](https://docs.docker.com/engine/install/debian/) and [Compose plugin guide](https://docs.docker.com/compose/install/linux/). Internet is required to build the Python 3.12 image with meshcore 2.3.25. The companion must be configured for your authorized MeshCore network.

## USB setup (recommended)

Unzip the release into a new directory and enter it as a non-root user:
```bash
ls -l /dev/serial/by-id/ 2>/dev/null
bash preparar_docker.sh /dev/ttyACM0
docker compose config
docker compose build
docker compose run --rm --no-deps monitor setup
docker compose run --rm --no-deps monitor credentials
docker compose run --rm --no-deps monitor check
docker compose up -d
docker compose ps
```

Replace /dev/ttyACM0 with your actual USB companion, ideally its stable by-id symlink. The helper creates a private .env (UID/GID, device, device group and transport) and directories datos/ and secrets/. It will not overwrite an existing .env. Accept the internal USB path **/dev/oan-radio** in setup. Choose your existing RF settings or strict verification; the optional Chile preset is not universal. The software does not change radio parameters. Default polling interval: 4 hours.

The credentials command asks permission to store the shared repeater password and optional BLE PIN in secrets/credentials.json (mode 0600, **not encrypted**). Only the collector is mounted to that directory. The web service sees telemetry data read-only and does not mount the secrets directory. If credentials are missing or configuration invalid, stop the collector, correct the problem and restart. For nonpersistent passwords, start only web with `docker compose up -d web` and run the collector interactively using `docker compose run --rm --no-deps monitor run --prompt`. Do not connect multiple collectors to the same radio.

## Optional BLE profile (experimental)

Install/start BlueZ on the host and verify its adapter. In a clean directory run `bash preparar_docker.sh --ble`; or stop services and change COMPOSE_FILE in .env to compose.yaml:compose.ble.yaml, then run setup again. The container talks to the host's system D-Bus socket and relies on host BlueZ/D-Bus permissions. Read-only mounting the socket does not restrict D-Bus calls. Pair on the host if required. Use only on a trusted host; do not add privileged mode. Real BLE hardware is not yet verified.

## Operations

```bash
docker compose exec monitor python oan_pi.py detected
docker compose exec monitor python oan_pi.py add --key AUTHORIZED_HEX_PREFIX
docker compose exec monitor python oan_pi.py list
docker compose exec monitor python oan_pi.py poll "Exact repeater name"
```

Use a unique real 12–64 digit public-key prefix, or add by exact name. Only authorized repeaters are monitored. The detected list comes from stored adverts/contacts. The wrapper `bash oan-docker.sh` supports these same CLI commands, plus pause/resume/remove, rescan, alerts, and export /app/datos/registro.csv. A removal keeps historical data; the local command queue is not exposed via HTTP.

Change radio settings or password with the collector stopped. `docker compose stop monitor`, then `docker compose run --rm --no-deps monitor setup` or credentials, then `docker compose up -d monitor`. If USB devices change after replugging, recreate the collector with `docker compose up -d --force-recreate monitor`.

## Private dashboard

The container listens internally on port 8765, with the port published to the host loopback address only. Docker Engine 28+ is required because older versions may expose loopback-published ports on the same L2 network. [Docker documentation](https://docs.docker.com/engine/network/port-publishing/).

Use SSH forwarding or install Tailscale on the host and join a suitably restricted private tailnet:

```bash
sudo tailscale up
sudo tailscale serve status
sudo tailscale serve --bg 8765
sudo tailscale serve status
```

Open the reported HTTPS address with Tailscale active. Do not use Funnel or public port forwarding. The viewer lacks separate authentication. Update OAN_WEB_PORT and the tunnel/Serve port if needed. Dashboard date labels use browser local time; alert texts use OAN_TZ (UTC by default).

## Persistence and lifecycle

Data and credentials persist on the host in two directories. Monitor has no IP networking and only the selected hardware path or D-Bus socket. Containers run as host UID/GID, read-only filesystem, drop capabilities, restricted local logs. Both containers restart unless stopped when Docker restarts. Health checks indicate liveness and HTTP availability, not RF success, and unhealthy status alone does not restart a container.

```bash
docker compose logs -f monitor
docker compose restart monitor
docker compose stop
docker compose up -d
docker compose down
```

Down preserves bind-mounted files. Stop both collectors/viewers before copying a consistent database/config from OAN 1.6/1.7 to datos/. Reconfigure Linux transport/profile and enter credentials separately; do not copy old credential files to datos/. Do not publish station data, credentials, private URLs, operational log files or CSV exports.

## Validation

Software regression testing on Linux x86-64 uses synthetic radios and local SQLite/HTTP. Docker is unavailable in the development workspace, so an actual Docker image build/Compose deployment and native ARM64 hardware testing are pending. A GitHub Actions build/HTTP smoke test is included for future repository runs. Release as a pre-release until tested. MIT code and documentation; the OAN logo is separate (BRANDING.md).
