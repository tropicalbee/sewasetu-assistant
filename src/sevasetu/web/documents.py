"""Documents HTTP adapters; URLs and endpoint names are stable."""
import hashlib
from datetime import datetime
from flask import request, render_template, flash, abort

def agent_upload(ticket):
    from sevasetu.database.connection import transaction
    from sevasetu.documents import save_proof
    from sevasetu.errors import ServiceError as ToolError
    digest = hashlib.sha256(ticket.encode()).hexdigest()
    with transaction() as (_, cur):
        cur.execute('SELECT document_id, doc_path FROM mcp_documents WHERE ticket_hash = %s AND ticket_expires_at > %s FOR UPDATE', (digest, datetime.now()))
        row = cur.fetchone()
        if not row:
            abort(404)
        if row[1]:
            return render_template('agent_upload.html', uploaded=True)
        if request.method == 'POST':
            document = request.files.get('document')
            if not document or not document.filename:
                flash('Choose your age-proof document.')
                return (render_template('agent_upload.html', uploaded=False), 400)
            try:
                path = save_proof(document)
            except ToolError as exc:
                flash(exc.message)
                return (render_template('agent_upload.html', uploaded=False), 400)
            cur.execute('UPDATE mcp_documents SET doc_path = %s WHERE document_id = %s', (path, row[0]))
            return render_template('agent_upload.html', uploaded=True)
    return render_template('agent_upload.html', uploaded=False)

def register_routes(app):
    app.add_url_rule('/agent-upload/<ticket>', endpoint='agent_upload', view_func=agent_upload, methods=['GET', 'POST'])
