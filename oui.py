#!/usr/bin/env python3
import os, csv, logging
import config

_oui_table = {}
_loaded = False

def _load():
    global _oui_table, _loaded
    if _loaded:
        return
    _loaded = True
    path = config.OUI_CSV
    if not os.path.exists(path):
        return
    try:
        with open(path, newline='', encoding='utf-8', errors='replace') as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 3:
                    prefix = row[1].strip().upper().replace('-', ':')
                    name   = row[2].strip()
                    if len(prefix) == 8:  # XX:XX:XX
                        _oui_table[prefix] = name
    except Exception as e:
        logging.warning("OUI load failed: %s", e)

def lookup(mac_str):
    """Return manufacturer name for a MAC address (XX:XX:XX:XX:XX:XX), or None."""
    _load()
    prefix = mac_str[:8].upper()
    return _oui_table.get(prefix)
