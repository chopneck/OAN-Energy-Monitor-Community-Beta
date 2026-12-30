# Changelog

## 1.7.0-docker.1 — Docker Compose Edition (pre-release)

- Python 3.12 slim Dockerfile for native Linux ARM64/AMD64 builds.
- Two services sharing one image: collector and read-only viewer.
- Explicit USB device mapping and optional experimental host BlueZ/D-Bus BLE override.
- Owner-only bind-mounted data and credentials in separate directories.
- Loopback-only host port publishing for current Docker Engine versions; private SSH/Tailscale access.
- Non-root UID/GID, read-only filesystem, dropped capabilities, bounded logs, no collector IP network.
- Host setup helper, local command wrapper, service restart policy and liveness checks.
- Synthetic regression tests, Docker-focused unit tests, future CI build and HTTP smoke test.
- Docker Engine/Compose and ARM real-hardware validation pending.

## 1.7.0-pi.1 — Raspberry Pi Edition

Headless collector, private control queue, setup, USB/BLE, systemd services, local data and optional unattended credentials.

## 1.7.0 Community Edition

Clean defaults, radio profiles, documentation and MIT license.

## 1.6

Private web viewer validated on Windows and with Tailscale on a mobile phone by CD3OTG.
