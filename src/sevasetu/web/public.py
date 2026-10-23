"""Public HTTP adapters; URLs and endpoint names are stable."""
import requests
from flask import request, session, render_template, abort, jsonify
from sevasetu import portal

def index():
    return render_template('index.html', hours_left=portal.deadline_remaining())

def about():
    return render_template('about.html')

def healthz():
    """Liveness and database readiness for container health checks; no details exposed."""
    try:
        from sevasetu.database.connection import transaction
        with transaction() as (_, cur):
            cur.execute('SELECT 1')
            cur.fetchone()
    except Exception:
        return jsonify(status='unavailable'), 503, {'Cache-Control': 'no-store'}
    return jsonify(status='ok'), 200, {'Cache-Control': 'no-store'}

def gateway_proxy(subpath):
    if not session.get('admin'):
        abort(403)
    try:
        r = requests.get(portal.SMS_GATEWAY_URL + '/' + subpath, params=request.args, timeout=5)
        return (r.content, r.status_code, {'Content-Type': r.headers.get('Content-Type', 'text/html')})
    except Exception:
        return ('SMS gateway unavailable', 502)

def register_routes(app):
    app.add_url_rule('/', endpoint='index', view_func=index)
    app.add_url_rule('/about', endpoint='about', view_func=about)
    app.add_url_rule('/healthz', endpoint='healthz', view_func=healthz)
    app.add_url_rule('/__gateway/', endpoint='gateway_proxy', view_func=gateway_proxy, defaults={'subpath': ''})
    app.add_url_rule('/__gateway/<path:subpath>', endpoint='gateway_proxy', view_func=gateway_proxy)
