import os

DEPLOY_DIR   = "/home/user/bluetooth-monitor"
DB_PATH      = DEPLOY_DIR + "/db/bluetooth.db"
SNIFFER_PORT = "/dev/ttyACM0"
SNIFFER_BAUD = 1000000
OUI_CSV      = DEPLOY_DIR + "/data/oui.csv"

WEB_HOST = "0.0.0.0"
WEB_PORT = 80
