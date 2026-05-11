#!/usr/bin/env python3
"""
BLE wardriving scanner using Nordic nRF Sniffer for Bluetooth LE firmware.
Captures all advertising packets and stores devices to SQLite.
"""
import sys, os, time, json, signal, struct, logging
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

import config
from db_bluetooth import get_db, init_db, upsert_device
from company_ids import lookup_company, lookup_apple_type, APPLE_CONTINUITY
import oui

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    datefmt='%H:%M:%S'
)

APPLE_ID = 0x004C

_running = True

def _handle_signal(sig, frame):
    global _running
    logging.info("Signal %d received — shutting down", sig)
    _running = False

signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT,  _handle_signal)


def mac_str(addr_bytes):
    return ':'.join(f'{b:02X}' for b in addr_bytes[:6])


def addr_type_str(addr_bytes, tx_addr_type):
    if tx_addr_type == 0:
        return 'PUBLIC'
    top = (addr_bytes[0] >> 6) & 0x03
    if top == 0b11:
        return 'RANDOM_STATIC'
    if top == 0b01:
        return 'RANDOM_RESOLVABLE'
    return 'RANDOM_NON_RESOLVABLE'


def parse_ad(payload):
    """Parse AD structures from BLE advertising payload.
    Returns dict with: name, flags, tx_power, manufacturer_id, company_data_hex,
                       apple_device_type, service_uuids (list)
    """
    result = dict(name=None, flags=None, tx_power=None,
                  manufacturer_id=None, company_data_hex=None,
                  apple_device_type=None, service_uuids=[])
    i = 0
    while i < len(payload):
        length = payload[i]
        if length == 0 or i + length >= len(payload):
            break
        ad_type = payload[i + 1]
        data    = payload[i + 2 : i + 1 + length]
        i += length + 1

        if ad_type in (0x08, 0x09):
            try:
                result['name'] = bytes(data).decode('utf-8', errors='replace').strip('\x00')
            except Exception:
                pass

        elif ad_type == 0x01:
            if data:
                result['flags'] = data[0]

        elif ad_type == 0x0A:
            if data:
                result['tx_power'] = struct.unpack_from('b', bytes([data[0]]))[0]

        elif ad_type == 0xFF:
            if len(data) >= 2:
                mfr_id = data[0] | (data[1] << 8)
                result['manufacturer_id']  = mfr_id
                result['company_data_hex'] = bytes(data[2:]).hex() if len(data) > 2 else ''
                if mfr_id == APPLE_ID and len(data) > 2:
                    result['apple_device_type'] = APPLE_CONTINUITY.get(data[2], f'Apple 0x{data[2]:02X}')

        elif ad_type in (0x02, 0x03):
            for j in range(0, len(data) - 1, 2):
                result['service_uuids'].append(f'{data[j] | (data[j+1] << 8):04X}')

        elif ad_type in (0x06, 0x07):
            for j in range(0, len(data) - 15, 16):
                result['service_uuids'].append(bytes(data[j:j+16])[::-1].hex().upper())

    return result


def process_packet(packet, con):
    if not (packet.valid and packet.OK):
        return
    if packet.blePacket is None:
        return

    ble = packet.blePacket
    if ble.advAddress is None:
        return
    if ble.advType not in (0, 2, 4, 6, 7):
        return

    mac  = mac_str(ble.advAddress)
    atype = addr_type_str(ble.advAddress, ble.txAddrType)
    rssi = packet.RSSI

    payload = ble.payload
    if not payload:
        return

    # ble.payload starts with the AdvA address bytes followed by AD structures.
    # Skip: 6 bytes for single-address types; for extended (type 7), skip the
    # extended header (1-byte AdvMode/ExtHeaderLen + N header bytes).
    if ble.advType in (0, 2, 4, 6):
        ad_offset = 6
    elif ble.advType == 7:
        ad_offset = 1 + (payload[0] & 0x3F) if payload else len(payload)
    else:
        ad_offset = 6

    ad = parse_ad(payload[ad_offset:])

    # SnifferAPI also decodes name — use as fallback (it strips surrounding quotes)
    api_name = ble.name.strip('"') if hasattr(ble, 'name') and ble.name not in ('""', '') else None
    name = ad['name'] or api_name or None
    mfr_id    = ad['manufacturer_id']
    mfr_name  = lookup_company(mfr_id) if mfr_id else None
    if mfr_name is None and atype == 'PUBLIC':
        mfr_name = oui.lookup(mac)

    now_ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    try:
        upsert_device(
            con, mac, atype, name, mfr_id, mfr_name,
            ad['company_data_hex'], ad['apple_device_type'],
            ad['service_uuids'], ad['tx_power'], ad['flags'],
            rssi, now_ts
        )
        con.commit()
    except Exception as e:
        logging.warning("DB write error: %s", e)
        try:
            con.rollback()
        except Exception:
            pass


def main():
    from SnifferAPI import Sniffer, UART
    import SnifferAPI.Logger as Logger

    logging.info("bt_scanner starting — port=%s baud=%d", config.SNIFFER_PORT, config.SNIFFER_BAUD)

    init_db()
    con = get_db()

    sniffer = Sniffer.Sniffer(portnum=config.SNIFFER_PORT, baudrate=config.SNIFFER_BAUD)
    sniffer.start()
    sniffer.scan(findScanRsp=True, findAux=True)

    logging.info("Scanning for BLE advertising packets…")

    pkt_count  = 0
    dev_count  = 0
    flush_tick = 0

    while _running:
        time.sleep(0.1)
        packets = sniffer.getPackets()
        for pkt in packets:
            pkt_count += 1
            process_packet(pkt, con)

        flush_tick += 1
        if flush_tick >= 100:   # log stats every ~10s
            flush_tick = 0
            try:
                row = con.execute("SELECT COUNT(*) FROM ble_devices").fetchone()
                dev_count = row[0] if row else 0
            except Exception:
                pass
            logging.info("packets=%d  unique_devices=%d", pkt_count, dev_count)

    sniffer.doExit(join=True)
    con.close()
    logging.info("bt_scanner stopped — %d packets, %d unique devices", pkt_count, dev_count)


if __name__ == '__main__':
    main()
