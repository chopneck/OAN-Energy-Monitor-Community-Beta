# OAN Energy Monitor

Independent energy and telemetry monitoring for authorized MeshCore repeaters  
Onsite Adventure Network (OAN) · Patricio Cabané Toledo — CD3OTG · Chile

[Español](README.md)

![OAN logo](logo_oan.png)

Monitor battery voltage, reported temperature, availability and network diagnostics with a MeshCore companion. Local SQLite records, configurable polling, multi-hop route recovery, discovery from stored adverts, alerts, graphs, CSV and a private read-only web viewer. No CoreScope or cloud telemetry server required.

| Edition | Installation | Status |
| --- | --- | --- |
| Windows Community 1.7.1 | [Guide](windows/README.en.md) | Beta |
| Raspberry Pi 1.7.0-pi.1 | [Guide](raspberry-pi/README.en.md) | Pre-release, native ARM/hardware testing pending |
| Docker 1.7.0-docker.1 | [Guide](docker/README.en.md) | Pre-release, CI build and HTTP smoke test passed; hardware testing pending |

Once published, the Releases section will offer the platform-specific ZIP packages. Choose one edition. The UI is currently Spanish; documentation is available in English and Spanish. The project targets USB/BLE companion firmware, with the correct preconfigured regional RF settings. The software does not change those settings or firmware.

Treat all telemetry as operational data. Query authorized repeaters only. Do not expose the private read-only web viewer to the public internet; use SSH forwarding or Tailscale Serve with restricted access. Unattended headless credentials are opt-in and use restrictive permissions, not encryption.

Version 1.6 was field-tested on Windows and a mobile phone through Tailscale by the author. The 1.7 variants passed synthetic software tests; real-device and platform-specific validation remains pending. The repository keeps the original variants in separate directories to preserve their code; consolidation is future work.

[Contributions](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

Code and documentation: [MIT](LICENSE). [OAN branding](BRANDING.md) is separate; see [third-party dependencies](THIRD_PARTY.md). Not an official MeshCore or Tailscale product.
