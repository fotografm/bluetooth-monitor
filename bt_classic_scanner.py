#!/usr/bin/env python3
"""
Classic Bluetooth (BR/EDR) scanner using the Pi Zero 2W's built-in BCM43438 chip.
Only discovers devices in DISCOVERABLE mode — far less passive than BLE scanning.
Runs periodic inquiry scans and stores results to SQLite.
"""
import sys, os, time, signal, logging, subprocess, re
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

import config
from db_bluetooth import get_db, init_db, upsert_classic

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    datefmt='%H:%M:%S'
)

SCAN_INTERVAL = 30   # seconds between inquiry cycles
INQUIRY_LEN   = 8    # 8 × 1.28 s ≈ 10 s inquiry window

_running = True

def _handle_signal(sig, frame):
    global _running
    logging.info("Signal %d — shutting down", sig)
    _running = False

signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT,  _handle_signal)


def hci_up():
    for cmd in [['hciconfig', 'hci0', 'up'],
                ['hciconfig', 'hci0', 'piscan']]:
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:
            logging.warning("hciconfig cmd failed: %s %s", cmd, r.stderr.decode())


def inquiry_scan():
    """Run hcitool inq and return list of {mac, device_class} dicts."""
    try:
        r = subprocess.run(
            ['hcitool', 'inq', f'--length={INQUIRY_LEN}', '--flush'],
            capture_output=True, text=True, timeout=INQUIRY_LEN * 1.5 + 5
        )
    except subprocess.TimeoutExpired:
        logging.warning("Inquiry scan timed out")
        return []
    except FileNotFoundError:
        logging.error("hcitool not found — install bluez")
        return []

    devices = []
    for line in r.stdout.splitlines():
        # Output format: "\t<MAC>\tclock offset: 0x...\tclass: 0x..."
        m = re.match(r'\s*([0-9A-F]{2}(?::[0-9A-F]{2}){5})', line, re.IGNORECASE)
        if not m:
            continue
        mac = m.group(1).upper()
        cls_m = re.search(r'class:\s*(0x[0-9A-Fa-f]+)', line)
        dev_class = cls_m.group(1) if cls_m else None
        devices.append({'mac': mac, 'device_class': dev_class})

    return devices


def get_name(mac):
    try:
        r = subprocess.run(
            ['hcitool', 'name', mac],
            capture_output=True, text=True, timeout=10
        )
        name = r.stdout.strip()
        return name if name and name != 'N/A' else None
    except Exception:
        return None


def scan_cycle(con):
    devices = inquiry_scan()
    if not devices:
        logging.info("Inquiry complete — no classic BT devices found (most modern devices are not discoverable)")
        return

    logging.info("Inquiry found %d classic BT device(s)", len(devices))
    now_ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    for d in devices:
        name = get_name(d['mac'])
        logging.info("  %s  class=%s  name=%s", d['mac'], d['device_class'], name)
        upsert_classic(con, d['mac'], name, d['device_class'], now_ts)

    con.commit()


def main():
    logging.info("bt_classic_scanner starting")
    init_db()
    hci_up()
    con = get_db()

    while _running:
        try:
            scan_cycle(con)
        except Exception as e:
            logging.exception("Scan cycle error: %s", e)
        # Sleep in small chunks so SIGTERM is handled promptly
        for _ in range(SCAN_INTERVAL * 10):
            if not _running:
                break
            time.sleep(0.1)

    con.close()
    logging.info("bt_classic_scanner stopped")


if __name__ == '__main__':
    main()
