#!/usr/bin/env python3
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))

from flask import Flask, jsonify, render_template, abort, request
import config
from db_bluetooth import get_db, get_devices, get_device, get_stats

app = Flask(__name__, template_folder='templates')
app.config['TEMPLATES_AUTO_RELOAD'] = True


@app.route('/')
def index():
    return render_template('bt_devices.html')


@app.route('/device/<mac>')
def device_detail(mac):
    return render_template('bt_device.html', mac=mac)


@app.route('/api/devices')
def api_devices():
    limit  = min(int(request.args.get('limit', 500)), 2000)
    offset = int(request.args.get('offset', 0))
    sort   = request.args.get('sort', 'last_seen')
    order  = request.args.get('order', 'desc')
    con = get_db()
    try:
        data = get_devices(con, limit=limit, offset=offset, sort=sort, order=order)
    finally:
        con.close()
    return jsonify(data)


@app.route('/api/device/<mac>')
def api_device(mac):
    con = get_db()
    try:
        d = get_device(con, mac.upper())
    finally:
        con.close()
    if d is None:
        abort(404)
    return jsonify(d)


@app.route('/api/stats')
def api_stats():
    con = get_db()
    try:
        s = get_stats(con)
    finally:
        con.close()
    return jsonify(s)


if __name__ == '__main__':
    app.run(host=config.WEB_HOST, port=config.WEB_PORT, threaded=True)
