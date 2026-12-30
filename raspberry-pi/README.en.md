# OAN Energy Monitor · Raspberry Pi Edition 1.7.0-pi.1

[Español](README.md)

A headless Linux variant of OAN Energy Monitor Community Edition 1.7, by Patricio Cabané Toledo — CD3OTG / Onsite Adventure Network. No desktop, display, or Tkinter is required; administration is through SSH and the web interface remains read-only. The MeshCore collector, multi-hop route recovery, local SQLite data and graphs are retained.

## Install

Recommended target: Raspberry Pi OS Lite 64-bit, Python 3.10+, stable supply and a MeshCore USB serial or BLE companion configured for your authorized network. USB is recommended for a permanent station. ARM and real BLE testing are still pending; no guarantee for ARMv6/32-bit.

```bash
sudo apt update
sudo apt install python3-venv python3-pip unzip
mkdir -p ~/oan-monitor
unzip OAN_Energy_Monitor_RaspberryPi_v1.7.zip -d ~/oan-monitor
cd ~/oan-monitor
bash instalar_pi.sh
./oan.sh devices usb
./oan.sh setup
./oan.sh run --prompt
```

Use the stable `/dev/serial/by-id/...` endpoint where available. If serial permission is denied, inspect the device group and, if appropriate, join `dialout` with `sudo usermod -aG dialout "$USER"`; log out and back in. Never run the collector as root or make the serial port world-writable. BLE requires functional BlueZ (`sudo apt install bluez`, `sudo systemctl enable --now bluetooth`); scan through `./oan.sh devices ble`.

Choose the companion's existing RF profile or strict verification, optionally the Chile preset (not universal). The software does not change RF settings. Interval defaults to four hours. Only query repeaters you own or are authorized to monitor. From another SSH session in the same folder:

```bash
./oan.sh detected
./oan.sh add --key SYNTHETIC_KEY_PREFIX
./oan.sh list
./oan.sh poll "Exact repeater name"
./oan.sh web
```

Replace the example key with a real, authorized, unique 12–64-character hexadecimal public-key prefix. You can add by exact name too (`--name`). The detected list reads stored adverts/contacts, not a network-wide active scan. Node list updates are applied live. To change the transport, interval, RF profile or password, stop and restart the collector. See `./oan.sh --help` and the Spanish command table.

## Private dashboard

The viewer listens exclusively at 127.0.0.1:8765, with no independent authentication. Use SSH forwarding (`ssh -L 8765:127.0.0.1:8765 USER@PI`) or Tailscale Serve. Install [Tailscale on Linux](https://tailscale.com/docs/install/linux), join a restricted private tailnet, then:

```bash
sudo tailscale up
sudo tailscale serve status
sudo tailscale serve --bg 8765
sudo tailscale serve status
```

Open the HTTPS URL displayed by Serve on your phone with Tailscale connected. Never use Funnel, public proxies or router port forwarding. The viewer exposes measurements and node names to authorized users; not credentials or raw packet logs. Check existing Serve configuration before changes.

## Unattended startup

Stop foreground processes first. If you opt in to credentials stored on disk, in a private owner-only mode-0600 file (not encrypted), configure and install two systemd services:

```bash
./oan.sh credentials
./oan.sh check
./instalar_servicios.sh
systemctl status oan-monitor oan-web --no-pager
journalctl -u oan-monitor -f
```

The installer needs sudo for creating system units, but both services run as your normal user. If you reject password storage, use the foreground `run --prompt` instead. Setup, credential changes and service replacement require the collector to be stopped. Use `sudo systemctl restart oan-monitor` to restart and `./desinstalar_servicios.sh` to remove the units while preserving data. Service stop may wait for outstanding radio requests.

Private data is under `datos/`; do not publish it, credentials, exported CSVs, private web addresses or operational logs. To migrate from Windows 1.6/1.7, stop both old and new collectors/viewers, copy the SQLite database and private config into the Pi data directory, then run setup again to select the Linux endpoint and radio profile.

## Tests and license

```bash
.venv/bin/python -m unittest PRUEBAS_PI PRUEBAS_WEB PRUEBAS_COMMUNITY -v
```

Synthetic Linux x86-64 validation only; Raspberry Pi/ARM dependency installation, hardware links and actual systemd boot still need field validation. This is a pre-release. The code and documentation are MIT licensed; OAN branding is separate. See BRANDING.md and THIRD_PARTY.md.
