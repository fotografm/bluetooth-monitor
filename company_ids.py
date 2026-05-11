# Bluetooth SIG assigned company identifiers (common subset)
# Full list: https://www.bluetooth.com/specifications/assigned-numbers/

COMPANY_IDS = {
    0x0000: "Ericsson Technology Licensing",
    0x0001: "Nokia Mobile Phones",
    0x0002: "Intel Corp.",
    0x0003: "IBM Corp.",
    0x0004: "Toshiba Corp.",
    0x0006: "Microsoft",
    0x000F: "Broadcom Corporation",
    0x0010: "Marvell Technology Group",
    0x0017: "Texas Instruments",
    0x001D: "Atheros Communications",
    0x001F: "Seiko Epson Corporation",
    0x0030: "ST Microelectronics",
    0x003C: "Marvell Semiconductor",
    0x0046: "GN Netcom",
    0x004C: "Apple, Inc.",
    0x0057: "TCT Mobile Limited",
    0x0059: "Nordic Semiconductor ASA",
    0x0075: "Samsung Electronics",
    0x0087: "Garmin International",
    0x00C0: "Sony Ericsson Mobile",
    0x00D2: "Renesas Technology Corp.",
    0x00D7: "Motorola Mobility",
    0x00E0: "Google",
    0x0105: "Plantronics",
    0x010F: "Bose Corporation",
    0x012D: "Harman International",
    0x0138: "HTC Corporation",
    0x0148: "Facebook Inc.",
    0x0157: "Qualcomm Technologies International",
    0x0171: "Google Inc.",
    0x01A7: "Polar Electro OY",
    0x01D7: "Huawei Technologies Co. Ltd.",
    0x01FF: "Xiaomi Inc.",
    0x021A: "Suunto Oy",
    0x0234: "GN Audio A/S (Jabra)",
    0x0256: "Fitbit Inc.",
    0x0271: "Alphabet Inc.",
    0x02FF: "OPPO Electronics Corp.",
    0x033F: "Tile Inc.",
    0x038F: "Fitbit Inc.",
    0x03DA: "Garmin International Inc.",
    0x04C7: "SALTO Systems S.L.",
    0x0499: "Ruuvi Innovations",
    0x04C7: "Kontakt Micro-Location",
    0x0560: "GN Audio A/S",
    0x05A7: "Sonos Inc.",
    0x05D3: "Lenovo",
    0x0822: "Sony Corporation",
    0x089A: "SONY HOME ENTERTAINMENT",
    0x08FE: "Beats Electronics LLC",
}

APPLE_CONTINUITY = {
    0x01: "iBeacon",
    0x05: "AirDrop",
    0x07: "AirPods / AirPods Pro",
    0x08: "Hey Siri",
    0x09: "AirPlay Target",
    0x0A: "AirPlay Source",
    0x0B: "Magic Switch",
    0x0C: "Handoff",
    0x0D: "Tethering Target",
    0x0E: "Tethering Source",
    0x0F: "Nearby Action",
    0x10: "Nearby Info",
}

KNOWN_SERVICE_UUIDS = {
    "1800": "Generic Access",
    "1801": "Generic Attribute",
    "180A": "Device Information",
    "180D": "Heart Rate",
    "180F": "Battery Service",
    "1812": "HID over GATT",
    "181C": "User Data",
    "FE9F": "Google (Nearby)",
    "FE95": "Xiaomi",
    "FEA0": "Google Eddystone",
    "FEAA": "Google Eddystone",
    "FD6F": "COVID-19 Exposure Notification",
    "FD77": "DEXCOM Inc",
    "FFF0": "Various (custom)",
    "FFE0": "Various (custom HM-10)",
}

def lookup_company(company_id):
    return COMPANY_IDS.get(company_id)

def lookup_apple_type(data_bytes):
    if not data_bytes:
        return None
    return APPLE_CONTINUITY.get(data_bytes[0])

def describe_service_uuid(uuid_str):
    return KNOWN_SERVICE_UUIDS.get(uuid_str.upper(), uuid_str)
