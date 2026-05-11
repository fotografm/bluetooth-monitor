#!/usr/bin/env python3
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))

import subprocess
from flask import Flask, jsonify, render_template, abort, request, send_file
import config
from db_bluetooth import (get_db, get_devices, get_device, get_stats,
                           get_classic_devices, get_nearby, get_associations)

_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, template_folder='templates')
app.config['TEMPLATES_AUTO_RELOAD'] = True


@app.route('/raspi-style.css')
def serve_css():
    return send_file(os.path.join(_DIR, 'raspi-style.css'), mimetype='text/css')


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


@app.route('/api/nearby')
def api_nearby():
    minutes = int(request.args.get('minutes', 2))
    con = get_db()
    try:
        data = get_nearby(con, minutes=minutes)
    finally:
        con.close()
    return jsonify(data)


@app.route('/api/associations')
def api_associations():
    minutes = int(request.args.get('minutes', 5))
    con = get_db()
    try:
        data = get_associations(con, minutes=minutes)
    finally:
        con.close()
    return jsonify(data)


@app.route('/api/classic')
def api_classic():
    con = get_db()
    try:
        data = get_classic_devices(con)
    finally:
        con.close()
    return jsonify(data)


@app.route('/api/power/<action>', methods=['POST'])
def api_power(action):
    if action == 'shutdown':
        subprocess.Popen(['shutdown', '-h', 'now'])
        return jsonify({'ok': True, 'action': 'shutdown'})
    if action == 'reboot':
        subprocess.Popen(['reboot'])
        return jsonify({'ok': True, 'action': 'reboot'})
    abort(400)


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
