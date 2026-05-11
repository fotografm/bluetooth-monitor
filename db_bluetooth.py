#!/usr/bin/env python3
import sqlite3, os, json
import config

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS ble_devices (
    mac              TEXT PRIMARY KEY,
    address_type     TEXT,
    name             TEXT,
    manufacturer_id  INTEGER,
    manufacturer_name TEXT,
    company_data_hex TEXT,
    apple_device_type TEXT,
    service_uuids    TEXT,
    tx_power         INTEGER,
    flags            INTEGER,
    best_rssi        INTEGER,
    last_rssi        INTEGER,
    fingerprint      TEXT,
    ibeacon_uuid     TEXT,
    ibeacon_major    INTEGER,
    ibeacon_minor    INTEGER,
    eddystone_url    TEXT,
    first_seen       TEXT NOT NULL,
    last_seen        TEXT NOT NULL,
    seen_count       INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_last_seen  ON ble_devices(last_seen DESC);
CREATE INDEX IF NOT EXISTS idx_best_rssi  ON ble_devices(best_rssi DESC);
CREATE INDEX IF NOT EXISTS idx_fingerprint ON ble_devices(fingerprint);

CREATE TABLE IF NOT EXISTS bt_classic (
    mac          TEXT PRIMARY KEY,
    name         TEXT,
    device_class TEXT,
    first_seen   TEXT NOT NULL,
    last_seen    TEXT NOT NULL,
    seen_count   INTEGER NOT NULL DEFAULT 1
);
"""

# Columns added after initial release — migrated gracefully
_MIGRATIONS = [
    "ALTER TABLE ble_devices ADD COLUMN fingerprint   TEXT",
    "ALTER TABLE ble_devices ADD COLUMN ibeacon_uuid  TEXT",
    "ALTER TABLE ble_devices ADD COLUMN ibeacon_major INTEGER",
    "ALTER TABLE ble_devices ADD COLUMN ibeacon_minor INTEGER",
    "ALTER TABLE ble_devices ADD COLUMN eddystone_url TEXT",
]

def get_db():
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = get_db()
    # Migrations first so new columns exist before indexes are created
    for sql in _MIGRATIONS:
        try:
            con.execute(sql)
            con.commit()
        except sqlite3.OperationalError:
            pass  # column already exists
    con.executescript(SCHEMA)
    con.commit()
    con.close()

def upsert_device(con, mac, address_type, name, manufacturer_id, manufacturer_name,
                  company_data_hex, apple_device_type, service_uuids, tx_power, flags,
                  rssi, fingerprint, ibeacon_uuid, ibeacon_major, ibeacon_minor,
                  eddystone_url, now_ts):
    uuids_json = json.dumps(service_uuids) if service_uuids else "[]"
    con.execute("""
        INSERT INTO ble_devices
            (mac, address_type, name, manufacturer_id, manufacturer_name,
             company_data_hex, apple_device_type, service_uuids, tx_power, flags,
             best_rssi, last_rssi, fingerprint,
             ibeacon_uuid, ibeacon_major, ibeacon_minor, eddystone_url,
             first_seen, last_seen, seen_count)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)
        ON CONFLICT(mac) DO UPDATE SET
            last_seen         = excluded.last_seen,
            last_rssi         = excluded.last_rssi,
            best_rssi         = MAX(best_rssi, excluded.best_rssi),
            seen_count        = seen_count + 1,
            name              = COALESCE(name, excluded.name),
            manufacturer_id   = COALESCE(manufacturer_id,   excluded.manufacturer_id),
            manufacturer_name = COALESCE(manufacturer_name, excluded.manufacturer_name),
            company_data_hex  = COALESCE(company_data_hex,  excluded.company_data_hex),
            apple_device_type = COALESCE(apple_device_type, excluded.apple_device_type),
            service_uuids     = CASE WHEN service_uuids='[]' THEN excluded.service_uuids ELSE service_uuids END,
            tx_power          = COALESCE(tx_power,    excluded.tx_power),
            flags             = COALESCE(flags,       excluded.flags),
            fingerprint       = COALESCE(excluded.fingerprint, fingerprint),
            ibeacon_uuid      = COALESCE(ibeacon_uuid,  excluded.ibeacon_uuid),
            ibeacon_major     = COALESCE(ibeacon_major, excluded.ibeacon_major),
            ibeacon_minor     = COALESCE(ibeacon_minor, excluded.ibeacon_minor),
            eddystone_url     = COALESCE(eddystone_url, excluded.eddystone_url)
    """, (mac, address_type, name, manufacturer_id, manufacturer_name,
          company_data_hex, apple_device_type, uuids_json, tx_power, flags,
          rssi, rssi, fingerprint,
          ibeacon_uuid, ibeacon_major, ibeacon_minor, eddystone_url,
          now_ts, now_ts))

def upsert_classic(con, mac, name, device_class, now_ts):
    con.execute("""
        INSERT INTO bt_classic (mac, name, device_class, first_seen, last_seen, seen_count)
        VALUES (?,?,?,?,?,1)
        ON CONFLICT(mac) DO UPDATE SET
            last_seen    = excluded.last_seen,
            seen_count   = seen_count + 1,
            name         = COALESCE(name, excluded.name),
            device_class = COALESCE(device_class, excluded.device_class)
    """, (mac, name, device_class, now_ts, now_ts))

def get_devices(con, limit=500, offset=0, sort="last_seen", order="desc"):
    allowed = {"last_seen","first_seen","best_rssi","last_rssi","seen_count",
               "mac","name","address_type","fingerprint","manufacturer_name"}
    if sort not in allowed:
        sort = "last_seen"
    order = "DESC" if order.lower() != "asc" else "ASC"
    rows = con.execute(
        f"SELECT * FROM ble_devices ORDER BY {sort} {order} LIMIT ? OFFSET ?",
        (limit, offset)
    ).fetchall()
    return [dict(r) for r in rows]

def get_nearby(con, minutes=2):
    rows = con.execute("""
        SELECT * FROM ble_devices
        WHERE last_seen >= datetime('now', ? || ' minutes')
        ORDER BY best_rssi DESC
    """, (f'-{minutes}',)).fetchall()
    return [dict(r) for r in rows]

def get_device(con, mac):
    row = con.execute("SELECT * FROM ble_devices WHERE mac=?", (mac,)).fetchone()
    return dict(row) if row else None

def get_classic_devices(con):
    rows = con.execute("SELECT * FROM bt_classic ORDER BY last_seen DESC").fetchall()
    return [dict(r) for r in rows]

def get_associations(con, minutes=5):
    """Devices seen together in the last N minutes — crude co-presence."""
    rows = con.execute("""
        SELECT mac, name, apple_device_type, manufacturer_name, best_rssi,
               address_type, fingerprint, last_seen
        FROM ble_devices
        WHERE last_seen >= datetime('now', ? || ' minutes')
        ORDER BY best_rssi DESC
    """, (f'-{minutes}',)).fetchall()
    return [dict(r) for r in rows]

def get_stats(con):
    row = con.execute("""
        SELECT COUNT(*) as total,
               SUM(CASE WHEN address_type='PUBLIC' THEN 1 ELSE 0 END) as public_count,
               SUM(CASE WHEN apple_device_type IS NOT NULL THEN 1 ELSE 0 END) as apple_count,
               SUM(CASE WHEN ibeacon_uuid IS NOT NULL THEN 1 ELSE 0 END) as beacon_count,
               SUM(CASE WHEN fingerprint IS NOT NULL THEN 1 ELSE 0 END) as fingerprinted,
               MAX(last_seen) as latest
        FROM ble_devices
    """).fetchone()
    classic = con.execute("SELECT COUNT(*) as c FROM bt_classic").fetchone()
    d = dict(row) if row else {}
    d['classic_count'] = classic['c'] if classic else 0
    return d

if __name__ == "__main__":
    init_db()
    print(f"DB initialised at {config.DB_PATH}")
