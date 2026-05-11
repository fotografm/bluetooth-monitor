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
    first_seen       TEXT NOT NULL,
    last_seen        TEXT NOT NULL,
    seen_count       INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_last_seen ON ble_devices(last_seen DESC);
CREATE INDEX IF NOT EXISTS idx_best_rssi ON ble_devices(best_rssi DESC);
"""

def get_db():
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = get_db()
    con.executescript(SCHEMA)
    con.commit()
    con.close()

def upsert_device(con, mac, address_type, name, manufacturer_id, manufacturer_name,
                  company_data_hex, apple_device_type, service_uuids, tx_power, flags,
                  rssi, now_ts):
    uuids_json = json.dumps(service_uuids) if service_uuids else "[]"
    con.execute("""
        INSERT INTO ble_devices
            (mac, address_type, name, manufacturer_id, manufacturer_name,
             company_data_hex, apple_device_type, service_uuids, tx_power, flags,
             best_rssi, last_rssi, first_seen, last_seen, seen_count)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)
        ON CONFLICT(mac) DO UPDATE SET
            last_seen        = excluded.last_seen,
            last_rssi        = excluded.last_rssi,
            best_rssi        = MAX(best_rssi, excluded.best_rssi),
            seen_count       = seen_count + 1,
            name             = COALESCE(name, excluded.name),
            manufacturer_id  = COALESCE(manufacturer_id, excluded.manufacturer_id),
            manufacturer_name= COALESCE(manufacturer_name, excluded.manufacturer_name),
            company_data_hex = COALESCE(company_data_hex, excluded.company_data_hex),
            apple_device_type= COALESCE(apple_device_type, excluded.apple_device_type),
            service_uuids    = CASE WHEN service_uuids='[]' THEN excluded.service_uuids ELSE service_uuids END,
            tx_power         = COALESCE(tx_power, excluded.tx_power),
            flags            = COALESCE(flags, excluded.flags)
    """, (mac, address_type, name, manufacturer_id, manufacturer_name,
          company_data_hex, apple_device_type, uuids_json, tx_power, flags,
          rssi, rssi, now_ts, now_ts))

def get_devices(con, limit=500, offset=0, sort="last_seen", order="desc"):
    allowed_sorts = {"last_seen","first_seen","best_rssi","last_rssi","seen_count","mac","name","address_type"}
    if sort not in allowed_sorts:
        sort = "last_seen"
    order = "DESC" if order.lower() != "asc" else "ASC"
    rows = con.execute(
        f"SELECT * FROM ble_devices ORDER BY {sort} {order} LIMIT ? OFFSET ?",
        (limit, offset)
    ).fetchall()
    return [dict(r) for r in rows]

def get_device(con, mac):
    row = con.execute("SELECT * FROM ble_devices WHERE mac=?", (mac,)).fetchone()
    return dict(row) if row else None

def get_stats(con):
    row = con.execute("""
        SELECT COUNT(*) as total,
               SUM(CASE WHEN address_type='PUBLIC' THEN 1 ELSE 0 END) as public_count,
               SUM(CASE WHEN apple_device_type IS NOT NULL THEN 1 ELSE 0 END) as apple_count,
               MAX(last_seen) as latest
        FROM ble_devices
    """).fetchone()
    return dict(row) if row else {}

if __name__ == "__main__":
    init_db()
    print(f"DB initialised at {config.DB_PATH}")
