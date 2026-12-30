# OAN Energy Monitor · Community Edition 1.7.1

[Español](README.md) · [Changelog](CHANGELOG.md)

An independent monitor for authorized MeshCore repeaters, created by **Patricio Cabané Toledo — CD3OTG / Onsite Adventure Network (OAN), Chile**. A USB or Bluetooth companion requests voltage and reported temperature through the mesh. Local SQLite storage, historical graphs, CSV export, route recovery, manual or scheduled polling, configurable alerts and a read-only mobile-friendly web viewer run without CoreScope or a cloud telemetry service.

![OAN logo](logo_oan.png)

## Requirements and installation

- Target platform: Windows 10/11; Python 3.10+ with Tk and the `py` launcher. Version 1.6 was validated by the author on real equipment; this community release passed synthetic tests and still needs physical Windows and network testing.
- A MeshCore companion using USB serial or BLE firmware, already configured for your authorized local mesh. Repeaters must support the relevant status/telemetry requests, and you must have permission to query them.
- Internet for the first dependency installation. The package pins `meshcore==2.3.25`; pip installs its dependencies. Local logging does not require internet.
- One shared authorized repeater password per session; no PIN or password is saved in the station configuration. The current desktop and web interfaces are in Spanish.

1. Download and extract the whole release ZIP into a writable directory, not directly from the archive.
2. Install [Python for Windows](https://www.python.org/downloads/windows/) if needed, including Tk and the launcher.
3. Double-click **INSTALAR_WINDOWS.bat**. It creates a local virtual environment and installs dependencies, with no administrator access required.
4. Double-click **INICIAR_WINDOWS.bat**. The setup assistant opens on first launch. Select **Asistente / radio** again to review the profile when stopped.

Manual PowerShell equivalent:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

## First measurements

1. In the radio setup, use the companion's existing settings, or verify expected frequency (MHz), bandwidth (kHz), spreading factor (SF) and coding rate (CR). The optional Chile preset is 927.875 MHz / 62.5 kHz / SF8 / CR5. It is NOT a worldwide setting. The monitor never changes RF configuration or firmware; the operator is responsible for selecting locally authorized settings. Strict verification refuses to query when a field differs or is unavailable.
2. Select USB or Bluetooth, then **Buscar dispositivos** (Scan devices). Identify your actual MeshCore companion. Enter the six-digit BLE PIN if required. Other non-MeshCore devices may also appear; close other apps using the companion.
3. Enter the polling interval (default 4 hours; supported range 0.5–168 h) and the authorized common repeater password. Press **Iniciar monitor** (Start). A clean installation has zero monitored nodes; it reads the local contact list without transmitting telemetry requests until you add nodes.
4. Click **RPT detectados** (Detected repeaters). Choose only repeaters you own or are authorized to monitor. Discovery relies on adverts received and stored by the companion. You can also add by exact advertised name or public-key prefix through **Editar / añadir repetidor** (stop first for manual editing).
5. **Consultar seleccionado ahora** requests an immediate sample. **Redescubrir ruta y consultar** asks for route rediscovery if necessary (it may reset the stored path in the companion). **Eliminar RPT** stops monitoring the selected repeater while preserving history.
6. Use **Configurar alertas** to set appropriate hardware thresholds. Voltage and temperature thresholds are disabled until configured. Reported temperature may be board temperature, not battery temperature; voltage is not a reliable universal state-of-charge percentage.

Requests are serialized and staggered to limit airtime. Failed requests are recorded as missing measurements, not fabricated samples. Availability means the last observed response, not a definitive declaration that a remote repeater is online/offline. Please minimize airtime and never query other operators' nodes without authorization.

## Private web access

Start **INICIAR_WEB.bat** in the same directory. Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The read-only web viewer refreshes every 30 seconds. It displays browser-local times (alert descriptions use the monitor PC's time zone). Historical data remains available when the collector is stopped.

For trusted remote access, install [Tailscale](https://tailscale.com/download) on the PC and phone and join a suitably restricted private tailnet. Enable HTTPS certificates if requested. Open PowerShell on the PC:

```powershell
tailscale serve status
tailscale serve --bg 8765
tailscale serve status
```

Open the HTTPS URL reported by Serve on the phone with Tailscale enabled. Check any preexisting service configuration before modifying it. To disable the publication, review the status and run `tailscale serve --bg 8765 off`.

The viewer binds only to loopback. It has no independent authentication. Do not use Funnel, public proxies or router port forwarding; access depends on the tailnet's access controls. Keep the host awake with the monitor, viewer, radio and internet connection active.

[Official Tailscale Serve docs](https://tailscale.com/docs/reference/tailscale-cli/serve).

## Local data and upgrades

The `datos/` directory contains private configuration, telemetry SQLite database, web heartbeat and optional custom logo. CSV exports can contain public keys, gateway information and route diagnostics, and are not anonymized. The web API omits these technical identifiers, endpoints and raw data but exposes monitored names and measurements. Do not publish your live data, station screenshots with private identifiers, configuration or private web URLs.

To upgrade from 1.6, stop both the old collector and viewer, back up `datos/`, extract 1.7 into a separate directory, and privately copy your old `datos/` if you want to preserve history. Never copy it to the repository. Start the installer and confirm the radio profile. The database schema remains compatible. To test from scratch, omit the old data directory. Never run both collectors on the same companion simultaneously, or both viewers on the same port.

## Tests and contribution

```powershell
.\.venv\Scripts\python.exe -m unittest PRUEBAS PRUEBAS_WEB PRUEBAS_COMMUNITY -v
```

The 60 automated synthetic tests cover transport simulation, decoding, route recovery, discovery, alerts, local persistence, read-only HTTP, privacy and regional configuration. They do not measure RF or test actual devices. GitHub Actions is included to verify Python 3.12 and 3.14 on Windows. Linux/macOS hardware compatibility is not yet validated. This utility is not a substitute for hardware battery safeguards or a safety-critical monitoring system.

Source and documentation: [MIT](LICENSE). The [OAN logo and identity](BRANDING.md) are separate. See [third-party dependencies](THIRD_PARTY.md) and [contribution guidelines](CONTRIBUTING.md). The Windows installer is a batch script, not a standalone executable.
