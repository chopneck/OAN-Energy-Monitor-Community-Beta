# Changelog / Registro de cambios

## 1.7.1 — Windows Community beta

- Close SQLite connections deterministically after commit or rollback, including on exceptions. Fix Windows CI errors when temporary databases are removed.
- Close the direct SQLite handle in the migration test.
- Add two regression tests for handle closure, commit and rollback. Windows CI revalidation and actual-radio validation remain pending.

## 1.7.0 — Community Edition

- New clean-install defaults: no monitored repeaters, saved endpoint or station-specific credentials.
- First-run radio assistant; use existing regional settings or verify frequency, bandwidth, SF and CR before polling. Optional MeshCore Chile preset; no RF settings are written.
- Browser-local time display on the web dashboard.
- Windows setup scripts with a local virtual environment.
- Spanish and English documentation, publication instructions, MIT code license and separate branding notice.
- Privacy-aware repository defaults, synthetic fixtures, and GitHub Actions workflow.
- 58 synthetic regression tests passed in the development environment (Python 3.12); Windows/real-radio validation of this edition remains pending.

## 1.6 — Private web viewer

- Read-only loopback HTTP viewer, mobile-friendly dashboard and private Tailscale Serve access.
- Personal installation validated by CD3OTG on Windows with local web access and phone via Tailscale.

## Earlier versions

- USB/BLE companion support, multi-hop path recovery, discovery via adverts, configurable alert thresholds, preserved historical measurements and CSV export.
