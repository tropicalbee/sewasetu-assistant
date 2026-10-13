"""Admin HTTP adapters; URLs and endpoint names are stable."""
import os
from datetime import timedelta
from flask import request, session, redirect, url_for, render_template, flash, send_file, abort
from sevasetu import portal

def admin_login():
    if request.method == 'POST':
        if portal.ADMIN_PASSWORD and request.form.get('username') == portal.ADMIN_USERNAME and (request.form.get('password') == portal.ADMIN_PASSWORD):
            session.clear()
            session.permanent = True
            session['logged_in'] = True
            session['admin'] = True
            session['admin_user'] = portal.ADMIN_USERNAME
            return redirect(url_for('admin_dashboard'))
        flash('Invalid credentials.')
    return render_template('admin_login.html')

def admin_dashboard():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute('SELECT status, count(*) FROM applications GROUP BY status')
    by_status = cur.fetchall()
    cur.execute("SELECT count(*) FROM applications WHERE status = 'PENDING' AND submitted_at < %s", (portal.now_ist() - timedelta(days=portal.SLA_DAYS),))
    overdue = cur.fetchone()[0]
    cur.execute("SELECT block, count(*) FROM applications WHERE status = 'PENDING' GROUP BY block ORDER BY count(*) DESC")
    by_block = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('admin_dashboard.html', by_status=by_status, overdue=overdue, by_block=by_block, sla=portal.SLA_DAYS)

def admin_list():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    status = request.args.get('status', 'PENDING')
    mobile = request.args.get('mobile', '').strip()
    page = int(request.args.get('page', 1))
    conn = portal.get_db()
    cur = conn.cursor()
    if mobile:
        cur.execute('SELECT id, application_no, applicant_name, mobile, block, status, submitted_at FROM applications WHERE mobile = %s ORDER BY submitted_at ASC', (mobile,))
        status = 'mobile %s' % mobile
    else:
        cur.execute('SELECT id, application_no, applicant_name, mobile, block, status, submitted_at FROM applications WHERE status = %s ORDER BY submitted_at ASC LIMIT 50 OFFSET %s', (status, (page - 1) * 50))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('admin_list.html', rows=rows, status=status, page=page, mobile=mobile)

def admin_view(app_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute('SELECT application_no, applicant_name, mobile, dob, gender, marital_status, village, block, bank_account, ifsc, doc_path, status, submitted_at, decided_at, decided_by FROM applications WHERE id = %s', (app_id,))
    row = cur.fetchone()
    if not row:
        cur.close()
        conn.close()
        abort(404)
    cur.execute('SELECT at, action, actor, note FROM audit_log WHERE application_id = %s ORDER BY at ASC', (app_id,))
    audit = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('admin_view.html', a=row, app_id=app_id, audit=audit)

def _admin_decide(app_id, new_status, note):
    """Approve/reject a PENDING application, recording who decided and when."""
    if not session.get('admin'):
        abort(403)
    actor = session.get('admin_user', portal.ADMIN_USERNAME)
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute("UPDATE applications SET status = %s, decided_at = %s, decided_by = %s WHERE id = %s AND status = 'PENDING' RETURNING application_no", (new_status, portal.now_ist(), actor, app_id))
    row = cur.fetchone()
    if row:
        portal.write_audit(cur, app_id, new_status, 'admin:%s' % actor, note)
        conn.commit()
        flash('Application %s %s.' % (row[0], new_status.lower()))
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
    if not session.get('admin'):
        abort(403)
    from sevasetu.database.connection import transaction
    with transaction() as (_, cur):
        cur.execute('SELECT doc_path FROM applications WHERE id = %s', (app_id,))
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
