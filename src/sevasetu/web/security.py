"""Security HTTP adapters; URLs and endpoint names are stable."""
import secrets
from flask import request, session, redirect, url_for, abort

def csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_urlsafe(32)
    return session['csrf_token']

def security_template_context():
    return {'csrf_token': csrf_token}

def protect_browser_actions():
    # Ticket upload (D4) is exempt: the link's single-use ticket is the credential
    # and the handler uses no cookie or session authority.
    if request.endpoint == 'agent_upload':
        return
    if request.method == 'POST' and request.path not in ('/oauth/token', '/oauth/register', '/oauth/revoke'):
        expected = session.get('csrf_token', '')
        supplied = request.form.get('csrf_token', '')
        if not expected or not secrets.compare_digest(expected.encode(), supplied.encode()):
            abort(400, description='Security token expired. Reload this page and try again.')

def private_browser_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    if request.path.startswith(('/oauth/', '/agent-upload/', '/admin', '/status', '/application', '/ack', '/__gateway', '/verify',
                                '/apply', '/form', '/upload', '/declaration')):
        response.headers['Cache-Control'] = 'no-store'
    return response

def logout():
    session.clear()
    return redirect(url_for('index'))

def register_routes(app):
    app.context_processor(security_template_context)
    app.before_request(protect_browser_actions)
    app.after_request(private_browser_headers)
    app.add_url_rule('/logout', endpoint='logout', view_func=logout, methods=['POST'])
