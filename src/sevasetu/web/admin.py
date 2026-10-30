"""Admin HTTP adapters; URLs and endpoint names are stable."""
import os
from datetime import timedelta
from flask import request, session, redirect, url_for, render_template, flash, send_file, abort
from sevasetu import portal
from sevasetu.auth import officers
from sevasetu.auth.browser import current_officer


def admin_login():
    if request.method == 'POST':
        officer = officers.authenticate(request.form.get('username', ''), request.form.get('password', ''), request.remote_addr)
        if officer:
            session.clear()
            session.permanent = True
            session['logged_in'] = True
            session['admin'] = True
            session['admin_user'] = officer.username
            return redirect(url_for('admin_dashboard'))
        flash('Invalid credentials, or too many failed attempts. Try again in 15 minutes.')
    return render_template('admin_login.html')

def admin_dashboard():
    officer = current_officer()
    if not officer:
        return redirect(url_for('admin_login'))
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute('SELECT status, count(*) FROM applications WHERE block IN %s GROUP BY status', (officer.blocks,))
    by_status = cur.fetchall()
    cur.execute("SELECT count(*) FROM applications WHERE status = 'PENDING' AND block IN %s AND submitted_at < %s", (officer.blocks, portal.now_ist() - timedelta(days=portal.SLA_DAYS)))
    overdue = cur.fetchone()[0]
    cur.execute("SELECT block, count(*) FROM applications WHERE status = 'PENDING' AND block IN %s GROUP BY block ORDER BY count(*) DESC", (officer.blocks,))
    by_block = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('admin_dashboard.html', by_status=by_status, overdue=overdue, by_block=by_block, sla=portal.SLA_DAYS, officer=officer)

def admin_list():
    officer = current_officer()
    if not officer:
        return redirect(url_for('admin_login'))
    status = request.args.get('status', 'PENDING')
    mobile = request.args.get('mobile', '').strip()
    try:
        page = max(1, int(request.args.get('page', 1)))
    except ValueError:
        page = 1
    conn = portal.get_db()
    cur = conn.cursor()
    if mobile:
        cur.execute('SELECT id, application_no, applicant_name, mobile, block, status, submitted_at FROM applications WHERE mobile = %s AND block IN %s ORDER BY submitted_at ASC', (mobile, officer.blocks))
        status = 'mobile %s' % mobile
    else:
        cur.execute('SELECT id, application_no, applicant_name, mobile, block, status, submitted_at FROM applications WHERE status = %s AND block IN %s ORDER BY submitted_at ASC LIMIT 50 OFFSET %s', (status, officer.blocks, (page - 1) * 50))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('admin_list.html', rows=rows, status=status, page=page, mobile=mobile)

def admin_view(app_id):
    officer = current_officer()
    if not officer:
        return redirect(url_for('admin_login'))
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute('SELECT application_no, applicant_name, mobile, dob, gender, marital_status, village, block, bank_account, ifsc, doc_path, status, submitted_at, decided_at, decided_by FROM applications WHERE id = %s AND block IN %s', (app_id, officer.blocks))
    row = cur.fetchone()
    if not row:
        cur.close()
        conn.close()
        abort(404)
    cur.execute('SELECT at, action, actor, note FROM audit_log WHERE application_id = %s ORDER BY at ASC', (app_id,))
    audit = cur.fetchall()
    checks = portal.rule_checks(cur, {'id': app_id, 'dob': row[3], 'mobile': row[2], 'bank_account': row[8],
                                      'has_age_proof': bool(row[10]), 'status': row[11], 'submitted_at': row[12]},
                                officer.blocks)
    cur.close()
    conn.close()
    can_decide = portal.can_decide(row[11], row[12])
    due = portal.decision_due(row[12])
    return render_template('admin_view.html', a=row, app_id=app_id, audit=audit, can_decide=can_decide,
                           due=portal.format_due(due) if due else None, sla=portal.SLA_DAYS, checks=checks)

def _admin_decide(app_id, new_status, note):
    """Approve/reject a PENDING application, recording who decided and when."""
    officer = current_officer()
    if not officer:
        abort(403)
    note = (note or '').strip()
    if not note or len(note) > 500 or '\x00' in note:
        flash('Record a reason of 1 to 500 characters for this decision.')
        return redirect(url_for('admin_view', app_id=app_id))
    actor = officer.username
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute("UPDATE applications SET status = %s, decided_at = %s, decided_by = %s WHERE id = %s AND block IN %s AND status = 'PENDING' AND (submitted_at IS NULL OR submitted_at >= %s) RETURNING application_no", (new_status, portal.now_ist(), actor, app_id, officer.blocks, portal.decision_cutoff()))
    row = cur.fetchone()
    if row:
        portal.write_audit(cur, app_id, new_status, 'admin:%s' % actor, note)
        conn.commit()
        flash('Application %s %s.' % (row[0], new_status.lower()))
    else:
        cur.execute('SELECT status FROM applications WHERE id = %s AND block IN %s', (app_id, officer.blocks))
        existing = cur.fetchone()
        if existing and existing[0] == 'PENDING':
            flash('This application passed the %d-day decision limit and stands approved by law.' % portal.SLA_DAYS)
        else:
            flash('Only a pending application can be decided.')
    cur.close()
    conn.close()
    return redirect(url_for('admin_view', app_id=app_id))

def admin_approve(app_id):
    return _admin_decide(app_id, 'APPROVED', request.form.get('note', ''))

def admin_reject(app_id):
    return _admin_decide(app_id, 'REJECTED', request.form.get('note', ''))

def admin_age_proof(app_id):
    officer = current_officer()
    if not officer:
        abort(403)
    from sevasetu.database.connection import transaction
    with transaction() as (_, cur):
        cur.execute('SELECT doc_path FROM applications WHERE id = %s AND block IN %s', (app_id, officer.blocks))
        row = cur.fetchone()
    if not row or not row[0]:
        abort(404)
    root = os.path.realpath(portal.UPLOAD_DIR)
    path = os.path.realpath(row[0])
    try:
        contained = os.path.commonpath((root, path)) == root
    except ValueError:
        contained = False
    if not contained or not os.path.isfile(path):
        abort(404)
    return send_file(path, as_attachment=True, download_name='age-proof' + os.path.splitext(path)[1])

def register_routes(app):
    app.add_url_rule('/admin', endpoint='admin_login', view_func=admin_login, methods=['GET', 'POST'])
    app.add_url_rule('/admin/dashboard', endpoint='admin_dashboard', view_func=admin_dashboard)
    app.add_url_rule('/admin/applications', endpoint='admin_list', view_func=admin_list)
    app.add_url_rule('/admin/application/<int:app_id>', endpoint='admin_view', view_func=admin_view)
    app.add_url_rule('/admin/approve/<int:app_id>', endpoint='admin_approve', view_func=admin_approve, methods=['POST'])
    app.add_url_rule('/admin/reject/<int:app_id>', endpoint='admin_reject', view_func=admin_reject, methods=['POST'])
    app.add_url_rule('/admin/application/<int:app_id>/proof', endpoint='admin_age_proof', view_func=admin_age_proof, methods=['GET'])
