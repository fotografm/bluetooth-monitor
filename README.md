# bluetooth-monitor

Passive BLE wardriving monitor for **Raspberry Pi Zero 2W** using the **Nordic Semiconductor nRF52840 Dongle** (PCA10059). Captures every Bluetooth Low Energy advertising packet in range, decodes manufacturer data, fingerprints devices across MAC address rotation, and serves a live dark-theme web dashboard from the Pi's hotspot.

A separate scanner uses the Pi's built-in BCM43438 chip to run classic Bluetooth (BR/EDR) inquiry scans in parallel.

---

## Hardware

| Component | Details |
|-----------|---------|
| Pi Zero 2W | BCM2710A1 quad-core ARM Cortex-A53 @ 1 GHz, 512 MB RAM |
| nRF52840 Dongle | Nordic Semiconductor PCA10059 — flashed with **nRF Sniffer for Bluetooth LE v4.1.1** firmware |
| USB HAT | 4-port USB hub (connects dongle + optional GPS + Ethernet adapter) |
| Built-in BT | BCM43438 — used for classic BR/EDR inquiry scans only |

The nRF52840 does the heavy lifting. Compared to the Pi's built-in BCM43438 (BLE 4.2 only), the nRF52840 offers:

- **BLE 5.0** — extended advertising, 2M PHY, Coded PHY (long range)
- **All three advertising channels** (37, 38, 39) scanned passively
- **SCAN_RSP** capture — catches extra manufacturer data in scan responses
- **No interference** with the hotspot, which runs on the Pi's built-in Wi-Fi

---

## What It Captures

### BLE (passive — all devices, no interaction)

The nRF52840 puts itself in continuous scan mode on channels 37, 38, 39 and forwards every advertising packet over USB serial at 1 Mbit/s using the Nordic SLIP-framed protocol. The scanner decodes:

| AD Type | Contents |
|---------|----------|
| `0x01` | Flags — LE discoverable mode, BR/EDR support bits |
| `0x02` / `0x03` | 16-bit service UUIDs (incomplete / complete) |
| `0x06` / `0x07` | 128-bit service UUIDs |
| `0x08` / `0x09` | Shortened / Complete local name |
| `0x0A` | TX Power Level |
| `0x16` | Service data — Eddystone URL/UID/TLM |
| `0xFF` | Manufacturer specific — Apple Continuity, iBeacon, Microsoft CDP, Samsung, etc. |

**Apple Continuity Protocol** device types decoded: iBeacon, AirDrop, AirPods / AirPods Pro, Hey Siri, AirPlay Target/Source, Handoff, Nearby Action, Nearby Info, and more.

**iBeacon** UUID / major / minor parsed from Apple manufacturer data (`type=0x02, length=0x15`).

**Eddystone-URL** decoded from service data frames (UUID `0xFEAA`, frame type `0x10`).

**BLE address types** classified:

| Type | Description |
|------|-------------|
| `PUBLIC` | IEEE-assigned OUI — globally unique, MAC lookup possible |
| `RANDOM_STATIC` | Stable for device lifetime, set at manufacture |
| `RANDOM_RESOLVABLE (RPA)` | Rotates every ~15 min; resolved by fingerprint |
| `RANDOM_NON_RESOLVABLE` | Short-lived, no stable identifier |

### Classic Bluetooth (active inquiry — discoverable devices only)

The Pi's built-in BCM43438 runs `hcitool inq` inquiry scans every 30 seconds. Only discovers devices that are **actively in discoverable mode** (far less passive than BLE). Returns device name and Bluetooth device class.

---

## Privacy Fingerprint

Modern BLE devices use **Resolvable Private Addresses (RPA)** that rotate approximately every 15 minutes. The same physical device appears with a different MAC on each rotation.

This project computes a **payload fingerprint** — a stable 16-hex-character hash derived from the parts of the advertising payload that do **not** change between rotations:

```
fingerprint = SHA-256( manufacturer_id | apple_device_type | apple_capability_bytes | service_uuids | tx_power | flags )[:16]
```

The fingerprint **persists across MAC rotation** for the same device. Two devices of identical model and firmware will share a fingerprint — that is an inherent limitation of passive observation without the Identity Resolving Key (IRK). Despite this, it meaningfully links sightings of the same individual device over time.

The device detail page explains the fingerprint's significance based on the device's address type.

---

## Web Interface

Served on **port 80** from `0.0.0.0` — accessible from any device connected to the Pi's hotspot.

### BLE Devices tab

Live auto-refreshing table (5-second interval) of all observed BLE devices:

- MAC address, address type badge (PUB / R-STATIC / RPA / RAND)
- Device name, manufacturer (from BT SIG company ID list and IEEE OUI database)
- Apple Continuity type or iBeacon/Eddystone badge
- Best RSSI and TX power
- Sighting count and last-seen timestamp
- Privacy fingerprint chip
- Full-text filter across all fields
- Sortable columns
- Click any row → device detail page

Stats bar shows: total devices, public addresses, Apple devices, beacons, fingerprinted devices, classic BT devices.

### Nearby Now tab

Card grid of all devices seen in the last 2 minutes — a **live snapshot of who is physically co-located** with the monitor at this moment. Devices appearing together in this view are carried by the same people or occupy the same space. Cards show RSSI, address type, Apple type, and fingerprint.

### Classic BT tab

Table of classic Bluetooth devices discovered via inquiry scan — name, device class (hex), first/last seen, sighting count. Most modern devices are not discoverable by default; this tab captures printers, speakers, car kits, and devices whose users have manually enabled discoverability.

### Device Detail page

Full decoded view for a single BLE device:

- **Identity** — MAC, address type, name, manufacturer, company ID, Apple type
- **Privacy Fingerprint** — hash with contextual explanation of its stability
- **Signal** — best RSSI, last RSSI, TX power, estimated distance, path loss in dB
- **Advertising Flags** — each bit decoded with on/off indicator chips
- **iBeacon / Eddystone** — UUID, major/minor, or decoded URL
- **Service UUIDs** — with human-readable names for standard UUIDs
- **Manufacturer data** — raw hex payload

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  Raspberry Pi Zero 2W                               │
│                                                     │
│  nRF52840 ──USB──► bt_scanner.py ──► bluetooth.db  │
│  (BLE sniffer)      (SnifferAPI)       (SQLite WAL) │
│                                                     │
│  BCM43438 ──────► bt_classic_scanner.py ──────────► │
│  (built-in BT)    (hcitool inq)                     │
│                                                     │
│  bt_web.py (Flask, port 80) ◄── bluetooth.db        │
│       │                                             │
│  wlan0 hotspot ──► browser on phone/laptop          │
└─────────────────────────────────────────────────────┘
```

**Three systemd services:**

| Service | User | Description |
|---------|------|-------------|
| `bluetooth-monitor-scan` | `user` (dialout group) | BLE scanner via nRF52840 |
| `bluetooth-monitor-web` | `root` | Flask web server on port 80 |
| `bluetooth-monitor-classic` | `root` | Classic BT inquiry scanner |

SQLite runs in **WAL mode** — the scanner writes while the web server reads concurrently with no locking contention.

---

## Firmware Flashing

The nRF52840 dongle ships in USB DFU bootloader mode (`VID:PID 1915:521f`). The nRF Sniffer firmware is flashed using Nordic's `nrfutil` binary (v8.x, Secure DFU protocol — **not** the older `adafruit-nrfutil` which uses the incompatible v1 protocol).

```bash
# Download nrfutil binary (Linux x86_64)
curl -L https://files.nordicsemi.com/artifactory/swtools/external/nrfutil/executables/x86_64-unknown-linux-gnu/nrfutil -o nrfutil
chmod +x nrfutil

# Download and extract nRF Sniffer 4.1.1 hex
wget https://nsscprodmedia.blob.core.windows.net/prod/software-and-other-downloads/desktop-software/nrf-sniffer/sw/nrf_sniffer_for_bluetooth_le_4.1.1.zip
unzip nrf_sniffer_for_bluetooth_le_4.1.1.zip

# Generate DFU package and flash (dongle in DFU mode, LED pulsing)
./nrfutil nrf5sdk-tools pkg generate \
    --application hex/sniffer_nrf52840dongle_nrf52840_4.1.1.hex \
    --application-version 1 --hw-version 52 --sd-req 0x00 --debug-mode \
    sniffer_dfu.zip

./nrfutil nrf5sdk-tools dfu serial \
    --package sniffer_dfu.zip \
    --port /dev/ttyACM0 \
    --baud-rate 115200
```

**Important:** Stop ModemManager before flashing — it hijacks the CDC serial port and causes timeouts:

```bash
sudo systemctl stop ModemManager
```

After flashing, the dongle re-enumerates as `1915:522a` ("nRF Sniffer for Bluetooth LE").

---

## Installation

Run on the Raspberry Pi Zero 2W as root:

```bash
git clone https://github.com/fotografm/bluetooth-monitor
cd bluetooth-monitor
sudo bash install.sh
```

The installer:
1. Installs system packages (`python3-venv`, `python3-pip`, `sqlite3`, `bluez`)
2. Downloads the nRF Sniffer package and extracts `SnifferAPI/` to the deploy directory
3. Creates a Python venv and installs `flask`, `pyserial`, `psutil`
4. Downloads the IEEE OUI database (`oui.csv`) for MAC manufacturer lookup
5. Initialises the SQLite database
6. Installs and enables all three systemd services
7. Disables ModemManager (it would interfere with the sniffer serial port)

```bash
# Start services
sudo systemctl start bluetooth-monitor-scan bluetooth-monitor-web bluetooth-monitor-classic

# Verify
sudo systemctl status bluetooth-monitor-scan
sudo journalctl -u bluetooth-monitor-scan -f

# Reboot to confirm services start cleanly
sudo reboot
```

Access the web interface at `http://<pi-ip>` (port 80).

---

## Database

SQLite at `/home/user/bluetooth-monitor/db/bluetooth.db` in WAL mode.

### `ble_devices`

| Column | Description |
|--------|-------------|
| `mac` | Primary key — BLE MAC address (XX:XX:XX:XX:XX:XX) |
| `address_type` | PUBLIC / RANDOM_STATIC / RANDOM_RESOLVABLE / RANDOM_NON_RESOLVABLE |
| `name` | Device name from AD type 0x08 or 0x09 |
| `manufacturer_id` | BT SIG company ID (16-bit) from manufacturer-specific AD data |
| `manufacturer_name` | Human-readable name from company ID lookup table |
| `company_data_hex` | Raw manufacturer payload bytes (hex) after company ID |
| `apple_device_type` | Decoded Apple Continuity type string |
| `service_uuids` | JSON array of service UUID strings |
| `tx_power` | Advertised TX power in dBm (signed) |
| `flags` | LE advertising flags byte |
| `best_rssi` | Strongest observed RSSI in dBm |
| `last_rssi` | Most recent RSSI in dBm |
| `fingerprint` | 16-char privacy fingerprint hash (stable across RPA rotation) |
| `ibeacon_uuid` | iBeacon proximity UUID (if device is an iBeacon) |
| `ibeacon_major` | iBeacon major value |
| `ibeacon_minor` | iBeacon minor value |
| `eddystone_url` | Decoded Eddystone-URL string |
| `first_seen` | ISO 8601 UTC timestamp of first observation |
| `last_seen` | ISO 8601 UTC timestamp of most recent observation |
| `seen_count` | Total number of advertising packets observed |

### `bt_classic`

| Column | Description |
|--------|-------------|
| `mac` | Primary key — classic BT BD address |
| `name` | Device name from remote name request |
| `device_class` | Bluetooth device class (hex) |
| `first_seen` / `last_seen` | UTC timestamps |
| `seen_count` | Number of inquiry cycles this device was found in |

---

## Configuration

Edit `/home/user/bluetooth-monitor/config.py`:

```python
DEPLOY_DIR   = "/home/user/bluetooth-monitor"
DB_PATH      = DEPLOY_DIR + "/db/bluetooth.db"
SNIFFER_PORT = "/dev/ttyACM0"
SNIFFER_BAUD = 1000000        # 1 Mbit/s — required by nRF Sniffer v4.x firmware
OUI_CSV      = DEPLOY_DIR + "/data/oui.csv"
WEB_HOST     = "0.0.0.0"
WEB_PORT     = 80
```

After editing, restart the relevant service:

```bash
sudo systemctl restart bluetooth-monitor-scan   # for sniffer settings
sudo systemctl restart bluetooth-monitor-web    # for web settings
```

---

## Limitations

- **RPA fingerprinting is model-level, not device-level.** Two iPhones of the same model running the same iOS version will get identical fingerprints. True per-device tracking across rotation requires the IRK, which is only exchanged during pairing.
- **SCAN_RSP** frames are only captured when another active scanner triggers them. In pure passive mode, most scan response data is not seen.
- **Classic BT** requires target devices to be in discoverable mode. Modern phones and laptops are not discoverable by default.
- **BLE 5 Coded PHY** (long-range) is not enabled by default. The nRF Sniffer supports it but at the cost of significantly reduced throughput on standard advertising channels.
- **No GPS** — location tagging is not implemented. The `lat`/`lon` columns are reserved for a future GPS integration using the same pattern as the [pi4-cyberdeck](https://github.com/fotografm/pi4-cyberdeck) project.

---

## Related

- [pi4-cyberdeck](https://github.com/fotografm/pi4-cyberdeck) — Raspberry Pi 4B multi-sensor monitoring platform (WiFi scanning, ISM/RTL-SDR, GPS, satellite skymap)
- [Nordic nRF Sniffer for Bluetooth LE](https://www.nordicsemi.com/Products/Development-tools/nRF-Sniffer-for-Bluetooth-LE) — Official firmware and SnifferAPI documentation

---

## License

MIT — see [LICENSE](LICENSE).

The Nordic SnifferAPI (`SnifferAPI/` directory, downloaded during install) is subject to the [Nordic Semiconductor ASA license](https://www.nordicsemi.com/) and may only be used with Nordic Semiconductor integrated circuits.
