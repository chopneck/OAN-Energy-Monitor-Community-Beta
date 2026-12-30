# Release notes — v1.7.0-beta.1

First proposed community pre-release, packaged from three existing variants.

- Windows 1.7.0: clean setup, radio profiles, USB/BLE discovery, Tk desktop and separate private web dashboard; 58 synthetic regression tests passed.
- Raspberry Pi 1.7.0-pi.1: Linux headless collector, systemd scripts, SSH CLI, optional unattended credentials and private web viewer; 68 synthetic tests passed.
- Docker 1.7.0-docker.1: collector and web services, Compose USB and experimental BLE profiles, persistent data and separate credentials; 74 synthetic tests passed. Docker Engine was unavailable in the development environment, so no actual image was built or started.
- All editions retain independent telemetry, multi-hop retrieval, configurable polling, history, alerts and export.

1.6 was used successfully in the author's Windows station with remote access via Tailscale. Real-device and platform-specific tests of the community editions remain pending. These are beta releases, not a certified safety-critical system. Docker and Raspberry Pi hardware tests especially are needed.

Code and documentation: MIT. OAN logo and identity are separate.
