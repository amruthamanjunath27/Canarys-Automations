# Copyright (c) 2024 GradientM IT Consulting & Services Pvt Ltd
# All rights reserved.

from flask import Flask, render_template, request, jsonify, send_file, redirect, url_for, flash, session
import os
import pandas as pd
import io
from datetime import datetime
from werkzeug.utils import secure_filename
from functools import wraps
from db_azure import init_db, insert_candidate, fetch_all_candidates, check_resume_uploaded, insert_uploaded_resume, get_existing_resume, update_hr_dashboard, insert_daily_task, get_hr_stats, get_daily_tasks, get_weekly_hr_stats, get_hr_detailed_data, update_candidate_details
from resume_parser import parse_resume
try:
    from enhanced_azure_resume_parser import parse_resume_enhanced
    ENHANCED_PARSER_AVAILABLE = True
except Exception as e:
    print(f"Warning: Enhanced parser not available: {e}")
    ENHANCED_PARSER_AVAILABLE = False
    def parse_resume_enhanced(file_bytes, filename):
        return "Unknown", "unknown@example.com", "N/A", "N/A", 0, "Unknown", {'method': 'fallback'}
from azure_storage import azure_storage
try:
    from chat import ATSChatEngine
    chat_engine = ATSChatEngine()
    CHAT_AVAILABLE = True
except Exception as e:
    print(f"Warning: Chat engine not available: {e}")
    CHAT_AVAILABLE = False
    chat_engine = None
from user_management import user_manager
from enhanced_resume_filter import validate_resume_data, get_validation_summary
from jd_service import (
    init_jd_db, create_jd, get_all_jds, get_jd, delete_jd, update_jd,
    get_candidates_for_jd, get_mapping_for_candidate, get_all_mappings,
    tag_candidate_to_best_jd
)
from resume_parser import (
    extract_text_from_pdf, extract_text_from_html, extract_text_from_image,
    extract_text_with_ocr
)
# Hoisted from /api/ingest_emails — wsgi.py loads this sub-app with
# ats2026/ on sys.path only during initial import, then removes it. Lazy
# imports inside route handlers fail at request time with ModuleNotFoundError;
# importing here caches the module in sys.modules for the life of the process.
try:
    from email_ingestion import process_email_resumes  # noqa: F401
except Exception as _e:
    print(f"Warning: email_ingestion import failed: {_e}")
try:
    from graph_email_ingestion import process_email_resumes_graph  # noqa: F401
except Exception as _e:
    print(f"Warning: graph_email_ingestion import failed: {_e}")
import io as _io
import json

app = Flask(__name__)
app.secret_key = 'your-secret-key-here'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

# Idempotent: create all blob containers, tables, and placeholder blobs that
# the ATS relies on. Safe to re-run; skips anything that already exists.
try:
    from bootstrap_storage import bootstrap as _bootstrap_storage
    _bootstrap_storage()
except Exception as _boot_err:
    print(f"[bootstrap_storage] warning: {_boot_err}")

init_db()
init_jd_db()

# ===== Password reset (itsdangerous + SMTP) =====
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

RESET_SALT = "ats-password-reset"
_reset_serializer = URLSafeTimedSerializer(app.secret_key, salt=RESET_SALT)
RESET_TOKEN_MAX_AGE = 15 * 60  # 15 minutes


def _send_email(to_email, subject, html_body):
    host = os.getenv("EMAIL_HOST", "smtp.office365.com")
    port = int(os.getenv("EMAIL_PORT", "587"))
    user = os.getenv("EMAIL_USER")
    password = os.getenv("EMAIL_PASSWORD")
    sender = os.getenv("EMAIL_FROM", user)
    if not user or not password:
        print("[Email] SMTP not configured")
        return False
    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From'] = sender
        msg['To'] = to_email
        msg.attach(MIMEText(html_body, 'html'))
        with smtplib.SMTP(host, port) as server:
            server.starttls()
            server.login(user, password)
            server.sendmail(sender, [to_email], msg.as_string())
        return True
    except Exception as e:
        print(f"[Email] send failed: {e}")
        return False


def _extract_resume_text(file_bytes, filename):
    """Best-effort plain-text extraction from a resume file."""
    text = ""
    fn = filename.lower()
    try:
        if fn.endswith('.pdf'):
            text = extract_text_from_pdf(file_bytes) or ""
            if not text or len(text) < 50:
                text = extract_text_with_ocr(file_bytes) or ""
        elif fn.endswith(('.html', '.htm')):
            text = extract_text_from_html(file_bytes) or ""
        elif fn.endswith(('.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp')):
            text = extract_text_from_image(file_bytes) or ""
        elif fn.endswith('.txt'):
            text = file_bytes.decode('utf-8', errors='ignore')
        elif fn.endswith('.docx'):
            try:
                from docx import Document
                doc = Document(_io.BytesIO(file_bytes))
                text = '\n'.join(p.text for p in doc.paragraphs)
            except Exception:
                pass
    except Exception as e:
        print(f"[Resume Text Extract] {e}")
    return text

# Simple user credentials (in production, use proper authentication)
ADMIN_USERS = {
    os.getenv('SUPER_ADMIN_USERNAME', 'admin'): os.getenv('SUPER_ADMIN_PASSWORD', 'admin123')
}

HR_USERS = {
    'hr1': 'hr123',
    'hr2': 'hr123'
}

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


def role_required(*roles):
    """Restrict route to a set of roles. Use 'super_admin' / 'recruiter'."""
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if 'user' not in session:
                return redirect(url_for('login'))
            if session.get('role') not in roles:
                flash('Access denied. You do not have permission to view that page.', 'error')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return wrapped
    return decorator


@app.context_processor
def inject_role():
    return {
        'current_role': session.get('role'),
        'is_super_admin': session.get('role') == 'super_admin',
        'is_recruiter': session.get('role') == 'recruiter'
    }

@app.route('/login')
def login():
    return render_template('login.html')

@app.route('/register')
def register():
    return render_template('register.html')

@app.route('/register', methods=['POST'])
def register_post():
    full_name = request.form.get('full_name')
    email = request.form.get('email')
    username = request.form.get('username')
    password = request.form.get('password')
    confirm_password = request.form.get('confirm_password')
    
    if password != confirm_password:
        flash('Passwords do not match', 'error')
        return redirect(url_for('register'))
    
    success, message = user_manager.register_user(username, email, password, full_name)
    flash(message, 'success' if success else 'error')
    
    if success:
        return redirect(url_for('login'))
    return redirect(url_for('register'))

@app.route('/login', methods=['POST'])
def login_post():
    username = request.form.get('username')
    password = request.form.get('password')
    
    # Super Admin
    if username in ADMIN_USERS and ADMIN_USERS[username] == password:
        session['user'] = username
        session['is_admin'] = True
        session['user_type'] = 'admin'
        session['role'] = 'super_admin'
        return redirect(url_for('admin_dashboard'))

    # Recruiter (built-in HR users)
    if username in HR_USERS and HR_USERS[username] == password:
        session['user'] = username
        session['is_admin'] = False
        session['user_type'] = 'hr'
        session['role'] = 'recruiter'
        return redirect(url_for('index'))

    # Registered users (recruiters)
    success, user = user_manager.authenticate_user(username, password)
    if success:
        role = user.get('role') or 'recruiter'
        session['user'] = user['username']
        session['full_name'] = user['full_name']
        session['is_admin'] = (role == 'super_admin')
        session['user_type'] = 'user'
        session['role'] = role
        if role == 'super_admin':
            return redirect(url_for('admin_dashboard'))
        if role == 'hiring_manager':
            return redirect(url_for('reports'))
        return redirect(url_for('index'))
    
    flash('Invalid credentials or account not approved', 'error')
    return redirect(url_for('login'))

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'GET':
        return render_template('forgot_password.html')

    email = (request.form.get('email') or '').strip().lower()
    if not email:
        flash('Please enter your email address', 'error')
        return redirect(url_for('forgot_password'))

    user = user_manager.get_user_by_email(email)
    if not user:
        flash('No account found with that email.', 'error')
        return redirect(url_for('forgot_password'))

    # Email sending disabled for now — go straight to reset page via token
    token = _reset_serializer.dumps(email)
    return redirect(url_for('reset_password', token=token))


@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    try:
        email = _reset_serializer.loads(token, max_age=RESET_TOKEN_MAX_AGE)
    except SignatureExpired:
        flash('Reset link has expired. Please request a new one.', 'error')
        return redirect(url_for('forgot_password'))
    except BadSignature:
        flash('Invalid reset link.', 'error')
        return redirect(url_for('forgot_password'))

    if request.method == 'GET':
        return render_template('reset_password.html', token=token, email=email)

    password = request.form.get('password') or ''
    confirm = request.form.get('confirm_password') or ''
    if len(password) < 6:
        flash('Password must be at least 6 characters.', 'error')
        return redirect(url_for('reset_password', token=token))
    if password != confirm:
        flash('Passwords do not match.', 'error')
        return redirect(url_for('reset_password', token=token))

    if user_manager.update_password(email, password):
        flash('Password updated. You can now sign in.', 'success')
        return redirect(url_for('login'))
    flash('Could not update password. Please try again.', 'error')
    return redirect(url_for('forgot_password'))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    # Redirect admin users to admin dashboard
    if session.get('user_type') == 'admin':
        return redirect(url_for('admin_dashboard'))
    return render_template('index.html')

@app.route('/upload')
@role_required('recruiter', 'super_admin')
def upload_page():
    return render_template('upload.html')

def _process_single_resume(file_bytes, filename, hr_name, company, status):
    """Parse + store one resume. Tolerant: never throws, accepts any file type."""
    filename = secure_filename(filename) or 'resume.bin'

    # Content-level dedup: if the exact same bytes are already in blob storage
    # under their content-addressed name, skip parsing and storage entirely so
    # we never write a duplicate resume to Azure.
    import hashlib as _h
    _digest = _h.md5(file_bytes).hexdigest()
    if azure_storage.resume_exists(f"{_digest}_{filename}"):
        return {
            'filename': filename, 'success': False, 'duplicate': True,
            'message': 'Identical resume already in storage — skipped',
        }

    # Parse — best effort, never raise
    name = email = phone = skills = job_role = ''
    experience = 0
    extraction_sources = {'method': 'unknown'}
    try:
        if ENHANCED_PARSER_AVAILABLE:
            try:
                name, email, phone, skills, experience, job_role, extraction_sources = parse_resume_enhanced(file_bytes, filename)
            except Exception as e:
                print(f"[Enhanced Parser] failed for {filename}: {e}")
                name, email, phone, skills, experience, job_role, extraction_sources = parse_resume(file_bytes, filename)
        else:
            name, email, phone, skills, experience, job_role, extraction_sources = parse_resume(file_bytes, filename)
    except Exception as e:
        print(f"[Parser] both parsers failed for {filename}: {e}")

    # Backfill missing fields so we never reject
    if not name or name == 'Unknown':
        base = os.path.splitext(filename)[0].replace('_', ' ').replace('-', ' ').strip()
        name = base.title() if base else 'Unknown Candidate'
    if not email or '@' not in (email or ''):
        # Synthesize a placeholder unique email so storage logic works
        import hashlib as _h
        digest = _h.md5(file_bytes).hexdigest()[:10]
        email = f"{digest}@unparsed.local"
    if not phone:
        phone = 'N/A'
    if not skills:
        skills = ''
    if not job_role:
        job_role = 'Unknown'
    try:
        experience = int(experience or 0)
    except Exception:
        experience = 0

    # Skip true duplicates (same email already on file) but don't fail the batch
    existing_resume = get_existing_resume(email)
    if existing_resume:
        return {
            'filename': filename, 'success': False, 'duplicate': True,
            'message': f"Already uploaded by {existing_resume[1]}",
            'name': existing_resume[0]
        }

    try:
        blob_url = azure_storage.upload_resume(file_bytes, filename)
    except Exception as e:
        return {'filename': filename, 'success': False, 'message': f'Storage failed: {e}'}

    try:
        insert_candidate(name, email, phone, skills, experience, job_role, company, status, hr_name, blob_url, extraction_source=extraction_sources)
        insert_uploaded_resume(email, name, company, status, hr_name, blob_url)
        update_hr_dashboard(hr_name)
        insert_daily_task(hr_name, name, email, company, job_role, 'Resume Upload')
    except Exception as e:
        return {'filename': filename, 'success': False, 'message': f'DB insert failed: {e}'}

    jd_tag = None
    try:
        resume_text = _extract_resume_text(file_bytes, filename)
        if resume_text and len(resume_text) > 30:
            jd_tag = tag_candidate_to_best_jd(resume_text, email)
    except Exception as e:
        print(f"[JD Auto-Tag] {e}")

    return {
        'filename': filename, 'success': True,
        'name': name, 'email': email, 'job_role': job_role,
        'experience': experience, 'jd_tag': jd_tag, 'blob_url': blob_url
    }


@app.route('/upload_resume', methods=['POST'])
@role_required('recruiter', 'super_admin')
def upload_resume():
    try:
        hr_name = request.form.get('hr_name', '').strip()
        company = request.form.get('company', '').strip()
        status = request.form.get('status', 'Applied').strip()

        if not hr_name or not company:
            return jsonify({'success': False, 'message': 'HR name and company are required'})

        # Accept multiple files via either field name
        files = request.files.getlist('resume_files') or request.files.getlist('resume_file')
        files = [f for f in files if f and f.filename]

        if not files:
            return jsonify({'success': False, 'message': 'No file uploaded'})

        results = []
        for f in files:
            try:
                file_bytes = f.read()
                if not file_bytes:
                    results.append({'filename': f.filename, 'success': False, 'message': 'Empty file'})
                    continue
                results.append(_process_single_resume(file_bytes, f.filename, hr_name, company, status))
            except Exception as e:
                results.append({'filename': f.filename, 'success': False, 'message': str(e)})

        ok = sum(1 for r in results if r.get('success'))
        dup = sum(1 for r in results if r.get('duplicate'))
        fail = len(results) - ok - dup
        msg = f"{ok} uploaded"
        if dup:  msg += f", {dup} duplicate"
        if fail: msg += f", {fail} failed"

        return jsonify({
            'success': ok > 0,
            'message': msg,
            'total': len(results),
            'uploaded': ok,
            'duplicates': dup,
            'failed': fail,
            'results': results
        })

    except Exception as e:
        return jsonify({'success': False, 'message': f'Upload failed: {str(e)}'})

@app.route('/candidates')
@login_required
def candidates_page():
    return render_template('candidates.html')

@app.route('/api/candidates')
@login_required
def get_candidates():
    try:
        candidates = fetch_all_candidates()
        mappings = get_all_mappings()
        candidates_list = []

        for candidate in candidates:
            name, email, phone, skills, experience, job_role, company, status, uploaded_by, blob_url, uploaded_at, extraction_source = candidate
            tag = mappings.get(email)
            candidates_list.append({
                'name': name, 'email': email, 'phone': phone, 'skills': skills,
                'experience': experience, 'job_role': job_role, 'company': company,
                'status': status, 'uploaded_by': uploaded_by, 'blob_url': blob_url,
                'uploaded_at': uploaded_at, 'filename': blob_url.split('/')[-1] if blob_url else '',
                'extraction_source': extraction_source,
                'tagged_jd': tag['job_title'] if tag else None,
                'tagged_jd_id': tag['jd_id'] if tag else None,
                'match_score': tag['match_score'] if tag else None,
                'matched_skills': tag['matched_skills'] if tag else [],
                'experience_match': tag['experience_match'] if tag else None
            })

        return jsonify({'success': True, 'candidates': candidates_list})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/admin_dashboard')
@role_required('super_admin')
def admin_dashboard():
    return render_template('admin_dashboard.html')


@app.route('/api/bootstrap_storage', methods=['POST', 'GET'])
@role_required('super_admin')
def api_bootstrap_storage():
    """Manually trigger Azure Storage bootstrap (containers + tables + markers)."""
    try:
        from bootstrap_storage import bootstrap as _bootstrap
        return jsonify({'success': True, 'summary': _bootstrap()})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/debug_users')
@role_required('super_admin')
def api_debug_users():
    """Raw dump of the Azure 'users' table for troubleshooting.

    Shows which storage account + table are being read, and every row
    currently stored (PartitionKey, RowKey, and all user fields).
    """
    try:
        conn = os.getenv("AZURE_STORAGE_CONNECTION_STRING") or ""
        account = ""
        try:
            account = conn.split("AccountName=", 1)[1].split(";", 1)[0]
        except Exception:
            pass
        rows = user_manager.list_all_users()
        sample = []
        for r in rows:
            sample.append({
                'PartitionKey': r.get('PartitionKey'),
                'RowKey': r.get('RowKey'),
                'username': r.get('username'),
                'email': r.get('email') or r.get('RowKey'),
                'full_name': r.get('full_name') or r.get('name'),
                'status': r.get('status'),
                'approved': r.get('approved'),
                'role': r.get('role'),
                'created_at': r.get('created_at'),
            })
        return jsonify({
            'success': True,
            'account': account,
            'table': user_manager.table_name,
            'total': len(rows),
            'rows': sample,
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/admin_users')
@role_required('super_admin')
def admin_users():
    return render_template('admin_users.html')

@app.route('/api/pending_users')
@role_required('super_admin')
def get_pending_users():
    try:
        pending_users = user_manager.get_pending_users()
        return jsonify({'success': True, 'users': pending_users})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/approve_user', methods=['POST'])
@login_required
def approve_user():
    if not session.get('is_admin', False):
        return jsonify({'success': False, 'message': 'Admin access required'})
    
    user_id = request.form.get('user_id')
    admin_username = session.get('user')
    
    success = user_manager.approve_user(user_id, admin_username)
    return jsonify({'success': success})

@app.route('/api/all_users')
@role_required('super_admin')
def api_all_users():
    try:
        users = user_manager.list_all_users()
        out = []
        for u in users:
            out.append({
                'id': u.get('RowKey'),
                'username': u.get('username'),
                'email': u.get('email'),
                'full_name': u.get('full_name'),
                'status': u.get('status'),
                'role': u.get('role') or 'recruiter',
                'created_at': u.get('created_at'),
            })
        return jsonify({'success': True, 'users': out})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/set_user_role', methods=['POST'])
@role_required('super_admin')
def api_set_user_role():
    user_id = request.form.get('user_id')
    role = request.form.get('role')
    ok = user_manager.set_user_role(user_id, role)
    return jsonify({'success': ok})


@app.route('/reports')
@login_required
def reports():
    if session.get('role') not in ('super_admin', 'recruiter', 'hiring_manager'):
        flash('Access denied', 'error')
        return redirect(url_for('login'))
    return render_template('reports.html')


@app.route('/api/reports_data')
@login_required
def api_reports_data():
    if session.get('role') not in ('super_admin', 'recruiter', 'hiring_manager'):
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    try:
        from collections import Counter
        rows = fetch_all_candidates()
        total = len(rows)
        by_status = Counter()
        by_role = Counter()
        by_recruiter = Counter()
        by_day = Counter()
        skills_counter = Counter()
        for r in rows:
            # (name,email,phone,skills,exp,job_role,company,status,uploaded_by,blob_url,uploaded_at,extraction_source)
            status = (r[7] or 'new').strip() or 'new'
            job_role = (r[5] or 'Unspecified').strip() or 'Unspecified'
            uploaded_by = (r[8] or 'unknown').strip() or 'unknown'
            uploaded_at = r[10] or ''
            skills = (r[3] or '')
            by_status[status] += 1
            by_role[job_role] += 1
            by_recruiter[uploaded_by] += 1
            if uploaded_at:
                by_day[str(uploaded_at)[:10]] += 1
            for s in [x.strip() for x in skills.split(',') if x.strip()]:
                skills_counter[s.lower()] += 1

        try:
            jds = get_all_jds() or []
        except Exception:
            jds = []
        try:
            mappings = get_all_mappings() or []
        except Exception:
            mappings = []

        return jsonify({
            'success': True,
            'totals': {
                'candidates': total,
                'jds': len(jds),
                'mappings': len(mappings),
                'recruiters': len(by_recruiter),
            },
            'by_status': by_status.most_common(),
            'by_role': by_role.most_common(10),
            'by_recruiter': by_recruiter.most_common(10),
            'by_day': sorted(by_day.items())[-30:],
            'top_skills': skills_counter.most_common(15),
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/reject_user', methods=['POST'])
@login_required
def reject_user():
    if not session.get('is_admin', False):
        return jsonify({'success': False, 'message': 'Admin access required'})
    
    user_id = request.form.get('user_id')
    admin_username = session.get('user')
    
    success = user_manager.reject_user(user_id, admin_username)
    return jsonify({'success': success})

@app.route('/dashboard')
@login_required
def dashboard_page():
    return render_template('dashboard.html')

@app.route('/api/weekly_stats')
@login_required
def get_weekly_stats():
    try:
        weekly_stats = get_weekly_hr_stats()
        stats_list = []
        
        for stat in weekly_stats:
            hr_name, total_resumes, companies, statuses, last_upload = stat
            stats_list.append({
                'hr_name': hr_name,
                'total_resumes': total_resumes,
                'companies': companies,
                'statuses': statuses,
                'last_upload': last_upload
            })
        
        return jsonify({'success': True, 'stats': stats_list})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/export_hr_excel/<hr_name>')
@login_required
def export_hr_excel(hr_name):
    try:
        hr_data = get_hr_detailed_data(hr_name)
        
        if not hr_data:
            flash('No data found for export', 'error')
            return redirect(url_for('dashboard_page'))
        
        df = pd.DataFrame(hr_data, columns=[
            'Name', 'Email', 'Phone', 'Job Role', 'Experience', 
            'Company', 'Status', 'Uploaded By', 'Upload Date'
        ])
        
        excel_buffer = io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='HR_Report', index=False)
        
        excel_buffer.seek(0)
        filename = f"{hr_name}_report_{datetime.now().strftime('%Y%m%d')}.xlsx"
        
        return send_file(
            excel_buffer,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
    except Exception as e:
        flash(f'Export failed: {str(e)}', 'error')
        return redirect(url_for('dashboard_page'))

@app.route('/export_all_excel')
@login_required
def export_all_excel():
    try:
        all_data = get_hr_detailed_data()
        weekly_stats = get_weekly_hr_stats()
        
        if not all_data:
            flash('No data found for export', 'error')
            return redirect(url_for('dashboard_page'))
        
        excel_buffer = io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
            df = pd.DataFrame(all_data, columns=[
                'Name', 'Email', 'Phone', 'Job Role', 'Experience', 
                'Company', 'Status', 'Uploaded By', 'Upload Date'
            ])
            df.to_excel(writer, sheet_name='All_Candidates', index=False)
            
            summary_df = pd.DataFrame(weekly_stats, columns=[
                'HR Name', 'Total Resumes', 'Companies', 'Statuses', 'Last Upload'
            ])
            summary_df.to_excel(writer, sheet_name='HR_Summary', index=False)
        
        excel_buffer.seek(0)
        filename = f"complete_report_{datetime.now().strftime('%Y%m%d')}.xlsx"
        
        return send_file(
            excel_buffer,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
    except Exception as e:
        flash(f'Export failed: {str(e)}', 'error')
        return redirect(url_for('dashboard_page'))

@app.route('/search')
@login_required
def search_page():
    return render_template('search.html')

@app.route('/api/search_candidates', methods=['POST'])
@login_required
def search_candidates():
    try:
        data = request.get_json()
        skill_filter = data.get('skill', '').lower()
        role_filter = data.get('role', '').lower()
        exp_min = data.get('exp_min', 0)
        exp_max = data.get('exp_max', 20)
        
        candidates = fetch_all_candidates()
        filtered = []
        
        for candidate in candidates:
            name, email, phone, skills, experience, job_role, company, status, uploaded_by, blob_url, uploaded_at = candidate
            
            if skill_filter and skill_filter not in skills.lower():
                continue
            if role_filter and role_filter not in job_role.lower():
                continue
            if not (exp_min <= experience <= exp_max):
                continue
            
            filtered.append({
                'name': name, 'email': email, 'phone': phone, 'skills': skills,
                'experience': experience, 'job_role': job_role, 'company': company,
                'status': status, 'uploaded_by': uploaded_by, 'blob_url': blob_url,
                'uploaded_at': uploaded_at, 'filename': blob_url.split('/')[-1] if blob_url else ''
            })
        
        return jsonify({'success': True, 'candidates': filtered})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/chat')
@login_required
def chat_page():
    return render_template('chat.html', chat_available=CHAT_AVAILABLE)

@app.route('/api/chat', methods=['POST'])
@login_required
def chat_with_ats():
    if not CHAT_AVAILABLE or not chat_engine:
        return jsonify({
            'success': False, 
            'message': 'Chat service is currently unavailable. Please check your Azure OpenAI configuration.'
        })
    
    try:
        data = request.get_json()
        query = data.get('message', '')
        
        if not query:
            return jsonify({'success': False, 'message': 'No query provided'})
        
        # Generate AI-powered response
        response = chat_engine.generate_response(query)
        
        # If it's a candidate search query, also return candidate data
        candidates = []
        if chat_engine.azure_openai.is_candidate_search_query(query):
            params = chat_engine.parse_natural_language(query)
            candidates = chat_engine.search_candidates(params)
        
        return jsonify({
            'success': True,
            'response': response,
            'candidates': candidates[:5],
            'is_search_query': len(candidates) > 0
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Chat error: {str(e)}'})

@app.route('/api/chat_suggestions')
@login_required
def get_chat_suggestions():
    if not CHAT_AVAILABLE:
        suggestions = [
            "Chat service is currently unavailable",
            "Please check your Azure OpenAI configuration"
        ]
    else:
        # Enhanced suggestions with search, interview questions, and general HR queries
        suggestions = [
            "Find Python developers with 5+ years experience",
            "Show me data scientists from Google",
            "List candidates with AWS and Docker skills",
            "What are the best practices for technical interviews?",
            "Generate interview questions for a Python developer",
            "How to evaluate a candidate's cultural fit?",
            "Find frontend developers with React experience",
            "What questions should I ask in a data scientist interview?",
            "Show me candidates with machine learning skills",
            "How to conduct behavioral interviews?",
            "Interview questions for project manager role",
            "What are red flags during interviews?"
        ]
    return jsonify({'suggestions': suggestions})

@app.route('/api/update_candidate', methods=['POST'])
@role_required('recruiter', 'super_admin')
def update_candidate():
    try:
        data = request.get_json()
        print(f"Update request data: {data}")  # Debug logging
        
        email = data.get('email')
        company = data.get('company')
        status = data.get('status')
        experience = data.get('experience')
        
        if not email or not company or not status:
            return jsonify({'success': False, 'message': 'Missing required fields'})
        
        print(f"Updating candidate: {email}, company: {company}, status: {status}, experience: {experience}")  # Debug logging
        
        result = update_candidate_details(email, company, status, None, experience)
        print(f"Update result: {result}")  # Debug logging
        
        if result:
            return jsonify({'success': True, 'message': 'Candidate updated successfully'})
        else:
            return jsonify({'success': False, 'message': 'Candidate not found or update failed'})
            
    except Exception as e:
        print(f"Error updating candidate: {str(e)}")  # Debug logging
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})

@app.route('/download_resume/<filename>')
def download_resume(filename):
    try:
        resume_bytes = azure_storage.download_resume(filename)
        return send_file(
            io.BytesIO(resume_bytes),
            as_attachment=True,
            download_name=filename,
            mimetype='application/pdf'
        )
    except Exception as e:
        flash(f'Error downloading resume: {str(e)}', 'error')
        return redirect(url_for('candidates_page'))

@app.route('/api/validation_settings', methods=['GET', 'POST'])
@login_required
def validation_settings():
    """Get or update resume validation settings"""
    from enhanced_resume_filter import resume_filter, set_strict_validation, set_lenient_validation
    
    if request.method == 'GET':
        return jsonify({
            'success': True,
            'settings': resume_filter.validation_rules
        })
    
    try:
        data = request.get_json()
        mode = data.get('mode')
        
        if mode == 'strict':
            set_strict_validation()
            message = 'Strict validation mode enabled'
        elif mode == 'lenient':
            set_lenient_validation()
            message = 'Lenient validation mode enabled'
        elif mode == 'custom':
            custom_rules = data.get('rules', {})
            resume_filter.update_validation_rules(custom_rules)
            message = 'Custom validation rules applied'
        else:
            return jsonify({'success': False, 'message': 'Invalid mode'})
        
        return jsonify({
            'success': True,
            'message': message,
            'settings': resume_filter.validation_rules
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/validate_resume', methods=['POST'])
def validate_resume_api():
    """API endpoint to validate resume data without uploading"""
    try:
        data = request.get_json()
        name = data.get('name', '')
        email = data.get('email', '')
        phone = data.get('phone', '')
        skills = data.get('skills', '')
        experience = data.get('experience')
        job_role = data.get('job_role', '')
        
        validation_result = validate_resume_data(name, email, phone, skills, experience, job_role)
        validation_summary = get_validation_summary(name, email, phone, skills, experience, job_role)
        
        return jsonify({
            'success': True,
            'validation_result': validation_result,
            'summary': validation_summary
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

# =====================================================================
# JD Management + Auto-Tagging routes
# =====================================================================

@app.route('/jds')
@login_required
def jds_page():
    return render_template('jds.html')


@app.route('/jds/<int:jd_id>')
@login_required
def jd_detail_page(jd_id):
    return render_template('jd_detail.html', jd_id=jd_id)


@app.route('/api/jds', methods=['GET'])
@login_required
def api_list_jds():
    try:
        return jsonify({'success': True, 'jds': get_all_jds()})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/jds', methods=['POST'])
@login_required
def api_create_jd():
    try:
        data = request.get_json() or {}
        job_title = (data.get('job_title') or '').strip()
        jd_text = (data.get('jd_text') or '').strip()
        required_skills = (data.get('required_skills') or '').strip()
        min_experience = int(data.get('min_experience') or 0)
        if not job_title or not jd_text:
            return jsonify({'success': False, 'message': 'job_title and jd_text are required'})
        jd_id = create_jd(job_title, jd_text, required_skills, min_experience)
        return jsonify({'success': True, 'jd_id': jd_id})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/jds/<int:jd_id>', methods=['GET'])
@login_required
def api_get_jd(jd_id):
    jd = get_jd(jd_id)
    if not jd:
        return jsonify({'success': False, 'message': 'JD not found'})
    return jsonify({'success': True, 'jd': jd, 'candidates': get_candidates_for_jd(jd_id)})


@app.route('/api/jds/<int:jd_id>', methods=['PUT'])
@login_required
def api_update_jd(jd_id):
    try:
        data = request.get_json() or {}
        job_title = (data.get('job_title') or '').strip()
        jd_text = (data.get('jd_text') or '').strip()
        required_skills = (data.get('required_skills') or '').strip()
        min_experience = int(data.get('min_experience') or 0)
        if not job_title or not jd_text:
            return jsonify({'success': False, 'message': 'job_title and jd_text are required'})
        ok = update_jd(jd_id, job_title, jd_text, required_skills, min_experience)
        if not ok:
            return jsonify({'success': False, 'message': 'JD not found'})
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/jds/<int:jd_id>', methods=['DELETE'])
@login_required
def api_delete_jd(jd_id):
    try:
        delete_jd(jd_id)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/candidate_tag/<email>')
@login_required
def api_candidate_tag(email):
    tag = get_mapping_for_candidate(email)
    return jsonify({'success': True, 'tag': tag})


@app.route('/api/retag_candidate', methods=['POST'])
@login_required
def api_retag_candidate():
    try:
        data = request.get_json() or {}
        email = data.get('email')
        if not email:
            return jsonify({'success': False, 'message': 'email required'})
        # Re-fetch candidate's resume to extract text
        from db_azure import get_candidate_by_email
        rec = get_candidate_by_email(email)
        if not rec:
            return jsonify({'success': False, 'message': 'candidate not found'})
        blob_url = rec[9]
        filename = blob_url.split('/')[-1] if blob_url else ''
        try:
            file_bytes = azure_storage.download_resume(filename)
        except Exception as e:
            return jsonify({'success': False, 'message': f'cannot fetch resume: {e}'})
        resume_text = _extract_resume_text(file_bytes, filename)
        tag = tag_candidate_to_best_jd(resume_text, email)
        return jsonify({'success': True, 'tag': tag})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/ingest_emails', methods=['POST'])
@login_required
def api_ingest_emails():
    try:
        from email_ingestion import process_email_resumes
        scan_all = (request.args.get('scan_all') == '1') or \
                   ((request.get_json(silent=True) or {}).get('scan_all') is True)

        def _handler(file_bytes, filename, sender):
            print(f"[Email Ingest] processing {filename} from {sender}", flush=True)
            if ENHANCED_PARSER_AVAILABLE:
                try:
                    name, email_addr, phone, skills, experience, job_role, extraction_sources = parse_resume_enhanced(file_bytes, filename)
                except Exception:
                    name, email_addr, phone, skills, experience, job_role, extraction_sources = parse_resume(file_bytes, filename)
            else:
                name, email_addr, phone, skills, experience, job_role, extraction_sources = parse_resume(file_bytes, filename)
            print(f"[Email Ingest]   parsed: name={name} email={email_addr} role={job_role} exp={experience}", flush=True)

            validation = validate_resume_data(name, email_addr, phone, skills, experience, job_role)
            if not validation['is_valid']:
                print(f"[Email Ingest]   ❌ validation failed: {validation['errors']}", flush=True)
                return {'skipped': True, 'reason': validation['errors']}

            if get_existing_resume(email_addr):
                print(f"[Email Ingest]   ⚠️  duplicate ({email_addr}) — skipping", flush=True)
                return {'skipped': True, 'reason': 'duplicate'}

            blob_url = azure_storage.upload_resume(file_bytes, filename)
            print(f"[Email Ingest]   ☁️  uploaded to blob", flush=True)
            insert_candidate(name, email_addr, phone, skills, experience, job_role,
                             'Email Inbox', 'Applied', 'email-bot', blob_url,
                             extraction_source=extraction_sources)
            insert_daily_task('email-bot', name, email_addr, 'Email Inbox', job_role, 'Email Resume Ingest')
            print(f"[Email Ingest]   💾 candidate stored", flush=True)

            tag = None
            try:
                resume_text = _extract_resume_text(file_bytes, filename)
                if resume_text:
                    tag = tag_candidate_to_best_jd(resume_text, email_addr)
                    if tag:
                        print(f"[Email Ingest]   🏷  tagged → {tag.get('job_title')} ({tag.get('match_score')}/100)", flush=True)
            except Exception as e:
                print(f"[Email Ingest]   ⚠️  JD tag failed: {e}", flush=True)
            return {'name': name, 'email': email_addr, 'jd_tag': tag}

        # Prefer Microsoft Graph (modern OAuth) — falls back to IMAP if not configured
        results, diag = [], {}
        if os.getenv("GRAPH_CLIENT_ID") and os.getenv("GRAPH_CLIENT_SECRET") and os.getenv("GRAPH_TENANT_ID"):
            from graph_email_ingestion import process_email_resumes_graph
            results, diag = process_email_resumes_graph(_handler, scan_all=scan_all)
            diag['transport'] = 'graph'
        else:
            results, diag = process_email_resumes(_handler, scan_all=scan_all)
            diag['transport'] = 'imap'
        return jsonify({
            'success': True,
            'processed': len(results),
            'results': results,
            'diagnostics': diag
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


if __name__ == '__main__':
    app.run(debug=True)
