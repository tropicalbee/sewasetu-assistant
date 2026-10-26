"""Public HTTP adapters; URLs and endpoint names are stable."""
import requests
from flask import request, session, render_template, abort, jsonify
from sevasetu import portal
from sevasetu.auth.browser import current_officer

def index():
    return render_template('index.html', hours_left=portal.deadline_remaining(),
                           monthly_pension_rupees=portal.MONTHLY_PENSION_RUPEES)

def about():
    return render_template('about.html', monthly_pension_rupees=portal.MONTHLY_PENSION_RUPEES)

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
    # The simulator inbox shows every citizen's OTP. Only the active department
    # account may read it; block officers must not, or they could sign in as citizens.
    officer = current_officer()
    if not officer or not officer.is_department:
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
