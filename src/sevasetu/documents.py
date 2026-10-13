"""Owner-bound age-proof handoff and bounded file validation."""
import hashlib
import io
import os
import secrets
from datetime import datetime, timedelta
from sevasetu import portal
from sevasetu.auth import oauth
from sevasetu.database.connection import transaction
from sevasetu.errors import ServiceError as ToolError

def issue_document_ticket(mobile):
    ticket, document_id = (secrets.token_urlsafe(32), secrets.token_hex(16))
    expires = datetime.now() + timedelta(minutes=10)
    with transaction() as (_, cur):
        cur.execute('INSERT INTO mcp_documents (document_id, mobile, ticket_hash, ticket_expires_at, expires_at, created_at) VALUES (%s,%s,%s,%s,%s,%s)', (document_id, mobile, hashlib.sha256(ticket.encode()).hexdigest(), expires, datetime.now() + timedelta(hours=2), datetime.now()))
    return {'document_id': document_id, 'upload_url': oauth.ISSUER + '/agent-upload/' + ticket, 'expires_in': 600, 'instructions': 'Open the upload link yourself to attach age proof. Do not share OTPs or passwords with the assistant.'}

def document_path(cur, mobile, document_id):
    cur.execute('SELECT doc_path FROM mcp_documents WHERE document_id = %s AND mobile = %s AND expires_at > %s', (document_id, mobile, datetime.now()))
    row = cur.fetchone()
    if not row or not row[0] or (not os.path.isfile(row[0])):
        raise ToolError('invalid_document', 'Upload your age proof on the portal using a current upload link.')
    return row[0]

def save_proof(uploaded):
    """Store a bounded, format-checked proof under an opaque filename."""
    content = uploaded.read(5 * 1024 * 1024 + 1)
    if not content or len(content) > 5 * 1024 * 1024:
        raise ToolError('invalid_document', 'Choose a nonempty JPG, PNG or PDF up to 5 MB.')
    extension = (uploaded.filename or '').lower().rsplit('.', 1)[-1]
    signatures = {'pdf': b'%PDF-', 'png': b'\x89PNG\r\n\x1a\n', 'jpg': b'\xff\xd8\xff', 'jpeg': b'\xff\xd8\xff'}
    if extension not in signatures or not content.startswith(signatures[extension]):
        raise ToolError('invalid_document', 'Choose a valid JPG, PNG or PDF file.')
    try:
        if extension == 'pdf':
            from pypdf import PdfReader
            pdf = PdfReader(io.BytesIO(content), strict=True)
            if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 100:
                raise ValueError('Unreadable PDF')
            for page in pdf.pages:
                if float(page.mediabox.width) <= 0 or float(page.mediabox.height) <= 0:
                    raise ValueError('Invalid PDF page')
        else:
            from PIL import Image
            with Image.open(io.BytesIO(content)) as image:
                if image.format != ('PNG' if extension == 'png' else 'JPEG') or image.width * image.height > 25000000:
                    raise ValueError('Unsupported image')
                image.verify()
            with Image.open(io.BytesIO(content)) as image:
                image.load()
    except Exception:
        raise ToolError('invalid_document', 'Choose a readable, unencrypted JPG, PNG or PDF file.') from None
    os.makedirs(portal.UPLOAD_DIR, exist_ok=True)
    path = os.path.join(portal.UPLOAD_DIR, secrets.token_hex(16) + '.' + extension)
    with open(path, 'xb') as handle:
        handle.write(content)
    return path
