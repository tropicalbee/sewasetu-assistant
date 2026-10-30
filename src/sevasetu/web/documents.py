"""Documents HTTP adapters; URLs and endpoint names are stable."""
import hashlib
import math
from datetime import datetime
from flask import flash, request, render_template

EXPIRED = 'This link has expired. Ask your assistant for a new one.'
ATTACHED = 'Your document is attached. Go back to your assistant to check and submit your application.'
MISSING_FILE = 'Choose your age-proof document.'
READY = 'Send the age proof as multipart form field "document": JPG, PNG or PDF, up to 5 MB.'

def agent_upload(ticket):
    """Route A (browser form) and Route B (direct multipart POST); the ticket is the only credential."""
    from sevasetu.database.connection import transaction
    from sevasetu.documents import save_proof
    from sevasetu.errors import ServiceError as ToolError
    digest = hashlib.sha256(ticket.encode()).hexdigest()
    with transaction() as (_, cur):
        cur.execute('SELECT document_id, doc_path, ticket_expires_at FROM mcp_documents WHERE ticket_hash = %s AND ticket_expires_at > %s FOR UPDATE', (digest, datetime.now()))
        row = cur.fetchone()
        if not row or row[1]:
            # Single use: an expired or already used link accepts nothing.
            return upload_response('expired', 404)
        if request.method == 'POST':
            document = request.files.get('document')
            if not document or not document.filename:
                return upload_response('ready', 400, error=MISSING_FILE, expires_at=row[2])
            try:
                path = save_proof(document)
            except ToolError as exc:
                return upload_response('ready', 400, error=exc.message, expires_at=row[2])
            cur.execute('UPDATE mcp_documents SET doc_path = %s WHERE document_id = %s', (path, row[0]))
            return upload_response('done', 200)
    return upload_response('ready', 200, expires_at=row[2])

def upload_response(state, status, error=None, expires_at=None):
    """HTML for browsers; short plain text with the same message for other clients."""
    if request.accept_mimetypes.best_match(('text/plain', 'text/html')) == 'text/html':
        minutes = max(1, math.ceil((expires_at - datetime.now()).total_seconds() / 60)) if expires_at else 0
        return (render_template('agent_upload.html', state=state, error=error, minutes_left=minutes), status)
    text = {'expired': EXPIRED, 'done': ATTACHED}.get(state) or error or READY
    return (text + '\n', status, {'Content-Type': 'text/plain; charset=utf-8'})

def request_too_large(exc):
    """A body over MAX_CONTENT_LENGTH gets the validator's size message on both upload pages."""
    from sevasetu.documents import SIZE_MESSAGE
    if request.endpoint == 'upload':
        flash(SIZE_MESSAGE)
        return (render_template('upload.html'), 400)
    if request.endpoint != 'agent_upload':
        return exc
    # Nothing was read or stored, so the ticket stays usable.
    return upload_response('ready', 400, error=SIZE_MESSAGE)

def register_routes(app):
    app.add_url_rule('/agent-upload/<ticket>', endpoint='agent_upload', view_func=agent_upload, methods=['GET', 'POST'])
    app.register_error_handler(413, request_too_large)
