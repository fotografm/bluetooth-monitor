#!/bin/bash
# install.sh — bluetooth-monitor installer for Raspberry Pi Zero 2W
# Run as root:  sudo bash install.sh
# Uses Nordic nRF52840 Dongle with nRF Sniffer for Bluetooth LE firmware.

set -uo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
DEPLOY_DIR="/home/user/bluetooth-monitor"
VENV="$DEPLOY_DIR/venv"
SVCDIR="/etc/systemd/system"
NRF_SNIFFER_URL="https://nsscprodmedia.blob.core.windows.net/prod/software-and-other-downloads/desktop-software/nrf-sniffer/sw/nrf_sniffer_for_bluetooth_le_4.1.1.zip"
NRF_SNIFFER_ZIP="/tmp/nrf_sniffer_ble.zip"

if [[ $EUID -ne 0 ]]; then
    echo "ERROR: Run as root:  sudo bash install.sh" >&2
    exit 1
fi

echo "==================================================================="
echo "  bluetooth-monitor — Pi Zero 2W installer"
echo "  Repo   : $REPO_DIR"
echo "  Deploy : $DEPLOY_DIR"
echo "==================================================================="
echo ""

# ── 1. System packages ────────────────────────────────────────────────────────
echo "[1/7] Installing system packages"
apt-get update -qq
apt-get install -y \
    python3 python3-venv python3-pip \
    sqlite3 \
    unzip wget

# ── 2. Deploy directories ─────────────────────────────────────────────────────
echo "[2/7] Creating deploy directories"
mkdir -p "$DEPLOY_DIR"/{db,templates,data,SnifferAPI}
chown -R user:user "$DEPLOY_DIR"

# ── 3. Download and extract SnifferAPI ────────────────────────────────────────
echo "[3/7] Fetching nRF Sniffer SnifferAPI"
if [ ! -f "$NRF_SNIFFER_ZIP" ]; then
    wget -q -O "$NRF_SNIFFER_ZIP" "$NRF_SNIFFER_URL" \
        && echo "     Downloaded nRF Sniffer package" \
        || { echo "ERROR: Failed to download nRF Sniffer package"; exit 1; }
fi
unzip -q -o "$NRF_SNIFFER_ZIP" "extcap/SnifferAPI/*" -d /tmp/nrf_sniffer_extract/
cp -r /tmp/nrf_sniffer_extract/extcap/SnifferAPI/. "$DEPLOY_DIR/SnifferAPI/"
chown -R user:user "$DEPLOY_DIR/SnifferAPI"
echo "     SnifferAPI installed to $DEPLOY_DIR/SnifferAPI"

# ── 4. Copy application files ─────────────────────────────────────────────────
echo "[4/7] Copying application files"
cp "$REPO_DIR"/config.py          "$DEPLOY_DIR/"
cp "$REPO_DIR"/db_bluetooth.py    "$DEPLOY_DIR/"
cp "$REPO_DIR"/bt_scanner.py      "$DEPLOY_DIR/"
cp "$REPO_DIR"/bt_web.py          "$DEPLOY_DIR/"
cp "$REPO_DIR"/company_ids.py     "$DEPLOY_DIR/"
cp "$REPO_DIR"/oui.py             "$DEPLOY_DIR/"
cp "$REPO_DIR"/raspi-style.css    "$DEPLOY_DIR/"
cp "$REPO_DIR"/templates/*.html   "$DEPLOY_DIR/templates/"
chown -R user:user "$DEPLOY_DIR"

# ── 5. Python venv ────────────────────────────────────────────────────────────
echo "[5/7] Creating Python venv"
if [ ! -f "$VENV/bin/python" ]; then
    sudo -u user python3 -m venv "$VENV"
else
    echo "     Venv exists — skipping creation"
fi
sudo -u user "$VENV/bin/pip" install --upgrade pip wheel --quiet
sudo -u user "$VENV/bin/pip" install \
    flask \
    pyserial \
    psutil \
    || { echo "ERROR: pip install failed"; exit 1; }
echo "     Venv ready: $VENV"

# ── 6. Download OUI database ──────────────────────────────────────────────────
echo "[6/7] Downloading IEEE OUI database"
wget -q -O "$DEPLOY_DIR/data/oui.csv" \
    https://standards-oui.ieee.org/oui/oui.csv 2>/dev/null \
    && echo "     OUI database downloaded" \
    || echo "     OUI download failed — MAC manufacturer lookup unavailable"
chown user:user "$DEPLOY_DIR/data/oui.csv" 2>/dev/null || true

# ── 7. Initialise database ────────────────────────────────────────────────────
echo "[7/7] Initialising database and installing services"
sudo -u user "$VENV/bin/python" "$DEPLOY_DIR/db_bluetooth.py"
chown user:user "$DEPLOY_DIR/db/" "$DEPLOY_DIR/db/"*.db 2>/dev/null || true

# ── Install systemd services ──────────────────────────────────────────────────
cp "$REPO_DIR/systemd/bluetooth-monitor-scan.service" "$SVCDIR/"
cp "$REPO_DIR/systemd/bluetooth-monitor-web.service"  "$SVCDIR/"
systemctl daemon-reload
systemctl enable bluetooth-monitor-scan bluetooth-monitor-web
echo "     Services enabled"

# ── ModemManager — prevent serial port interference ───────────────────────────
if systemctl is-active --quiet ModemManager; then
    systemctl stop ModemManager
    systemctl disable ModemManager
    echo "     ModemManager disabled (would hijack nRF Sniffer serial port)"
fi

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo "==================================================================="
echo "  Install complete."
echo ""
echo "  Start services:"
echo "    sudo systemctl start bluetooth-monitor-scan bluetooth-monitor-web"
echo ""
echo "  Then reboot to verify:"
echo "    sudo reboot"
echo ""
IP=$(hostname -I | awk '{print $1}')
echo "  Access at: http://$IP"
echo ""
echo "  Port summary:"
echo "    80  — BLE Devices web interface"
echo ""
echo "  Hardware:"
echo "    /dev/ttyACM0 — nRF52840 Dongle (nRF Sniffer for Bluetooth LE)"
echo "==================================================================="
