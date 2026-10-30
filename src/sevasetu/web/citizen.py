"""Citizen HTTP adapters; URLs and endpoint names are stable."""
import os
import io
import random
from flask import request, session, redirect, url_for, render_template, flash, send_file, abort
from fpdf import FPDF
from sevasetu import portal

def apply():
    if portal.window_closed():
        flash(WINDOW_CLOSED)
        return redirect(url_for('index'))
    if request.method == 'POST':
        mobile = request.form.get('mobile', '').strip()
        captcha = request.form.get('captcha', '')
        try:
            captcha_ok = int(captcha) == session.get('captcha_answer')
        except (ValueError, TypeError):
            captcha_ok = False
        if not captcha_ok:
            flash('Security check answer is incorrect. Please try again.')
            return render_template('apply.html', captcha_q=make_captcha())
        if not portal.valid_mobile(mobile):
            flash('Please enter a valid 10-digit mobile number.')
            return render_template('apply.html', captcha_q=make_captcha())
        challenge = issue_limited_otp(mobile, request.remote_addr)
        if challenge is None:
            # A second press must not lose the code already sent to this number. Any
            # other number is the next person on a kiosk, so the last session ends.
            same_number = session.get('apply_mobile') == mobile
            if not same_number:
                session.clear()
            flash(OTP_REFUSED)
            if same_number:
                return redirect(url_for('verify'))
            return (render_template('apply.html', captcha_q=make_captcha()), 429)
        session.clear()
        code, challenge_id = challenge
        portal.send_sms(mobile, 'Your Sewa Setu OTP is %s. Valid for 5 minutes.' % code)
        session.permanent = True
        session['apply_mobile'] = mobile
        session['apply_challenge_id'] = challenge_id
        return redirect(url_for('verify'))
    return render_template('apply.html', captcha_q=make_captcha())

def make_captcha():
    a, b = (random.randint(1, 9), random.randint(1, 9))
    session['captcha_answer'] = a + b
    return '%d + %d' % (a, b)

def verify():
    mobile = session.get('apply_mobile')
    if not mobile:
        return redirect(url_for('apply'))
    if request.method == 'POST':
        code = request.form.get('otp', '').strip()
        from sevasetu.auth.otp import consume_otp
        if consume_otp(mobile, code, session.get('apply_challenge_id')):
            # The OTP step is over; on a kiosk the next person must not see this number's messages.
            session.pop('apply_mobile', None)
            session.pop('apply_challenge_id', None)
            session['verified_mobile'] = mobile
            return redirect(url_for('form_step', step=1))
        flash('Invalid, expired or used OTP. After five attempts, request a new OTP.')
    return render_template('verify.html', mobile=mobile, sms_panel=simulated_sms.panel_for(mobile))

def form_step(step):
    if not session.get('verified_mobile'):
        flash('Session expired. Please verify your mobile number again.')
        return redirect(url_for('apply'))
    if step not in (1, 2, 3):
        abort(404)
    if request.method == 'POST':
        data = session.get('form_data', {})
        for k, v in request.form.items():
            data[k] = v
        session['form_data'] = data
        if step < 3:
            return redirect(url_for('form_step', step=step + 1))
        return redirect(url_for('upload'))
    return render_template('form_step%d.html' % step, data=session.get('form_data', {}), blocks=portal.BLOCKS)

def upload():
    if not session.get('verified_mobile'):
        flash('Session expired. Please verify your mobile number again.')
        return redirect(url_for('apply'))
    if request.method == 'POST':
        f = request.files.get('document')
        if f is None or f.filename == '':
            flash('Please choose a file to upload (JPG, PNG or PDF, up to 5 MB).')
            return render_template('upload.html')
        from sevasetu.documents import save_proof
        from sevasetu.errors import ServiceError as ToolError
        try:
            path = save_proof(f)
        except ToolError as exc:
            flash(exc.message)
            return (render_template('upload.html'), 400)
        session['doc_path'] = path
        return redirect(url_for('declaration'))
    return render_template('upload.html')

def declaration():
    if not session.get('verified_mobile'):
        flash('Session expired. Please verify your mobile number again.')
        return redirect(url_for('apply'))
    if portal.window_closed():
        flash(WINDOW_CLOSED)
        return redirect(url_for('index'))
    if request.method == 'POST':
        return handle_submission()
    data = session.get('form_data', {})
    errors, _ = portal.validate_application(data, session.get('doc_path', ''))
    return render_template('declaration.html', data=data, errors=errors, doc_name=os.path.basename(session.get('doc_path', '') or ''))

def handle_submission():
    mobile = session.get('verified_mobile')
    data = session.get('form_data', {})
    errors, cleaned = portal.validate_application(data, session.get('doc_path', ''))
    if errors:
        flash('Please correct the following before submitting: ' + '; '.join(errors) + '.')
        return redirect(url_for('form_step', step=1))
    if request.form.get('declaration') != 'yes':
        flash('Please agree to the declaration before submitting.')
        return redirect(url_for('declaration'))
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (mobile,))
    existing = portal.active_application(cur, mobile)
    if existing:
        cur.close()
        conn.close()
        flash('Application %s (%s) already exists for this mobile number. A pending application can be withdrawn from the status portal if you need to apply afresh.' % (existing[1], existing[2]))
        return redirect(url_for('index'))
    if portal.active_beneficiary(cur, cleaned):
        conn.rollback()
        cur.close()
        conn.close()
        flash(portal.BENEFICIARY_EXISTS[0].upper() + portal.BENEFICIARY_EXISTS[1:] + '.')
        return redirect(url_for('index'))
    new_id, app_no = portal.create_application(cur, mobile, cleaned)
    conn.commit()
    cur.close()
    conn.close()
    session.pop('form_data', None)
    session.pop('doc_path', None)
    session.pop('verified_mobile', None)
    session['logged_in'] = True
    session['portal_mobile'] = mobile
    session['mobile_verified'] = mobile
    portal.send_sms(mobile, portal.APPLICATION_RECEIVED_SMS % app_no)
    return render_template('confirmation.html', app_no=app_no, app_id=new_id)

def generate_acknowledgment(cur, app_id):
    cur.execute('SELECT application_no, applicant_name, mobile, dob, village, block, bank_account, ifsc, submitted_at, status FROM applications WHERE id = %s', (app_id,))
    row = cur.fetchone()
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font('Helvetica', 'B', 14)
    pdf.cell(0, 10, 'GOVERNMENT OF PURVANCHAL', ln=1, align='C')
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 8, 'Department of Social Welfare', ln=1, align='C')
    pdf.cell(0, 8, 'Old Age Pension Scheme - Acknowledgment', ln=1, align='C')
    pdf.ln(4)
    pdf.line(10, 12, 200, 12)
    pdf.line(10, 282, 200, 282)
    labels = ['Application No', 'Applicant Name', 'Mobile', 'Date of Birth', 'Village', 'Block', 'Bank Account', 'IFSC', 'Submitted At', 'Status']
    pdf.set_font('Helvetica', '', 10)
    for label, val in zip(labels, row):
        try:
            pdf.cell(60, 8, label, border=1)
            pdf.cell(0, 8, str(val), border=1, ln=1)
        except Exception:
            pdf.cell(0, 8, '?', border=1, ln=1)
    pdf.ln(6)
    pdf.set_font('Helvetica', 'I', 9)
    pdf.multi_cell(0, 5, 'This is a computer generated acknowledgment. Processing SLA as per the Purvanchal Right to Public Services Act applies.')
    return bytes(pdf.output())

def status_login():
    if request.method == 'POST':
        mobile = request.form.get('mobile', '').strip()
        password = request.form.get('password', '')
        if status_login_blocked(mobile, request.remote_addr):
            flash('Too many wrong attempts for this number. Try again in 15 minutes.')
            return (render_template('status_login.html'), 429)
        row = None
        if portal.valid_mobile(mobile):
            conn = portal.get_db()
            cur = conn.cursor()
            cur.execute('SELECT password_hash FROM portal_users WHERE mobile = %s', (mobile,))
            row = cur.fetchone()
            cur.close()
            conn.close()
        if row and row[0] == portal.hash_password(password):
            challenge = issue_limited_otp(mobile, request.remote_addr)
            if challenge is None:
                same_number = session.get('pending_status_mobile') == mobile
                if not same_number:
                    session.clear()
                flash(OTP_REFUSED)
                if same_number:
                    return redirect(url_for('status_verify'))
                return (render_template('status_login.html'), 429)
            session.clear()
            session.permanent = True
            code, challenge_id = challenge
            portal.send_sms(mobile, 'Your Sewa Setu OTP is %s. Valid for 5 minutes.' % code)
            session['pending_status_mobile'] = mobile
            session['pending_status_challenge_id'] = challenge_id
            return redirect(url_for('status_verify'))
        record_status_failure(mobile, request.remote_addr)
        flash('Mobile number or password is incorrect. The password is your date of birth as DDMMYYYY.')
    return render_template('status_login.html')

def status_verify():
    mobile = session.get('pending_status_mobile')
    if not mobile:
        return redirect(url_for('status_login'))
    if request.method == 'POST':
        from sevasetu.auth.otp import consume_otp
        if consume_otp(mobile, request.form.get('otp', '').strip(), session.get('pending_status_challenge_id')):
            session.clear()
            session.permanent = True
            session.update(logged_in=True, portal_mobile=mobile, mobile_verified=mobile)
            from sevasetu.database.connection import transaction
            with transaction() as (_, cur):
                cur.execute('SELECT id FROM applications WHERE mobile = %s ORDER BY submitted_at DESC, id DESC LIMIT 1', (mobile,))
                row = cur.fetchone()
            if row:
                return redirect(url_for('view_application', app_id=row[0]))
            flash('No application found for this mobile number.')
            return redirect(url_for('status_login'))
        flash('Invalid, expired or used OTP. After five attempts, request a new OTP.')
    return render_template('verify.html', mobile=mobile, sms_panel=simulated_sms.panel_for(mobile))

def view_application(app_id):
    if not citizen_session_verified():
        flash('Please login to view application status.')
        return redirect(url_for('status_login'))
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute('SELECT application_no, applicant_name, mobile, dob, village, block, bank_account, ifsc, status, submitted_at, decided_at FROM applications WHERE id = %s AND mobile = %s', (app_id, session.get('portal_mobile')))
    row = cur.fetchone()
    reason = None
    if row:
        cur.execute("SELECT note FROM audit_log WHERE application_id = %s AND action IN ('APPROVED', 'REJECTED', 'DEEMED_APPROVED') ORDER BY id DESC LIMIT 1", (app_id,))
        decision = cur.fetchone()
        reason = decision[0] if decision else None
    cur.close()
    conn.close()
    if not row:
        abort(404)
    return render_template('application.html', a=row, app_id=app_id, reason=reason, can_reapply=not portal.window_closed())

def withdraw_application(app_id):
    """Applicant withdraws their own PENDING application so they can apply afresh."""
    if not citizen_session_verified():
        flash('Please login to manage your application.')
        return redirect(url_for('status_login'))
    mobile = session['portal_mobile']
    conn = portal.get_db()
    cur = conn.cursor()
    cur.execute("UPDATE applications SET status = 'WITHDRAWN', decided_at = %s, decided_by = 'APPLICANT' WHERE id = %s AND mobile = %s AND status = 'PENDING' RETURNING application_no", (portal.now_ist(), app_id, mobile))
    row = cur.fetchone()
    if row:
        portal.write_audit(cur, app_id, 'WITHDRAW', 'applicant:%s' % mobile)
        conn.commit()
        follow_up = 'The application window has closed.' if portal.window_closed() else 'You may submit a new application.'
        flash('Application %s has been withdrawn. %s' % (row[0], follow_up))
    else:
        flash('Only a pending application can be withdrawn.')
    cur.close()
    conn.close()
    return redirect(url_for('view_application', app_id=app_id))

def ack_pdf(app_id):
    if session.get('admin'):
        officer = current_officer()
        if not officer:
            abort(403)
        with transaction() as (_, cur):
            cur.execute('SELECT 1 FROM applications WHERE id = %s AND block IN %s', (app_id, officer.blocks))
            if not cur.fetchone():
                abort(404)
    else:
        if not citizen_session_verified():
            abort(403)
        conn0 = portal.get_db()
        c0 = conn0.cursor()
        c0.execute('SELECT 1 FROM applications WHERE id = %s AND mobile = %s', (app_id, session.get('portal_mobile')))
        owned = c0.fetchone()
        c0.close()
        conn0.close()
        if not owned:
            abort(403)
    path = os.path.join(portal.UPLOAD_DIR, 'ack', '%d.pdf' % app_id)
    if not os.path.exists(path):
        conn = portal.get_db()
        cur = conn.cursor()
        cur.execute('SELECT id FROM applications WHERE id = %s', (app_id,))
        if not cur.fetchone():
            cur.close()
            conn.close()
            abort(404)
        data = generate_acknowledgment(cur, app_id)
        cur.close()
        conn.close()
        return send_file(io.BytesIO(data), mimetype='application/pdf')
    return send_file(path, mimetype='application/pdf')

def reset_password():
    if request.method == 'POST':
        mobile = request.form.get('mobile', '')
        if portal.valid_mobile(mobile) and reset_allowed(mobile, request.remote_addr):
            conn = portal.get_db()
            cur = conn.cursor()
            cur.execute('SELECT mobile FROM portal_users WHERE mobile = %s', (mobile,))
            row = cur.fetchone()
            if row:
                cur.execute('SELECT dob FROM applications WHERE mobile = %s LIMIT 1', (mobile,))
                r2 = cur.fetchone()
                if r2 and r2[0]:
                    newpass = r2[0].strftime('%d%m%Y')
                    cur.execute('UPDATE portal_users SET password_hash = %s WHERE mobile = %s', (portal.hash_password(newpass), row[0]))
                    conn.commit()
                    portal.send_sms(row[0], 'Sewa Setu: your password has been reset to your date of birth (DDMMYYYY).')
            cur.close()
            conn.close()
        flash('If the mobile number exists, the password has been reset and sent by SMS.')
    return render_template('reset.html')

def register_routes(app):
    app.add_url_rule('/apply', endpoint='apply', view_func=apply, methods=['GET', 'POST'])
    app.add_url_rule('/verify', endpoint='verify', view_func=verify, methods=['GET', 'POST'])
    app.add_url_rule('/form/<int:step>', endpoint='form_step', view_func=form_step, methods=['GET', 'POST'])
    app.add_url_rule('/upload', endpoint='upload', view_func=upload, methods=['GET', 'POST'])
    app.add_url_rule('/declaration', endpoint='declaration', view_func=declaration, methods=['GET', 'POST'])
    app.add_url_rule('/status', endpoint='status_login', view_func=status_login, methods=['GET', 'POST'])
    app.add_url_rule('/status/verify', endpoint='status_verify', view_func=status_verify, methods=['GET', 'POST'])
    app.add_url_rule('/application/<int:app_id>', endpoint='view_application', view_func=view_application)
    app.add_url_rule('/application/<int:app_id>/withdraw', endpoint='withdraw_application', view_func=withdraw_application, methods=['POST'])
    app.add_url_rule('/ack/<int:app_id>.pdf', endpoint='ack_pdf', view_func=ack_pdf)
    app.add_url_rule('/status/reset', endpoint='reset_password', view_func=reset_password, methods=['GET', 'POST'])


from sevasetu.auth import simulated_sms
from sevasetu.auth.browser import citizen_session_verified, current_officer
from sevasetu.auth.limits import issue_limited_otp, record_status_failure, reset_allowed, status_login_blocked

OTP_REFUSED = ('Wait one minute before requesting another OTP. If this keeps happening, '
               'this device has requested too many OTPs; try again later.')
WINDOW_CLOSED = 'The application window for this scheme has closed.'
from sevasetu.database.connection import transaction
