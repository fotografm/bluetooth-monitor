#!/usr/bin/env python3
"""
BLE wardriving scanner using Nordic nRF Sniffer for Bluetooth LE firmware.
Captures all advertising packets and stores devices to SQLite.
"""
import sys, os, time, json, signal, struct, logging, hashlib
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

import config
from db_bluetooth import get_db, init_db, upsert_device
from company_ids import lookup_company, APPLE_CONTINUITY
import oui

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    datefmt='%H:%M:%S'
)

APPLE_ID = 0x004C
EDDYSTONE_UUID = 0xFEAA

EDDYSTONE_SCHEMES = {0x00: 'http://www.', 0x01: 'https://www.', 0x02: 'http://', 0x03: 'https://'}
EDDYSTONE_EXPANSIONS = {
    0x00: '.com/', 0x01: '.org/', 0x02: '.edu/', 0x03: '.net/', 0x04: '.info/',
    0x05: '.biz/', 0x06: '.gov/', 0x07: '.com',  0x08: '.org',  0x09: '.edu',
    0x0A: '.net',  0x0B: '.info', 0x0C: '.biz', 0x0D: '.gov',
}

_running = True

def _handle_signal(sig, frame):
    global _running
    logging.info("Signal %d — shutting down", sig)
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


def decode_eddystone_url(data):
    if len(data) < 2:
        return None
    scheme = EDDYSTONE_SCHEMES.get(data[0], '?://')
    url = scheme
    for b in data[1:]:
        if b in EDDYSTONE_EXPANSIONS:
            url += EDDYSTONE_EXPANSIONS[b]
        elif 0x20 <= b <= 0x7E:
            url += chr(b)
    return url


def parse_ibeacon(data_bytes):
    """Parse Apple iBeacon from manufacturer-specific payload (after company ID bytes).
    iBeacon: type=0x02, length=0x15, then 16-byte UUID, 2-byte major, 2-byte minor, 1-byte tx
    """
    if len(data_bytes) < 23:
        return None, None, None
    if data_bytes[0] != 0x02 or data_bytes[1] != 0x15:
        return None, None, None
    uuid_bytes = data_bytes[2:18]
    uuid_str = (f'{uuid_bytes[0]:02X}{uuid_bytes[1]:02X}{uuid_bytes[2]:02X}{uuid_bytes[3]:02X}-'
                f'{uuid_bytes[4]:02X}{uuid_bytes[5]:02X}-'
                f'{uuid_bytes[6]:02X}{uuid_bytes[7]:02X}-'
                f'{uuid_bytes[8]:02X}{uuid_bytes[9]:02X}-'
                + ''.join(f'{b:02X}' for b in uuid_bytes[10:16]))
    major = (data_bytes[18] << 8) | data_bytes[19]
    minor = (data_bytes[20] << 8) | data_bytes[21]
    return uuid_str, major, minor


def parse_ad(payload):
    """Parse AD structures from BLE advertising payload (after address bytes are stripped).
    Returns dict: name, flags, tx_power, manufacturer_id, company_data_hex,
                  apple_device_type, service_uuids, ibeacon_uuid/major/minor, eddystone_url
    """
    result = dict(name=None, flags=None, tx_power=None,
                  manufacturer_id=None, company_data_hex=None,
                  apple_device_type=None, service_uuids=[],
                  ibeacon_uuid=None, ibeacon_major=None, ibeacon_minor=None,
                  eddystone_url=None)
    i = 0
    service_data_map = {}  # uuid16 → data bytes

    while i < len(payload):
        length = payload[i]
        if length == 0 or (i + length) >= len(payload):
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
                payload_bytes = data[2:]
                result['manufacturer_id']  = mfr_id
                result['company_data_hex'] = bytes(payload_bytes).hex() if payload_bytes else ''
                if mfr_id == APPLE_ID:
                    if payload_bytes:
                        result['apple_device_type'] = APPLE_CONTINUITY.get(
                            payload_bytes[0], f'Apple 0x{payload_bytes[0]:02X}')
                    ib_uuid, ib_major, ib_minor = parse_ibeacon(payload_bytes)
                    if ib_uuid:
                        result['ibeacon_uuid']  = ib_uuid
                        result['ibeacon_major'] = ib_major
                        result['ibeacon_minor'] = ib_minor
                        result['apple_device_type'] = 'iBeacon'

        elif ad_type in (0x02, 0x03):
            for j in range(0, len(data) - 1, 2):
                result['service_uuids'].append(f'{data[j] | (data[j+1] << 8):04X}')

        elif ad_type in (0x06, 0x07):
            for j in range(0, len(data) - 15, 16):
                result['service_uuids'].append(bytes(data[j:j+16])[::-1].hex().upper())

        elif ad_type == 0x16 and len(data) >= 2:
            # Service data — 16-bit UUID
            uuid16 = data[0] | (data[1] << 8)
            service_data_map[uuid16] = data[2:]

    # Eddystone URL from service data
    if EDDYSTONE_UUID in service_data_map:
        sd = service_data_map[EDDYSTONE_UUID]
        if sd and sd[0] == 0x10:   # Eddystone-URL frame type
            result['eddystone_url'] = decode_eddystone_url(sd[2:])  # skip frame type + tx power

    return result


def compute_fingerprint(manufacturer_id, apple_device_type, service_uuids, tx_power, flags, company_data_hex):
    """Stable hash from advertising payload structure — survives RPA rotation.
    Two identical-model devices get the same fingerprint; that is acceptable.
    Returns 16-hex-char string or None.
    """
    parts = []

    if manufacturer_id is not None:
        parts.append(f'M:{manufacturer_id}')

    if apple_device_type:
        parts.append(f'A:{apple_device_type}')
        # Bytes 2-5 of Apple Continuity payload encode device capability class (stable).
        if company_data_hex and len(company_data_hex) >= 8:
            parts.append(f'AC:{company_data_hex[4:8]}')

    uuids_list = service_uuids if isinstance(service_uuids, list) else json.loads(service_uuids or '[]')
    if uuids_list:
        parts.append('U:' + ','.join(sorted(uuids_list)))

    if tx_power is not None:
        parts.append(f'T:{tx_power}')

    if flags is not None:
        parts.append(f'F:{flags}')

    if not parts:
        return None

    return hashlib.sha256('|'.join(parts).encode()).hexdigest()[:16]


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

    mac   = mac_str(ble.advAddress)
    atype = addr_type_str(ble.advAddress, ble.txAddrType)
    rssi  = packet.RSSI

    payload = ble.payload
    if not payload:
        return

    # ble.payload starts with AdvA address bytes — skip them to reach AD structures.
    if ble.advType in (0, 2, 4, 6):
        ad_offset = 6
    elif ble.advType == 7:
        ad_offset = 1 + (payload[0] & 0x3F) if payload else len(payload)
    else:
        ad_offset = 6

    ad = parse_ad(payload[ad_offset:])

    # Name: prefer our parser; fall back to SnifferAPI's extracted name
    api_name = ble.name.strip('"') if hasattr(ble, 'name') and ble.name not in ('""', '') else None
    name = ad['name'] or api_name or None

    mfr_id   = ad['manufacturer_id']
    mfr_name = lookup_company(mfr_id) if mfr_id else None
    if mfr_name is None and atype == 'PUBLIC':
        mfr_name = oui.lookup(mac)

    fp = compute_fingerprint(
        mfr_id, ad['apple_device_type'], ad['service_uuids'],
        ad['tx_power'], ad['flags'], ad['company_data_hex']
    )

    now_ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    try:
        upsert_device(
            con, mac, atype, name, mfr_id, mfr_name,
            ad['company_data_hex'], ad['apple_device_type'],
            ad['service_uuids'], ad['tx_power'], ad['flags'],
            rssi, fp,
            ad['ibeacon_uuid'], ad['ibeacon_major'], ad['ibeacon_minor'],
            ad['eddystone_url'],
            now_ts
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

    logging.info("bt_scanner starting — port=%s baud=%d", config.SNIFFER_PORT, config.SNIFFER_BAUD)

    init_db()
    con = get_db()

    sniffer = Sniffer.Sniffer(portnum=config.SNIFFER_PORT, baudrate=config.SNIFFER_BAUD)
    sniffer.start()
    sniffer.scan(findScanRsp=True, findAux=True)

    logging.info("Scanning for BLE advertising packets…")

    pkt_count  = 0
    flush_tick = 0

    while _running:
        time.sleep(0.1)
        packets = sniffer.getPackets()
        for pkt in packets:
            pkt_count += 1
            process_packet(pkt, con)

        flush_tick += 1
        if flush_tick >= 100:
            flush_tick = 0
            try:
                row = con.execute("SELECT COUNT(*) FROM ble_devices").fetchone()
                dev_count = row[0] if row else 0
            except Exception:
                dev_count = 0
            logging.info("packets=%d  unique_devices=%d", pkt_count, dev_count)

    sniffer.doExit(join=True)
    con.close()
    logging.info("bt_scanner stopped — %d packets processed", pkt_count)


if __name__ == '__main__':
    main()
