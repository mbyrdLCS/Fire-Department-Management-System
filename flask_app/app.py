"""
Fire Department Management System - SQLite Version
Clean rewrite using SQLite database instead of JSON files
"""

from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, jsonify, make_response
from datetime import datetime, timedelta
import pytz
from io import StringIO, BytesIO
import csv
import os
import threading
import logging
from logging.handlers import RotatingFileHandler
from dotenv import load_dotenv
import db_helpers
import bcrypt
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from werkzeug.utils import secure_filename
from functools import wraps

# Load environment variables - try multiple paths for different environments
env_paths = [
    os.path.join(os.path.dirname(__file__), '..', '.env'),  # Local development
    '/home/michealhelps/Fire-Department-Management-System/.env',  # PythonAnywhere
]
for env_path in env_paths:
    if os.path.exists(env_path):
        load_dotenv(env_path)
        print(f"[APP] Loaded .env from: {env_path}")
        break

# Initialize Flask application
app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY')
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD')

# Demo mode settings
DEMO_MODE = os.getenv('DEMO_MODE', 'false').lower() == 'true'
DEPARTMENT_NAME = os.getenv('DEPARTMENT_NAME', 'Spring Valley Volunteer Fire Department')

# Validate required environment variables
if not all([app.secret_key, ADMIN_USERNAME, ADMIN_PASSWORD]):
    raise ValueError("Missing required environment variables. Check your .env file.")

# Log Dropbox configuration status for debugging
print(f"[APP] Dropbox credentials loaded: APP_KEY={bool(os.getenv('DROPBOX_APP_KEY'))}, "
      f"APP_SECRET={bool(os.getenv('DROPBOX_APP_SECRET'))}, "
      f"REFRESH_TOKEN={bool(os.getenv('DROPBOX_REFRESH_TOKEN'))}")

# Enhanced logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        RotatingFileHandler('firefighter.log', maxBytes=1000000, backupCount=5),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Vehicle image upload configuration
VEHICLE_UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'vehicles')
ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
os.makedirs(VEHICLE_UPLOAD_FOLDER, exist_ok=True)

def allowed_image_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS

# Maintenance invoice/receipt upload configuration
MAINTENANCE_UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'maintenance')
ALLOWED_INVOICE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'pdf'}
os.makedirs(MAINTENANCE_UPLOAD_FOLDER, exist_ok=True)

def allowed_invoice_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_INVOICE_EXTENSIONS

def send_new_user_email(to_email, username, full_name, temp_password):
    """Email a newly created user their login/temp password. Raises on failure."""
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText

    smtp_from = os.environ.get('SMTP_FROM_EMAIL', 'springvfd.alerts@gmail.com')
    smtp_pass = os.environ.get('SMTP_APP_PASSWORD', '')
    login_url = 'https://michealhelps.pythonanywhere.com/admin'

    html_body = f"""
    <!DOCTYPE html><html><body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#f1f5f9;margin:0;padding:20px;">
    <div style="max-width:560px;margin:0 auto;background:white;border-radius:12px;overflow:hidden;box-shadow:0 4px 12px rgba(0,0,0,0.08);">
      <div style="background:linear-gradient(135deg,#1e3a5f,#2563eb);padding:24px 28px;color:white;">
        <div style="font-size:1.3rem;font-weight:700;">Fire Department Management System</div>
        <div style="font-size:0.85rem;opacity:0.8;margin-top:4px;">Your account is ready</div>
      </div>
      <div style="padding:24px 28px;">
        <p>Hi {full_name},</p>
        <p>An account was created for you on the Fire Department Management System. Here's how to log in:</p>
        <table style="border-collapse:collapse;margin:16px 0;">
          <tr><td style="padding:4px 12px 4px 0;color:#64748b;">Username:</td><td style="font-weight:600;">{username}</td></tr>
          <tr><td style="padding:4px 12px 4px 0;color:#64748b;">Temporary password:</td><td style="font-weight:600;">{temp_password}</td></tr>
        </table>
        <p style="color:#dc2626;font-size:0.9em;">You'll be asked to pick a new password the first time you log in.</p>
        <div style="margin-top:24px;text-align:center;">
          <a href="{login_url}" style="background:#2563eb;color:white;padding:12px 28px;border-radius:8px;text-decoration:none;font-weight:600;display:inline-block;">Log In</a>
        </div>
      </div>
      <div style="background:#f8fafc;padding:14px 28px;text-align:center;font-size:0.78rem;color:#94a3b8;">
        Spring Valley Volunteer Fire Department
      </div>
    </div>
    </body></html>"""

    plain = (f"Hi {full_name},\n\n"
             f"An account was created for you on the Fire Department Management System.\n\n"
             f"Username: {username}\n"
             f"Temporary password: {temp_password}\n\n"
             f"You'll be asked to pick a new password the first time you log in.\n\n"
             f"Log in here: {login_url}")

    msg = MIMEMultipart('alternative')
    msg['Subject'] = 'Your Fire Department Management System Login'
    msg['From'] = f'SVVFD Alerts <{smtp_from}>'
    msg['To'] = to_email
    msg.attach(MIMEText(plain, 'plain'))
    msg.attach(MIMEText(html_body, 'html'))
    with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
        server.login(smtp_from, smtp_pass)
        server.sendmail(smtp_from, to_email, msg.as_string())

# Timezone configuration
central = pytz.timezone('America/Chicago')

# ========== REQUEST-BASED BACKUP TRIGGER ==========
# Backups are triggered by requests instead of background threads.
# This is compatible with PythonAnywhere's WSGI worker model.

_backup_check_state = {
    'dropbox': None,        # last time we checked Dropbox
    'local': None,          # last time we checked local
    'dropbox_client': None, # cached Dropbox client (reuse across checks)
    'running': False,       # True while a background backup check is in flight
}

# How often (in seconds) to check if a backup is due
BACKUP_CHECK_INTERVAL = 1800  # 30 minutes

def _run_backup_checks(now, now_utc):
    """Does the actual (network-touching) backup check/upload work. Runs in a
    background thread so a slow/hung Dropbox call never blocks a page request."""
    try:
        # --- Dropbox backup check ---
        dropbox_interval = float(db_helpers.get_setting('dropbox_backup_interval_hours', '0.5'))

        if dropbox_interval > 0:
            backups = db_helpers.list_dropbox_backups()
            if backups['success'] and backups['backups']:
                last_backup_time = backups['backups'][0]['date']
                hours_since_last = (now_utc - last_backup_time).total_seconds() / 3600

                if hours_since_last >= dropbox_interval:
                    logger.info(f"Triggering Dropbox backup (last backup was {hours_since_last:.1f}h ago)")
                    result = db_helpers.create_database_backup()
                    if result['success']:
                        db_helpers.upload_backup_to_dropbox(result['backup_path'])
                        keep_count = int(db_helpers.get_setting('max_dropbox_backups', '20'))
                        db_helpers.cleanup_old_dropbox_backups(keep_count)
            elif backups['success'] and not backups['backups']:
                logger.info("No Dropbox backups found, creating first backup")
                result = db_helpers.create_database_backup()
                if result['success']:
                    db_helpers.upload_backup_to_dropbox(result['backup_path'])

        # --- Local backup check ---
        local_interval = float(db_helpers.get_setting('local_backup_interval_hours', '0.5'))

        if local_interval > 0:
            backups = db_helpers.list_database_backups()
            if backups:
                last_backup_time = backups[0]['date']
                hours_since_last = (now - last_backup_time).total_seconds() / 3600

                if hours_since_last >= local_interval:
                    logger.info(f"Triggering local backup (last backup was {hours_since_last:.1f}h ago)")
                    result = db_helpers.create_database_backup()
                    if result['success']:
                        keep_count = int(db_helpers.get_setting('max_local_backups', '10'))
                        db_helpers.cleanup_old_backups(keep_count)
            else:
                logger.info("No local backups found, creating first backup")
                db_helpers.create_database_backup()

    except Exception as e:
        # This runs in a background thread, so there's no request to protect -
        # just log it so it's visible without crashing anything.
        logger.error(f"Backup trigger error: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
    finally:
        _backup_check_state['running'] = False

@app.before_request
def check_and_trigger_backups():
    """Check if backups are due and, if so, kick off the actual check/upload in a
    background thread so a slow Dropbox response can't freeze the whole site."""

    # Skip backup checks for display page, static files, and API endpoints
    # These fire too frequently and don't need to trigger backups
    path = request.path
    if path.startswith('/display') or path.startswith('/static') or path.startswith('/api/'):
        return

    now = datetime.now()
    now_utc = datetime.now(pytz.UTC)

    # Only check every 30 minutes, and never start a second check while one is still running
    last_check = _backup_check_state['dropbox']
    if last_check is not None and (now - last_check).total_seconds() < BACKUP_CHECK_INTERVAL:
        return
    if _backup_check_state['running']:
        return

    _backup_check_state['dropbox'] = now
    _backup_check_state['local'] = now
    _backup_check_state['running'] = True

    threading.Thread(target=_run_backup_checks, args=(now, now_utc), daemon=True).start()

# Template filters
@app.template_filter('fromisoformat')
def fromisoformat_filter(date_string):
    return datetime.fromisoformat(date_string)

def format_log_time(log_time):
    """Format log time to a more readable format with correct timezone"""
    dt = datetime.fromisoformat(log_time)
    if dt.tzinfo is None:
        dt = pytz.utc.localize(dt)
    central_time = dt.astimezone(central)
    return central_time.strftime('%Y-%m-%d %H:%M:%S')

app.jinja_env.filters['format_log_time'] = format_log_time

# Context processor to inject variables into all templates
@app.context_processor
def inject_global_vars():
    return {
        'DEMO_MODE': DEMO_MODE,
        'DEPARTMENT_NAME': DEPARTMENT_NAME
    }

# ========== UTILITY FUNCTIONS ==========

def get_form_value(form, key, default='', required=False):
    """
    Safely get form value with optional default and required validation
    """
    value = form.get(key, default)
    if required and not value:
        raise ValueError(f"Required field '{key}' is missing")
    return value.strip() if isinstance(value, str) else value

# ========== ERROR HANDLERS ==========

@app.errorhandler(404)
def not_found_error(error):
    """Handle 404 errors"""
    flash('Page not found.')
    return redirect(url_for('index'))

@app.errorhandler(500)
def internal_error(error):
    """Handle 500 errors"""
    logger.error(f"Internal server error: {str(error)}")
    flash('An internal error occurred. Please try again later.')
    return redirect(url_for('index'))

# ========== ROUTES ==========

@app.route('/')
def index():
    """Home page - clock in/out interface"""
    # Auto-checkout stale logs (over 12 hours)
    db_helpers.auto_checkout_stale_logs()

    show_new_user_form = session.get('show_new_user_form', False)
    session.pop('show_new_user_form', None)
    categories = [cat['name'] for cat in db_helpers.get_all_categories()]
    return render_template('index.html', show_new_user_form=show_new_user_form, categories=categories)

# Feature areas a "Limited Access" user can be individually granted. Admin accounts bypass
# this entirely (see require_permission below). Key -> display label shown on the edit-user form.
FEATURE_AREAS = [
    ('maintenance', 'Vehicle Maintenance'),
    ('inspections', 'Vehicle Inspections'),
    ('scba', 'SCBA Bottles'),
    ('hose_testing', 'Hose Testing'),
    ('hydrants', 'Hydrants'),
    ('inventory', 'Inventory'),
    ('vehicles_admin', 'Vehicles & Stations Admin'),
    ('radio', 'Radio'),
    ('kiosk_settings', 'Kiosk Settings'),
    ('user_management', 'User Management'),
    ('reports', 'Reports & Exports'),
    ('backups', 'Backups'),
]

def require_permission(area):
    """Gate a route behind a feature area. Admins always pass; Limited Access users need
    that area checked on their account (see FEATURE_AREAS / edit_user)."""
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if not session.get('logged_in'):
                flash('Please log in first!')
                return redirect(url_for('admin'))

            if session.get('role') != 'admin':
                user = db_helpers.get_user_by_username(session.get('username'))
                if not db_helpers.user_has_permission(user, area):
                    flash('You do not have access to that area. Ask an admin to grant it.')
                    return redirect(url_for('admin_panel'))

            return f(*args, **kwargs)
        return wrapped
    return decorator

KIOSK_THEMES = {'console', 'warm'}

def get_kiosk_theme(kiosk_settings):
    """Pick which kiosk theme to render. ?preview_theme=<theme> lets admins preview a theme without saving it."""
    preview_theme = request.args.get('preview_theme')
    if preview_theme in KIOSK_THEMES:
        return preview_theme
    return kiosk_settings.get('kiosk_theme', 'console')

def get_kiosk_qr_context(kiosk_settings, base_url):
    """Determine which QR code (if any) the kiosk/welcome screens should show, based on kiosk settings"""
    qr_code_type = kiosk_settings.get('kiosk_qr_code', 'inventory')
    show_qr = qr_code_type != 'none'

    qr_url = ''
    if qr_code_type == 'inventory':
        qr_url = f'{base_url}/inventory'
    elif qr_code_type == 'inspections':
        qr_url = f'{base_url}/inspections'
    elif qr_code_type == 'maintenance':
        qr_url = f'{base_url}/maintenance'

    return show_qr, qr_url, qr_code_type

@app.route('/kiosk')
def kiosk():
    """Kiosk mode - simplified check in/out interface for iPad"""
    # Auto-checkout stale logs (over 12 hours)
    db_helpers.auto_checkout_stale_logs()

    firefighters = db_helpers.get_all_firefighters()
    categories = [cat['name'] for cat in db_helpers.get_all_categories()]

    # Put "Work night" first as default (most common activity)
    # Handle both "Work night" and "Work Night" (case variations)
    work_night = None
    for cat in categories[:]:
        if cat.lower() == 'work night':
            work_night = cat
            categories.remove(cat)
            break

    if work_night:
        categories.insert(0, work_night)

    # Get current status for each firefighter
    for ff in firefighters:
        latest = db_helpers.get_latest_time_log(ff['fireman_number'])
        if latest and latest['clock_out'] is None:
            ff['is_checked_in'] = True
            ff['current_activity'] = latest.get('activity', 'On Duty')
        else:
            ff['is_checked_in'] = False
            ff['current_activity'] = None

    kiosk_settings = db_helpers.get_kiosk_settings()
    base_url = request.url_root.rstrip('/')
    show_qr, qr_url, qr_type = get_kiosk_qr_context(kiosk_settings, base_url)
    theme = get_kiosk_theme(kiosk_settings)

    return render_template(f'kiosk_{theme}.html',
                         firefighters=firefighters,
                         categories=categories,
                         kiosk_settings=kiosk_settings,
                         show_qr=show_qr,
                         qr_url=qr_url,
                         qr_type=qr_type)

@app.route('/register', methods=['POST'])
def register():
    """Register a new firefighter"""
    try:
        full_name = request.form['full_name']
        fireman_number = request.form['fireman_number']

        result = db_helpers.create_firefighter(fireman_number, full_name)

        if result:
            flash(f'Fireman {full_name} registered successfully!')
            logger.info(f"New firefighter registered: {full_name}")
        else:
            flash(f'Fireman {full_name} already exists!')

    except Exception as e:
        logger.error(f"Registration error: {str(e)}")
        flash('An error occurred during registration.')

    return redirect(url_for('index'))

@app.route('/welcome')
def welcome():
    """Welcome screen after check-in with optional QR based on kiosk settings"""
    firefighter_name = request.args.get('name', 'Firefighter')
    activity = request.args.get('activity', 'your shift')

    # Get kiosk settings
    kiosk_settings = db_helpers.get_kiosk_settings()
    base_url = request.url_root.rstrip('/')
    show_qr, qr_url, qr_code_type = get_kiosk_qr_context(kiosk_settings, base_url)
    theme = get_kiosk_theme(kiosk_settings)

    return render_template(f'welcome_{theme}.html',
                         firefighter_name=firefighter_name,
                         activity=activity,
                         show_qr=show_qr,
                         qr_url=qr_url,
                         qr_type=qr_code_type,
                         kiosk_settings=kiosk_settings,
                         base_url=base_url)

@app.route('/clock_in', methods=['POST'])
def clock_in():
    """Clock in a firefighter"""
    try:
        fireman_number = request.form['username']
        activity = request.form['activity']
        other_activity = request.form.get('other_activity', '').strip()

        if activity == "Other" and other_activity:
            activity = other_activity

        # Check if firefighter exists
        firefighter = db_helpers.get_firefighter_by_number(fireman_number)

        if not firefighter:
            flash('You need to register before clocking in!')
            session['show_new_user_form'] = True
            return redirect(url_for('index'))

        # Clock in
        success, message = db_helpers.clock_in(fireman_number, activity)

        if success:
            flash(f'Fireman {firefighter["full_name"]} clocked in for {activity}!')
            logger.info(f"Clock in: {firefighter['full_name']} - {activity}")
        else:
            flash(f'Error: {message}')

    except Exception as e:
        logger.error(f"Clock in error: {str(e)}")
        flash('An error occurred while clocking in.')

    return redirect(url_for('index'))

@app.route('/clock_out', methods=['POST'])
def clock_out():
    """Clock out a firefighter"""
    try:
        fireman_number = request.form['username']

        # Check if firefighter exists
        firefighter = db_helpers.get_firefighter_by_number(fireman_number)

        if not firefighter:
            flash('You need to register before clocking out!')
            return redirect(url_for('index'))

        # Clock out
        success, message = db_helpers.clock_out(fireman_number)

        if success:
            flash(f'Fireman {firefighter["full_name"]} {message}')
            logger.info(f"Clock out: {firefighter['full_name']} - {message}")
        else:
            flash(f'Error: {message}')

    except Exception as e:
        logger.error(f"Clock out error: {str(e)}")
        flash('An error occurred while clocking out.')

    return redirect(url_for('index'))

@app.route('/clock_in_out', methods=['POST'])
def clock_in_out():
    """Unified clock in/out for kiosk mode - returns JSON"""
    try:
        firefighter_number = request.form['firefighter_number']
        action = request.form['action']
        activity = request.form.get('activity', '')

        # Check if firefighter exists
        firefighter = db_helpers.get_firefighter_by_number(firefighter_number)

        if not firefighter:
            return jsonify({
                'success': False,
                'message': 'Firefighter not found!',
                'needs_registration': True,
                'firefighter_number': firefighter_number
            })

        if action == 'checkin':
            success, message = db_helpers.clock_in(firefighter_number, activity)
            if success:
                logger.info(f"Kiosk clock in: {firefighter['full_name']} - {activity}")
                # Redirect to welcome screen instead of returning JSON
                return jsonify({
                    'success': True,
                    'redirect': url_for('welcome', name=firefighter['full_name'], activity=activity)
                })
            else:
                return jsonify({'success': False, 'message': message})

        elif action == 'checkout':
            success, message = db_helpers.clock_out(firefighter_number)
            if success:
                logger.info(f"Kiosk clock out: {firefighter['full_name']}")
                return jsonify({'success': True, 'message': 'Checked out successfully'})
            else:
                return jsonify({'success': False, 'message': message})

        else:
            return jsonify({'success': False, 'message': 'Invalid action'})

    except Exception as e:
        logger.error(f"Kiosk clock in/out error: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': 'An error occurred'})

@app.route('/kiosk_register', methods=['POST'])
def kiosk_register():
    """Register a new firefighter from kiosk - returns JSON"""
    try:
        full_name = request.form['full_name']
        fireman_number = request.form['fireman_number']

        # Register the firefighter
        result = db_helpers.create_firefighter(fireman_number, full_name)

        if result:
            logger.info(f"Kiosk registration: {full_name} (#{fireman_number})")
            return jsonify({'success': True, 'message': f'{full_name} registered successfully!'})
        else:
            return jsonify({'success': False, 'message': f'{full_name} already exists!'})

    except Exception as e:
        logger.error(f"Kiosk registration error: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': 'An error occurred during registration'})

@app.route('/admin/kiosk-settings')
@require_permission('kiosk_settings')
def kiosk_settings():
    """Kiosk settings management page"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    settings = db_helpers.get_kiosk_settings()
    return render_template('kiosk_settings.html', settings=settings)

@app.route('/admin/kiosk-settings/update', methods=['POST'])
def update_kiosk_settings():
    """Update kiosk settings"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        timeout = int(request.form['timeout'])
        orientation = request.form['orientation']
        qr_code = request.form['qr_code']
        message = request.form['message']
        theme = request.form.get('theme', 'console')

        # Validate timeout range
        if timeout < 5 or timeout > 60:
            flash('Timeout must be between 5 and 60 seconds')
            return redirect(url_for('kiosk_settings'))

        # Validate orientation
        if orientation not in ['vertical', 'horizontal']:
            flash('Invalid orientation value')
            return redirect(url_for('kiosk_settings'))

        # Validate QR code option
        if qr_code not in ['inventory', 'inspections', 'maintenance', 'none']:
            flash('Invalid QR code option')
            return redirect(url_for('kiosk_settings'))

        # Validate theme
        if theme not in KIOSK_THEMES:
            flash('Invalid kiosk theme')
            return redirect(url_for('kiosk_settings'))

        # Update settings
        success = db_helpers.update_all_kiosk_settings(timeout, orientation, qr_code, message, theme)

        if success:
            flash('Kiosk settings updated successfully!')
            logger.info(f"Kiosk settings updated: timeout={timeout}, orientation={orientation}, qr_code={qr_code}")
        else:
            flash('Error updating kiosk settings')

        return redirect(url_for('kiosk_settings'))

    except Exception as e:
        logger.error(f"Error updating kiosk settings: {str(e)}")
        flash('An error occurred while updating settings')
        return redirect(url_for('kiosk_settings'))

# ========== ADMIN ROUTES ==========

@app.route('/admin', methods=['GET'])
def admin():
    """Admin login page"""
    if session.get('logged_in'):
        return redirect(url_for('admin_panel'))
    return render_template('admin_login.html')

@app.route('/admin', methods=['POST'])
def admin_auth():
    """Admin authentication - now using users table"""
    username = request.form['username']
    password = request.form['password']

    try:
        # Get user from database
        user = db_helpers.get_user_by_username(username)

        if user and user['is_active']:
            # Verify password with bcrypt
            if bcrypt.checkpw(password.encode('utf-8'), user['password_hash'].encode('utf-8')):
                # Login successful - update session
                session['logged_in'] = True
                session['user_id'] = user['id']
                session['username'] = user['username']
                session['full_name'] = user['full_name']
                session['role'] = user['role']

                # Update last login timestamp
                db_helpers.update_last_login(user['id'])

                logger.info(f"User login successful: {username} (role: {user['role']})")

                # Check if user must change password
                if user['must_change_password']:
                    flash('You must change your password before continuing.')
                    return redirect(url_for('change_password'))

                return redirect(url_for('admin_panel'))

        # Invalid credentials
        logger.warning(f"Failed login attempt with username: {username}")
        flash('Invalid credentials!')
        return redirect(url_for('admin'))

    except Exception as e:
        logger.error(f"Login error: {str(e)}", exc_info=True)
        flash('An error occurred during login.')
        return redirect(url_for('admin'))

@app.route('/admin_panel')
def admin_panel():
    """Admin panel - manage firefighters and view logs"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    # Get all data
    firefighters_list = db_helpers.get_all_firefighters()
    categories_list = [cat['name'] for cat in db_helpers.get_all_categories()]

    # Convert to format expected by template
    user_data = {}
    all_logs = []  # Flat list of all logs for sorting

    for ff in firefighters_list:
        logs = db_helpers.get_firefighter_logs(ff['fireman_number'])
        user_data[ff['fireman_number']] = {
            'full_name': ff['full_name'],
            'hours': ff['total_hours'] if ff['total_hours'] is not None else 0.0,
            'logs': logs
        }

        # Add logs to flat list with firefighter info attached
        for log in logs:
            all_logs.append({
                'fireman_number': ff['fireman_number'],
                'full_name': ff['full_name'],
                'log': log
            })

    # Sort all logs by time_in descending (most recent first)
    # Use empty string for None values so they sort to the end
    try:
        all_logs.sort(key=lambda x: x['log'].get('time_in', '') or '', reverse=True)
    except Exception as e:
        logger.error(f"Error sorting logs: {str(e)}", exc_info=True)
        # If sorting fails, just use unsorted list

    is_admin = session.get('role') == 'admin'
    permitted_areas = set()
    if not is_admin:
        current_user = db_helpers.get_user_by_username(session.get('username'))
        permitted_areas = set((current_user.get('permissions') or '').split(',')) if current_user else set()

    return render_template('admin.html', user_data=user_data, categories=categories_list, all_logs=all_logs,
                         current_year=datetime.now().year, is_admin=is_admin, permitted_areas=permitted_areas)

@app.route('/update_hours', methods=['POST'])
def update_hours():
    """Manually add hours for a firefighter"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        fireman_number = request.form['fireman_number']
        activity = request.form['activity']
        log_date = request.form['log_date']
        time_in = request.form['time_in']
        time_out = request.form['time_out']

        success, message = db_helpers.add_manual_hours(
            fireman_number, activity, log_date, time_in, time_out
        )

        if success:
            firefighter = db_helpers.get_firefighter_by_number(fireman_number)
            flash(f'Created a new log for {firefighter["full_name"]}: {message}')
            logger.info(f"Manual hours update: {firefighter['full_name']} - {message}")
        else:
            flash(f'Error: {message}')

    except Exception as e:
        logger.error(f"Update hours error: {str(e)}")
        flash('An error occurred while updating hours.')

    return redirect(url_for('admin_panel'))

@app.route('/edit_firefighter', methods=['POST'])
def edit_firefighter():
    """Edit firefighter information"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        fireman_number = request.form['fireman_number']
        new_fireman_number = request.form['new_fireman_number']
        new_full_name = request.form['full_name']

        db_helpers.update_firefighter(fireman_number, new_fireman_number, new_full_name)

        flash('Firefighter information updated successfully!')
        logger.info(f"Firefighter edited: {new_full_name}")

    except Exception as e:
        logger.error(f"Edit firefighter error: {str(e)}")
        flash('An error occurred while updating firefighter information.')

    return redirect(url_for('admin_panel'))

@app.route('/delete_firefighter', methods=['POST'])
def delete_firefighter():
    """Delete a firefighter"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        fireman_number = request.form['fireman_number']

        firefighter = db_helpers.get_firefighter_by_number(fireman_number)

        if firefighter:
            db_helpers.delete_firefighter(fireman_number)
            flash(f'Firefighter {firefighter["full_name"]} has been deleted successfully!')
            logger.info(f"Firefighter deleted: {firefighter['full_name']}")
        else:
            flash('Firefighter not found!')

    except Exception as e:
        logger.error(f"Delete firefighter error: {str(e)}")
        flash('An error occurred while deleting the firefighter.')

    return redirect(url_for('admin_panel'))

@app.route('/add_category', methods=['POST'])
def add_category():
    """Add a new activity category"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        new_category = request.form['new_category']

        result = db_helpers.create_category(new_category)

        if result:
            flash(f'Category "{new_category}" added successfully!')
            logger.info(f"New category added: {new_category}")
        else:
            flash('Invalid or duplicate category!')

    except Exception as e:
        logger.error(f"Add category error: {str(e)}")
        flash('An error occurred while adding the category.')

    return redirect(url_for('admin_panel'))

@app.route('/remove_category', methods=['POST'])
def remove_category():
    """Remove an activity category"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        category_to_remove = request.form['category_to_remove']

        db_helpers.delete_category(category_to_remove)

        flash(f'Category "{category_to_remove}" removed successfully!')
        logger.info(f"Category removed: {category_to_remove}")

    except Exception as e:
        logger.error(f"Remove category error: {str(e)}")
        flash('An error occurred while removing the category.')

    return redirect(url_for('admin_panel'))

@app.route('/delete_log', methods=['POST'])
def delete_log():
    """Delete a specific log entry"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        log_id = int(request.form['log_id'])

        success, message = db_helpers.delete_log_by_id(log_id)

        if success:
            flash('Log entry deleted successfully!')
            logger.info(f"Log ID {log_id} deleted")
        else:
            flash(f'Error: {message}')

    except Exception as e:
        logger.error(f"Delete log error: {str(e)}", exc_info=True)
        flash('An error occurred while deleting the log.')

    return redirect(url_for('admin_panel'))

# =====================================================
# USER MANAGEMENT ROUTES
# =====================================================

@app.route('/admin/users')
@require_permission('user_management')
def user_management():
    """User management page - admin only"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        users = db_helpers.get_all_users()
        current_user_id = session.get('user_id')  # Will add this to session in login update
        return render_template('user_management.html', users=users, current_user_id=current_user_id, feature_areas=FEATURE_AREAS)
    except Exception as e:
        logger.error(f"User management error: {str(e)}", exc_info=True)
        flash('Error loading user management page.')
        return redirect(url_for('admin'))

@app.route('/admin/users/add', methods=['POST'])
def add_user():
    """Create a new user - admin only"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        username = request.form['username'].strip()
        full_name = request.form['full_name'].strip()
        email = request.form.get('email', '').strip() or None
        account_type = request.form.get('account_type', 'admin')
        role = 'admin' if account_type == 'admin' else 'viewer'
        permissions = ','.join(key for key, _ in FEATURE_AREAS if request.form.get(f'area_{key}'))
        password = request.form['password']

        # Validate inputs
        if not username or not full_name or not password:
            flash('Username, full name, and password are required!')
            return redirect(url_for('user_management'))

        # Hash the password
        password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

        # Create the user
        created_by = session.get('user_id')  # Will add this to session in login update
        success, user_id, message = db_helpers.create_user(
            username=username,
            full_name=full_name,
            password_hash=password_hash,
            role=role,
            email=email,
            permissions=permissions,
            created_by=created_by
        )

        if success:
            flash(f'User "{username}" created successfully! They must change their password on first login.')
            logger.info(f"New user created: {username} ({role}) by user_id={created_by}")

            if email:
                try:
                    send_new_user_email(email, username, full_name, password)
                    flash(f'Login details emailed to {email}.')
                except Exception as e:
                    logger.error(f"New user email failed for {username}: {str(e)}")
                    flash(f'User created, but the login email could not be sent ({e}). Share the password with them directly.')
        else:
            flash(f'Error creating user: {message}')

    except Exception as e:
        logger.error(f"Add user error: {str(e)}", exc_info=True)
        flash('An error occurred while creating the user.')

    return redirect(url_for('user_management'))

@app.route('/admin/users/deactivate', methods=['POST'])
def deactivate_user():
    """Deactivate a user - admin only"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Not logged in'}), 401

    try:
        user_id = int(request.form['user_id'])
        current_user_id = session.get('user_id')

        # Prevent deactivating yourself
        if user_id == current_user_id:
            return jsonify({'success': False, 'error': 'Cannot deactivate your own account'}), 400

        success, message = db_helpers.delete_user(user_id)

        if success:
            logger.info(f"User {user_id} deactivated by user_id={current_user_id}")
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': message}), 400

    except Exception as e:
        logger.error(f"Deactivate user error: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/admin/users/edit', methods=['POST'])
def edit_user():
    """Edit a user - admin only"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        user_id = int(request.form['user_id'])
        full_name = request.form['full_name'].strip()
        email = request.form.get('email', '').strip() or None
        username = request.form['username'].strip()
        new_password = request.form.get('new_password', '').strip()
        confirm_password = request.form.get('confirm_password', '').strip()
        account_type = request.form.get('account_type', 'admin')
        checked_areas = [key for key, _ in FEATURE_AREAS if request.form.get(f'area_{key}')]

        if not username or not full_name:
            flash('Username and full name are required!')
            return redirect(url_for('user_management'))

        if account_type not in ('admin', 'limited'):
            flash('Invalid account type')
            return redirect(url_for('user_management'))

        if account_type != 'admin' and user_id == session.get('user_id'):
            flash("You can't remove your own administrator access.")
            return redirect(url_for('user_management'))

        role = 'admin' if account_type == 'admin' else 'viewer'
        permissions = ','.join(checked_areas)

        success, message = db_helpers.update_user(
            user_id,
            username=username,
            full_name=full_name,
            email=email,
            role=role,
            permissions=permissions
        )

        if not success:
            flash(f'Error updating user: {message}')
            return redirect(url_for('user_management'))

        if new_password:
            if len(new_password) < 8:
                flash('Password must be at least 8 characters!')
                return redirect(url_for('user_management'))
            if new_password != confirm_password:
                flash('Passwords do not match!')
                return redirect(url_for('user_management'))
            password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            db_helpers.update_user_password(user_id, password_hash)
            db_helpers.update_user(user_id, must_change_password=1)

        flash(f'User "{username}" updated successfully!')
        logger.info(f"User {user_id} updated by user_id={session.get('user_id')}")

    except Exception as e:
        logger.error(f"Edit user error: {str(e)}", exc_info=True)
        flash('An error occurred while updating the user.')

    return redirect(url_for('user_management'))

@app.route('/user/change-password', methods=['GET', 'POST'])
def change_password():
    """Change password page - allows users to change their own password"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    user_id = session.get('user_id')
    user = db_helpers.get_user_by_username(session.get('username'))
    must_change = user.get('must_change_password', False) if user else False

    if request.method == 'GET':
        return render_template('change_password.html', must_change=must_change)

    # POST - process password change
    try:
        new_password = request.form['new_password']
        confirm_password = request.form['confirm_password']

        # Validate passwords match
        if new_password != confirm_password:
            flash('New passwords do not match!')
            return redirect(url_for('change_password'))

        # Validate password length
        if len(new_password) < 8:
            flash('Password must be at least 8 characters!')
            return redirect(url_for('change_password'))

        # If not must_change, verify current password
        if not must_change:
            current_password = request.form.get('current_password')
            if not current_password:
                flash('Current password is required!')
                return redirect(url_for('change_password'))

            # Verify current password
            if not bcrypt.checkpw(current_password.encode('utf-8'), user['password_hash'].encode('utf-8')):
                flash('Current password is incorrect!')
                return redirect(url_for('change_password'))

        # Hash new password
        new_password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

        # Update password
        success, message = db_helpers.update_user_password(user_id, new_password_hash)

        if success:
            flash('Password changed successfully!')
            logger.info(f"Password changed for user_id={user_id}")
            return redirect(url_for('admin_panel'))
        else:
            flash(f'Error changing password: {message}')
            return redirect(url_for('change_password'))

    except Exception as e:
        logger.error(f"Change password error: {str(e)}", exc_info=True)
        flash('An error occurred while changing your password.')
        return redirect(url_for('change_password'))

@app.route('/clear_all_logs', methods=['POST'])
def clear_all_logs():
    """Clear all logs and reset hours"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        db_helpers.clear_all_logs()
        flash('All logs and hours have been cleared successfully!')
        logger.info("All logs cleared")

    except Exception as e:
        logger.error(f"Clear logs error: {str(e)}")
        flash('An error occurred while clearing logs.')

    return redirect(url_for('admin_panel'))

@app.route('/export_data')
def export_data():
    """Export firefighter time logs to CSV (formatted for payroll)"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        # Get month and year from query parameters
        month = request.args.get('month')
        year = request.args.get('year')

        output = StringIO()
        cw = csv.writer(output)

        # Header row
        if month and year:
            month_name = datetime(int(year), int(month), 1).strftime('%B %Y')
            cw.writerow([f'PAYROLL REPORT - {month_name}'])
        else:
            cw.writerow(['PAYROLL REPORT - ALL TIME'])
        cw.writerow([])  # Blank row

        firefighters = db_helpers.get_all_firefighters()

        for ff in firefighters:
            logs = db_helpers.get_firefighter_logs(ff['fireman_number'])

            # Filter logs by month/year if specified
            filtered_logs = []
            month_total = 0

            for log in logs:
                if log['time_in']:
                    time_in = datetime.fromisoformat(log['time_in'])

                    # Filter by month and year if provided
                    if month and year:
                        if time_in.month != int(month) or time_in.year != int(year):
                            continue

                    filtered_logs.append(log)
                    month_total += log.get('hours_worked', 0) or 0

            # Only show firefighter if they have logs in this period
            if filtered_logs:
                # Firefighter header
                cw.writerow([f"FIREFIGHTER #{ff['fireman_number']} - {ff['full_name']}"])
                cw.writerow(['Date', 'Time In', 'Time Out', 'Activity', 'Hours Worked'])

                # Individual log entries
                for log in filtered_logs:
                    time_in_dt = datetime.fromisoformat(log['time_in']) if log['time_in'] else None
                    time_out_dt = datetime.fromisoformat(log['time_out']) if log['time_out'] else None

                    date_str = time_in_dt.strftime('%Y-%m-%d') if time_in_dt else ''
                    time_in_str = time_in_dt.strftime('%I:%M %p') if time_in_dt else ''
                    time_out_str = time_out_dt.strftime('%I:%M %p') if time_out_dt else 'Still clocked in'
                    hours = f"{log.get('hours_worked', 0):.2f}" if log.get('hours_worked') else '0.00'

                    cw.writerow([
                        date_str,
                        time_in_str,
                        time_out_str,
                        log['type'],
                        hours
                    ])

                # Subtotal for this firefighter
                cw.writerow(['', '', '', 'TOTAL HOURS:', f"{month_total:.2f}"])
                cw.writerow([])  # Blank row between firefighters

        output.seek(0)

        # Generate filename
        if month and year:
            filename = f'payroll_{year}_{int(month):02d}.csv'
        else:
            filename = 'payroll_all_time.csv'

        return send_file(
            BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"Export error: {str(e)}")
        flash('An error occurred during export.')
        return redirect(url_for('admin_panel'))

@app.route('/export_inspections')
def export_inspections():
    """Export vehicle inspection logs to CSV"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        # Get query parameters
        month_param = request.args.get('month')  # Format: YYYY-MM from HTML month input
        month = request.args.get('month') if not month_param or '-' in month_param else request.args.get('month')
        year = request.args.get('year')
        week = request.args.get('week')  # 'current' for current week

        output = StringIO()
        cw = csv.writer(output)

        # Determine date range for filtering
        start_date = None
        end_date = None
        title_suffix = 'ALL TIME'
        filename_suffix = 'all_time'

        if week == 'current':
            # Get current week (Sunday to Saturday)
            now = datetime.now(central)
            # Calculate days since Sunday (0=Monday, 6=Sunday in weekday())
            days_since_sunday = (now.weekday() + 1) % 7
            start_date = (now - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_date = start_date + timedelta(days=6, hours=23, minutes=59, seconds=59)
            title_suffix = f'WEEK OF {start_date.strftime("%B %d, %Y")}'
            filename_suffix = f'week_{start_date.strftime("%Y_%m_%d")}'
        elif month_param and '-' in month_param:
            # Handle YYYY-MM format from HTML month input
            year_val, month_val = month_param.split('-')
            title_suffix = datetime(int(year_val), int(month_val), 1).strftime('%B %Y')
            filename_suffix = f'{year_val}_{month_val}'
            month = month_val
            year = year_val
        elif month and year:
            title_suffix = datetime(int(year), int(month), 1).strftime('%B %Y')
            filename_suffix = f'{year}_{int(month):02d}'

        # Header row
        cw.writerow([f'VEHICLE INSPECTION REPORT - {title_suffix}'])
        cw.writerow([])
        cw.writerow(['Vehicle Code', 'Vehicle Name', 'Inspection Date', 'Inspector', 'Result', 'Notes'])

        vehicles = db_helpers.get_all_vehicles()

        for vehicle in vehicles:
            history = db_helpers.get_vehicle_inspection_history(vehicle['id'], limit=1000)

            for inspection in history:
                inspection_date = datetime.fromisoformat(inspection['date'])

                # Filter by date range
                if week == 'current':
                    if not (start_date <= inspection_date <= end_date):
                        continue
                elif month and year:
                    if inspection_date.month != int(month) or inspection_date.year != int(year):
                        continue

                date_str = inspection_date.strftime('%Y-%m-%d %I:%M %p')
                result = 'PASSED' if inspection['passed'] else 'FAILED'

                # Compile all notes: additional notes + any item-specific notes
                all_notes = []
                if inspection.get('notes'):
                    all_notes.append(inspection['notes'])

                # Get detailed inspection results to find any item notes
                details = db_helpers.get_inspection_details(inspection['id'])
                item_notes = []
                for detail in details:
                    if detail.get('notes'):
                        item_notes.append(f"{detail['description']}: {detail['notes']}")

                if item_notes:
                    all_notes.extend(item_notes)

                combined_notes = '; '.join(all_notes) if all_notes else ''

                cw.writerow([
                    vehicle.get('vehicle_code', vehicle.get('code', 'N/A')),
                    vehicle['name'],
                    date_str,
                    inspection['inspector'],
                    result,
                    combined_notes
                ])

        output.seek(0)

        # Generate filename
        filename = f'inspections_{filename_suffix}.csv'

        return send_file(
            BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"Inspection export error: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        flash(f'An error occurred during inspection export: {str(e)}')
        return redirect(url_for('admin_panel'))

@app.route('/export_data_pdf')
def export_data_pdf():
    """Export firefighter time logs to PDF (formatted for payroll)"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        month = request.args.get('month')
        year = request.args.get('year')

        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), topMargin=0.5*inch, bottomMargin=0.5*inch)
        elements = []
        styles = getSampleStyleSheet()

        # Title
        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=TA_CENTER, fontSize=16, spaceAfter=20)
        if month and year:
            month_name = datetime(int(year), int(month), 1).strftime('%B %Y')
            title = Paragraph(f"<b>PAYROLL REPORT - {month_name}</b>", title_style)
        else:
            title = Paragraph("<b>PAYROLL REPORT - ALL TIME</b>", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.25*inch))

        firefighters = db_helpers.get_all_firefighters()

        for ff in firefighters:
            logs = db_helpers.get_firefighter_logs(ff['fireman_number'])
            filtered_logs = []
            month_total = 0

            for log in logs:
                if log['time_in']:
                    time_in = datetime.fromisoformat(log['time_in'])
                    if month and year:
                        if time_in.month != int(month) or time_in.year != int(year):
                            continue
                    filtered_logs.append(log)
                    month_total += log.get('hours_worked', 0) or 0

            if filtered_logs:
                # Firefighter header
                ff_header = Paragraph(f"<b>FIREFIGHTER #{ff['fireman_number']} - {ff['full_name']}</b>", styles['Heading2'])
                elements.append(ff_header)
                elements.append(Spacer(1, 0.1*inch))

                # Table data
                data = [['Date', 'Time In', 'Time Out', 'Activity', 'Hours Worked']]
                for log in filtered_logs:
                    time_in_dt = datetime.fromisoformat(log['time_in']) if log['time_in'] else None
                    time_out_dt = datetime.fromisoformat(log['time_out']) if log['time_out'] else None
                    date_str = time_in_dt.strftime('%Y-%m-%d') if time_in_dt else ''
                    time_in_str = time_in_dt.strftime('%I:%M %p') if time_in_dt else ''
                    time_out_str = time_out_dt.strftime('%I:%M %p') if time_out_dt else 'Still clocked in'
                    hours = f"{log.get('hours_worked', 0):.2f}" if log.get('hours_worked') else '0.00'
                    data.append([date_str, time_in_str, time_out_str, log['type'], hours])

                # Total row
                data.append(['', '', '', 'TOTAL HOURS:', f"{month_total:.2f}"])

                table = Table(data, colWidths=[1.5*inch, 1.2*inch, 1.2*inch, 1.5*inch, 1.2*inch])
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 10),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                    ('BACKGROUND', (0, -1), (-1, -1), colors.lightgrey),
                    ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black)
                ]))
                elements.append(table)
                elements.append(Spacer(1, 0.3*inch))

        doc.build(elements)
        buffer.seek(0)

        if month and year:
            filename = f'payroll_{year}_{int(month):02d}.pdf'
        else:
            filename = 'payroll_all_time.pdf'

        return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=filename)

    except Exception as e:
        logger.error(f"PDF Export error: {str(e)}")
        flash('An error occurred during PDF export.')
        return redirect(url_for('admin_panel'))

@app.route('/export_inspections_pdf')
def export_inspections_pdf():
    """Export vehicle inspection logs to PDF"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        month_param = request.args.get('month')  # Format: YYYY-MM from HTML month input
        month = request.args.get('month') if not month_param or '-' in month_param else request.args.get('month')
        year = request.args.get('year')
        week = request.args.get('week')  # 'current' for current week

        # Determine date range for filtering
        start_date = None
        end_date = None
        title_suffix = 'ALL TIME'
        filename_suffix = 'all_time'

        if week == 'current':
            # Get current week (Sunday to Saturday)
            now = datetime.now(central)
            days_since_sunday = (now.weekday() + 1) % 7
            start_date = (now - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_date = start_date + timedelta(days=6, hours=23, minutes=59, seconds=59)
            title_suffix = f'WEEK OF {start_date.strftime("%B %d, %Y")}'
            filename_suffix = f'week_{start_date.strftime("%Y_%m_%d")}'
        elif month_param and '-' in month_param:
            # Handle YYYY-MM format from HTML month input
            year_val, month_val = month_param.split('-')
            title_suffix = datetime(int(year_val), int(month_val), 1).strftime('%B %Y')
            filename_suffix = f'{year_val}_{month_val}'
            month = month_val
            year = year_val
        elif month and year:
            title_suffix = datetime(int(year), int(month), 1).strftime('%B %Y')
            filename_suffix = f'{year}_{int(month):02d}'

        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), topMargin=0.5*inch, bottomMargin=0.5*inch)
        elements = []
        styles = getSampleStyleSheet()

        # Title
        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=TA_CENTER, fontSize=16, spaceAfter=20)
        title = Paragraph(f"<b>VEHICLE INSPECTION REPORT - {title_suffix}</b>", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.25*inch))

        data = [['Vehicle Code', 'Vehicle Name', 'Inspection Date', 'Inspector', 'Result', 'Notes']]

        vehicles = db_helpers.get_all_vehicles()
        for vehicle in vehicles:
            history = db_helpers.get_vehicle_inspection_history(vehicle['id'], limit=1000)
            for insp in history:
                insp_date = datetime.fromisoformat(insp['date'])

                # Filter by date range
                if week == 'current':
                    if not (start_date <= insp_date <= end_date):
                        continue
                elif month and year:
                    if insp_date.month != int(month) or insp_date.year != int(year):
                        continue

                date_str = insp_date.strftime('%Y-%m-%d %I:%M %p')
                result = 'PASSED' if insp['passed'] else 'FAILED'

                # Compile all notes: additional notes + any item-specific notes
                all_notes = []
                if insp.get('notes'):
                    all_notes.append(insp['notes'])

                # Get detailed inspection results to find any item notes
                details = db_helpers.get_inspection_details(insp['id'])
                item_notes = []
                for detail in details:
                    if detail.get('notes'):
                        item_notes.append(f"{detail['description']}: {detail['notes']}")

                if item_notes:
                    all_notes.extend(item_notes)

                combined_notes = '; '.join(all_notes) if all_notes else ''

                # Wrap notes in Paragraph for better text wrapping in PDF
                notes_para = Paragraph(combined_notes, styles['Normal']) if combined_notes else ''

                data.append([
                    vehicle.get('vehicle_code', vehicle.get('code', 'N/A')),
                    vehicle['name'],
                    date_str,
                    insp.get('inspector', 'N/A'),
                    result,
                    notes_para
                ])

        if len(data) > 1:
            # Adjust column widths - give more space to notes column
            table = Table(data, colWidths=[0.9*inch, 1.2*inch, 1.8*inch, 1.3*inch, 0.7*inch, 3.6*inch])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('ALIGN', (5, 1), (5, -1), 'LEFT'),  # Left-align notes column
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('FONTSIZE', (0, 1), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                ('TOPPADDING', (0, 1), (-1, -1), 6),
                ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
                ('LEFTPADDING', (5, 1), (5, -1), 6),
                ('RIGHTPADDING', (5, 1), (5, -1), 6),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            elements.append(table)
        else:
            elements.append(Paragraph("No inspections found for this period.", styles['Normal']))

        doc.build(elements)
        buffer.seek(0)

        filename = f'inspections_{filename_suffix}.pdf'

        return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=filename)

    except Exception as e:
        logger.error(f"Inspection PDF export error: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        flash(f'An error occurred during PDF export: {str(e)}')
        return redirect(url_for('admin_panel'))

@app.route('/export_checklist_items')
def export_checklist_items():
    """Export checklist items to CSV"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        output = StringIO()
        cw = csv.writer(output)

        cw.writerow(['INSPECTION CHECKLIST ITEMS'])
        cw.writerow([])
        cw.writerow(['ID', 'Description', 'Category', 'Display Order', 'Active'])

        items = db_helpers.get_all_checklist_items()
        for item in items:
            cw.writerow([
                item['id'],
                item['description'],
                item['category'] or 'General',
                item['display_order'],
                'Yes' if item['is_active'] else 'No'
            ])

        output.seek(0)
        filename = f'checklist_items_{datetime.now().strftime("%Y%m%d")}.csv'

        return send_file(
            BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"Checklist export error: {str(e)}")
        flash('An error occurred during export.')
        return redirect(url_for('manage_checklist_items'))

@app.route('/export_checklist_items_pdf')
def export_checklist_items_pdf():
    """Export checklist items to PDF"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.5*inch, bottomMargin=0.5*inch)
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=TA_CENTER, fontSize=16, spaceAfter=20)
        title = Paragraph("<b>INSPECTION CHECKLIST ITEMS</b>", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.25*inch))

        data = [['ID', 'Description', 'Category', 'Order', 'Active']]

        items = db_helpers.get_all_checklist_items()
        for item in items:
            data.append([
                str(item['id']),
                item['description'][:60],
                item['category'] or 'General',
                str(item['display_order']),
                'Yes' if item['is_active'] else 'No'
            ])

        table = Table(data, colWidths=[0.5*inch, 4*inch, 1.2*inch, 0.7*inch, 0.7*inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),
            ('ALIGN', (3, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('FONTSIZE', (0, 1), (-1, -1), 9),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        elements.append(table)

        doc.build(elements)
        buffer.seek(0)

        filename = f'checklist_items_{datetime.now().strftime("%Y%m%d")}.pdf'
        return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=filename)

    except Exception as e:
        logger.error(f"Checklist PDF export error: {str(e)}")
        flash('An error occurred during PDF export.')
        return redirect(url_for('manage_checklist_items'))

@app.route('/export_vehicles')
def export_vehicles():
    """Export vehicles to CSV"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        output = StringIO()
        cw = csv.writer(output)

        cw.writerow(['VEHICLE FLEET INVENTORY'])
        cw.writerow([])
        cw.writerow(['Code', 'Name', 'Type', 'Year', 'Make', 'Model', 'VIN', 'License Plate', 'Status', 'Notes'])

        vehicles = db_helpers.get_all_vehicles(include_inactive=True)
        for vehicle in vehicles:
            cw.writerow([
                vehicle['vehicle_code'],
                vehicle['name'],
                vehicle['vehicle_type'] or '',
                vehicle.get('year', ''),
                vehicle.get('make', ''),
                vehicle.get('model', ''),
                vehicle.get('vin', ''),
                vehicle.get('license_plate', ''),
                vehicle['status'],
                vehicle.get('notes', '')
            ])

        output.seek(0)
        filename = f'vehicles_{datetime.now().strftime("%Y%m%d")}.csv'

        return send_file(
            BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"Vehicle CSV export error: {str(e)}", exc_info=True)
        flash(f'An error occurred during CSV export: {str(e)}')
        return redirect(url_for('manage_vehicles'))

@app.route('/export_vehicles_pdf')
def export_vehicles_pdf():
    """Export vehicles to PDF"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), topMargin=0.5*inch, bottomMargin=0.5*inch)
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=TA_CENTER, fontSize=16, spaceAfter=20)
        title = Paragraph("<b>VEHICLE FLEET INVENTORY</b>", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.25*inch))

        data = [['Code', 'Name', 'Type', 'Year', 'Make', 'Model', 'VIN', 'Plate', 'Status']]

        vehicles = db_helpers.get_all_vehicles(include_inactive=True)
        for vehicle in vehicles:
            data.append([
                vehicle['vehicle_code'],
                vehicle['name'],
                vehicle['vehicle_type'] or '',
                str(vehicle.get('year', '')),
                vehicle.get('make', ''),
                vehicle.get('model', ''),
                vehicle.get('vin', '')[:10] + '...' if vehicle.get('vin') else '',
                vehicle.get('license_plate', ''),
                vehicle['status']
            ])

        table = Table(data, colWidths=[0.7*inch, 1.2*inch, 1*inch, 0.7*inch, 1*inch, 1*inch, 1.3*inch, 1*inch, 0.8*inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('FONTSIZE', (0, 1), (-1, -1), 9),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        elements.append(table)

        doc.build(elements)
        buffer.seek(0)

        filename = f'vehicles_{datetime.now().strftime("%Y%m%d")}.pdf'
        return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=filename)

    except Exception as e:
        logger.error(f"Vehicle PDF export error: {str(e)}", exc_info=True)
        flash(f'An error occurred during PDF export: {str(e)}')
        return redirect(url_for('manage_vehicles'))

@app.route('/export_station_inventory/<int:station_id>')
def export_station_inventory(station_id):
    """Export station inventory to CSV"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        station = db_helpers.get_station_by_id(station_id) if hasattr(db_helpers, 'get_station_by_id') else None
        if not station:
            stations = db_helpers.get_all_stations()
            station = next((s for s in stations if s['id'] == station_id), None)

        if not station:
            flash('Station not found!')
            return redirect(url_for('inventory_menu'))

        output = StringIO()
        cw = csv.writer(output)

        cw.writerow([f'COMPLETE STATION INVENTORY - {station["name"]}'])
        cw.writerow(['Includes station building and all vehicles'])
        cw.writerow([])

        grand_total = 0

        # Station building inventory
        cw.writerow(['=== STATION BUILDING INVENTORY ==='])
        cw.writerow(['Item Name', 'Category', 'Quantity', 'Unit', 'Cost Per Unit', 'Total Value', 'Location', 'Last Checked'])

        inventory = db_helpers.get_station_inventory(station_id)
        station_total = 0
        for item in inventory:
            cost_per_unit = item.get('cost_per_unit', 0) or 0
            quantity = item.get('quantity', 0) or 0
            item_value = cost_per_unit * quantity
            station_total += item_value

            cw.writerow([
                item.get('name', ''),
                item.get('category', ''),
                quantity,
                item.get('unit_of_measure', ''),
                f"${cost_per_unit:.2f}",
                f"${item_value:.2f}",
                station['name'],
                item.get('last_checked', '')
            ])

        cw.writerow(['', '', '', '', 'STATION SUBTOTAL:', f"${station_total:.2f}", '', ''])
        cw.writerow([])
        grand_total += station_total

        # Vehicle inventories
        vehicles = db_helpers.get_vehicles_by_station(station_id)
        for vehicle in vehicles:
            cw.writerow([f'=== {vehicle["name"]} ({vehicle["vehicle_code"]}) ==='])
            cw.writerow(['Item Name', 'Category', 'Size', 'Quantity', 'Unit', 'Cost Per Unit', 'Total Value', 'Location', 'Last Checked'])

            vehicle_inventory = db_helpers.get_vehicle_inventory(vehicle['id'])
            vehicle_total = 0
            for item in vehicle_inventory:
                cost_per_unit = item.get('cost_per_unit', 0) or 0
                quantity = item.get('quantity', 0) or 0
                item_value = cost_per_unit * quantity
                vehicle_total += item_value

                cw.writerow([
                    item.get('name', ''),
                    item.get('category', ''),
                    item.get('size', ''),
                    quantity,
                    item.get('unit_of_measure', ''),
                    f"${cost_per_unit:.2f}",
                    f"${item_value:.2f}",
                    f'{vehicle["name"]} (Truck)',
                    item.get('last_checked', '')
                ])

            cw.writerow(['', '', '', '', '', f'{vehicle["name"]} SUBTOTAL:', f"${vehicle_total:.2f}", '', ''])
            cw.writerow([])
            grand_total += vehicle_total

        # Grand total
        cw.writerow(['', '', '', '', 'GRAND TOTAL (STATION + ALL VEHICLES):', f"${grand_total:.2f}", '', ''])

        output.seek(0)
        filename = f'station_{station_id}_inventory_{datetime.now().strftime("%Y%m%d")}.csv'

        return send_file(
            BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"Station inventory CSV export error: {str(e)}", exc_info=True)
        flash(f'An error occurred during CSV export: {str(e)}')
        return redirect(url_for('station_inventory', station_id=station_id))

@app.route('/export_station_inventory_pdf/<int:station_id>')
def export_station_inventory_pdf(station_id):
    """Export station inventory to PDF"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        station = db_helpers.get_station_by_id(station_id) if hasattr(db_helpers, 'get_station_by_id') else None
        if not station:
            stations = db_helpers.get_all_stations()
            station = next((s for s in stations if s['id'] == station_id), None)

        if not station:
            flash('Station not found!')
            return redirect(url_for('inventory_menu'))

        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), topMargin=0.5*inch, bottomMargin=0.5*inch)
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=TA_CENTER, fontSize=16, spaceAfter=20)
        title = Paragraph(f"<b>COMPLETE STATION INVENTORY - {station['name']}</b>", title_style)
        subtitle_style = ParagraphStyle('Subtitle', parent=styles['Normal'], alignment=TA_CENTER, fontSize=12, spaceAfter=20)
        subtitle = Paragraph("<i>Includes station building and all vehicles</i>", subtitle_style)
        elements.append(title)
        elements.append(subtitle)
        elements.append(Spacer(1, 0.25*inch))

        grand_total = 0

        # Station building inventory
        station_header = Paragraph("<b>STATION BUILDING INVENTORY</b>", styles['Heading2'])
        elements.append(station_header)
        elements.append(Spacer(1, 0.1*inch))

        data = [['Item Name', 'Category', 'Qty', 'Unit', 'Cost', 'Value']]
        inventory = db_helpers.get_station_inventory(station_id)
        station_total = 0
        for item in inventory:
            cost_per_unit = item.get('cost_per_unit', 0) or 0
            quantity = item.get('quantity', 0) or 0
            item_value = cost_per_unit * quantity
            station_total += item_value

            data.append([
                (item.get('name') or '')[:30],
                (item.get('category') or '')[:15],
                str(quantity),
                (item.get('unit_of_measure') or '')[:8],
                f"${cost_per_unit:.2f}",
                f"${item_value:.2f}"
            ])

        if len(data) > 1:
            data.append(['', '', '', '', 'SUBTOTAL:', f"${station_total:.2f}"])
            table = Table(data, colWidths=[2.5*inch, 1.5*inch, 0.7*inch, 0.8*inch, 1*inch, 1.2*inch])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('FONTSIZE', (0, 1), (-1, -1), 9),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                ('BACKGROUND', (0, -1), (-1, -1), colors.lightgrey),
                ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            elements.append(table)
            grand_total += station_total

        elements.append(Spacer(1, 0.3*inch))

        # Vehicle inventories
        vehicles = db_helpers.get_vehicles_by_station(station_id)
        for vehicle in vehicles:
            vehicle_header = Paragraph(f"<b>{vehicle['name']} ({vehicle['vehicle_code']})</b>", styles['Heading2'])
            elements.append(vehicle_header)
            elements.append(Spacer(1, 0.1*inch))

            data = [['Item Name', 'Category', 'Size', 'Qty', 'Unit', 'Cost', 'Value']]
            vehicle_inventory = db_helpers.get_vehicle_inventory(vehicle['id'])
            vehicle_total = 0
            for item in vehicle_inventory:
                cost_per_unit = item.get('cost_per_unit', 0) or 0
                quantity = item.get('quantity', 0) or 0
                item_value = cost_per_unit * quantity
                vehicle_total += item_value

                data.append([
                    (item.get('name') or '')[:30],
                    (item.get('category') or '')[:15],
                    item.get('size', ''),
                    str(quantity),
                    (item.get('unit_of_measure') or '')[:8],
                    f"${cost_per_unit:.2f}",
                    f"${item_value:.2f}"
                ])

            if len(data) > 1:
                data.append(['', '', '', '', '', 'SUBTOTAL:', f"${vehicle_total:.2f}"])
                table = Table(data, colWidths=[2.5*inch, 1.3*inch, 0.8*inch, 0.6*inch, 0.8*inch, 1*inch, 1.2*inch])
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 10),
                    ('FONTSIZE', (0, 1), (-1, -1), 9),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                    ('BACKGROUND', (0, -1), (-1, -1), colors.lightgrey),
                    ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black)
                ]))
                elements.append(table)
                grand_total += vehicle_total
            else:
                elements.append(Paragraph("<i>No inventory items on this vehicle</i>", styles['Normal']))

            elements.append(Spacer(1, 0.3*inch))

        # Grand total
        grand_total_para = Paragraph(f"<b>GRAND TOTAL (STATION + ALL VEHICLES): ${grand_total:.2f}</b>", styles['Heading2'])
        elements.append(grand_total_para)

        doc.build(elements)
        buffer.seek(0)

        filename = f'station_{station_id}_inventory_{datetime.now().strftime("%Y%m%d")}.pdf'
        return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=filename)

    except Exception as e:
        logger.error(f"Station inventory PDF export error: {str(e)}", exc_info=True)
        flash(f'An error occurred during PDF export: {str(e)}')
        return redirect(url_for('station_inventory', station_id=station_id))

@app.route('/export_vehicle_inventory/<int:vehicle_id>')
def export_vehicle_inventory(vehicle_id):
    """Export vehicle inventory to CSV"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
        if not vehicle:
            flash('Vehicle not found!')
            return redirect(url_for('inventory_menu'))

        output = StringIO()
        cw = csv.writer(output)

        cw.writerow([f'VEHICLE INVENTORY - {vehicle["name"]} ({vehicle["code"]})'])
        cw.writerow([])
        cw.writerow(['Item Name', 'Category', 'Size', 'Quantity', 'Unit', 'Cost Per Unit', 'Total Value', 'Last Checked'])

        inventory = db_helpers.get_vehicle_inventory(vehicle_id)
        total_value = 0
        for item in inventory:
            cost_per_unit = item.get('cost_per_unit', 0) or 0
            quantity = item.get('quantity', 0) or 0
            item_value = cost_per_unit * quantity
            total_value += item_value

            cw.writerow([
                item.get('name', ''),
                item.get('category', ''),
                item.get('size', ''),
                quantity,
                item.get('unit_of_measure', ''),
                f"${cost_per_unit:.2f}",
                f"${item_value:.2f}",
                item.get('last_checked', '')
            ])

        # Add total row
        cw.writerow([])
        cw.writerow(['', '', '', '', '', 'TOTAL VALUE:', f"${total_value:.2f}", ''])

        output.seek(0)
        filename = f'vehicle_{vehicle_id}_inventory_{datetime.now().strftime("%Y%m%d")}.csv'

        return send_file(
            BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"Vehicle inventory CSV export error: {str(e)}", exc_info=True)
        flash(f'An error occurred during CSV export: {str(e)}')
        return redirect(url_for('vehicle_inventory', vehicle_id=vehicle_id))

@app.route('/export_vehicle_inventory_pdf/<int:vehicle_id>')
def export_vehicle_inventory_pdf(vehicle_id):
    """Export vehicle inventory to PDF"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
        if not vehicle:
            flash('Vehicle not found!')
            return redirect(url_for('inventory_menu'))

        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), topMargin=0.5*inch, bottomMargin=0.5*inch)
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=TA_CENTER, fontSize=16, spaceAfter=20)
        title = Paragraph(f"<b>VEHICLE INVENTORY - {vehicle['name']} ({vehicle['code']})</b>", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.25*inch))

        data = [['Item Name', 'Category', 'Size', 'Qty', 'Unit', 'Cost', 'Value']]

        inventory = db_helpers.get_vehicle_inventory(vehicle_id)
        total_value = 0
        for item in inventory:
            cost_per_unit = item.get('cost_per_unit', 0) or 0
            quantity = item.get('quantity', 0) or 0
            item_value = cost_per_unit * quantity
            total_value += item_value

            data.append([
                (item.get('name') or '')[:30],
                (item.get('category') or '')[:15],
                item.get('size', ''),
                str(quantity),
                (item.get('unit_of_measure') or '')[:8],
                f"${cost_per_unit:.2f}",
                f"${item_value:.2f}"
            ])

        # Add total row
        if len(data) > 1:
            data.append(['', '', '', '', '', 'TOTAL:', f"${total_value:.2f}"])

        if len(data) > 1:
            table = Table(data, colWidths=[2.5*inch, 1.3*inch, 0.8*inch, 0.6*inch, 0.8*inch, 1*inch, 1.2*inch])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('FONTSIZE', (0, 1), (-1, -1), 9),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                ('BACKGROUND', (0, -1), (-1, -1), colors.lightgrey),
                ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            elements.append(table)
        else:
            elements.append(Paragraph("No inventory items found for this vehicle.", styles['Normal']))

        doc.build(elements)
        buffer.seek(0)

        filename = f'vehicle_{vehicle_id}_inventory_{datetime.now().strftime("%Y%m%d")}.pdf'
        return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=filename)

    except Exception as e:
        logger.error(f"Vehicle inventory PDF export error: {str(e)}", exc_info=True)
        flash(f'An error occurred during PDF export: {str(e)}')
        return redirect(url_for('vehicle_inventory', vehicle_id=vehicle_id))

@app.route('/logout')
def logout():
    """Logout admin"""
    session.pop('logged_in', None)
    flash('Logged out successfully!')
    logger.info("Admin logged out")
    return redirect(url_for('index'))

# ========== DISPLAY ROUTES ==========

@app.route('/display')
def display():
    """Display dashboard - active firefighters, alerts, and recent activity"""
    try:
        # Get station parameter (optional)
        station_id = request.args.get('station', type=int)

        # Auto-checkout stale logs (over 12 hours)
        db_helpers.auto_checkout_stale_logs()

        active_firefighters = db_helpers.get_active_firefighters()
        leaderboard = db_helpers.get_leaderboard()
        vehicles_needing_inspection = db_helpers.get_vehicles_needing_inspection(station_id=station_id)
        alerts = db_helpers.get_all_alerts(station_id=station_id)
        recent_activity = db_helpers.get_recent_activity(limit=15)

        # Get station info if filtering by station
        station = None
        stations = db_helpers.get_all_stations()
        if station_id:
            station = db_helpers.get_station_by_id(station_id)

        # Get base URL for QR codes
        base_url = request.url_root.rstrip('/')

        # Get display settings from database (server-side, not localStorage)
        display_settings = db_helpers.get_all_display_settings()

        logger.info(f"Display page loaded successfully (station_id={station_id})")
        response = make_response(render_template('display.html',
                             active_firefighters=active_firefighters,
                             leaderboard=leaderboard,
                             vehicles_needing_inspection=vehicles_needing_inspection,
                             alerts=alerts,
                             recent_activity=recent_activity,
                             base_url=base_url,
                             display_settings=display_settings,
                             station=station,
                             stations=stations,
                             current_station_id=station_id))

        # Allow this page to be embedded in iframes (for SignPresenter and trusted origins)
        # Remove X-Frame-Options entirely to allow embedding
        if 'X-Frame-Options' in response.headers:
            del response.headers['X-Frame-Options']

        # Allow embedding from SignPresenter and same origin (more secure than wildcard)
        # This allows: localhost, pythonanywhere.com, and signpresenter.com
        allowed_origins = "'self' https://*.signpresenter.com https://*.pythonanywhere.com http://localhost:* http://127.0.0.1:*"
        response.headers['Content-Security-Policy'] = f"frame-ancestors {allowed_origins};"
        response.headers['Access-Control-Allow-Origin'] = '*'

        return response

    except Exception as e:
        logger.error(f"Display page error: {str(e)}")
        flash('An error occurred while loading the display page.')
        return redirect(url_for('index'))

@app.route('/get_firefighter_logs/<fireman_number>')
def get_firefighter_logs(fireman_number):
    """API endpoint to get firefighter logs"""
    if not session.get('logged_in'):
        return jsonify({'error': 'Not authorized'}), 401

    firefighter = db_helpers.get_firefighter_by_number(fireman_number)

    if not firefighter:
        return jsonify({'error': 'Firefighter not found'}), 404

    logs = db_helpers.get_firefighter_logs(fireman_number)

    # Format logs for display
    formatted_logs = []
    for log in logs:
        time_in = datetime.fromisoformat(log['time_in'])
        if time_in.tzinfo is None:
            time_in = pytz.utc.localize(time_in)
        time_in = time_in.astimezone(central)

        hours = 'N/A'
        time_out_display = 'Still Active'

        if log['time_out']:
            time_out = datetime.fromisoformat(log['time_out'])
            if time_out.tzinfo is None:
                time_out = pytz.utc.localize(time_out)
            time_out = time_out.astimezone(central)
            time_out_display = time_out.strftime('%Y-%m-%d %H:%M:%S')

            hours_val = log.get('hours_worked') or log.get('manual_added_hours')
            if hours_val:
                hours = f"{hours_val:.2f}"

        formatted_logs.append({
            'type': log['type'],
            'time_in': time_in.strftime('%Y-%m-%d %H:%M:%S'),
            'time_out': time_out_display,
            'hours': hours
        })

    return jsonify({
        'logs': formatted_logs,
        'name': firefighter['full_name']
    })

# ========== VEHICLE INSPECTION ROUTES ==========

@app.route('/inspections')
@require_permission('inspections')
def inspections_menu():
    """Vehicle inspections menu - select a vehicle"""
    # Get optional station filter from query parameters
    station_param = request.args.get('station')

    # Get all stations for the filter dropdown
    stations = db_helpers.get_all_stations()

    # Determine station_id for filtering
    if station_param is None:
        # First visit - no parameter, default to first station
        if stations:
            station_id = stations[0]['id']
        else:
            station_id = None
    elif station_param == 'all' or station_param == '':
        # User selected "All Stations" - show all vehicles
        station_id = None
    else:
        # User selected a specific station
        station_id = int(station_param)

    show_all = request.args.get('show_all') == '1'

    if show_all:
        vehicles = db_helpers.get_all_vehicles()
        # Normalize keys to match what the template expects
        for v in vehicles:
            v['code'] = v.get('vehicle_code', '')
            v['type'] = v.get('vehicle_type', '')
            v['last_inspection'] = None
    else:
        vehicles = db_helpers.get_vehicles_needing_inspection(station_id=station_id)

    return render_template('inspections_menu.html',
                         vehicles=vehicles,
                         stations=stations,
                         selected_station=station_id,
                         show_all=show_all)

@app.route('/inspect/<int:vehicle_id>')
def inspect_vehicle(vehicle_id):
    """Start inspection for a specific vehicle"""
    vehicle = db_helpers.get_vehicle_by_id(vehicle_id)

    if not vehicle:
        flash('Vehicle not found!')
        return redirect(url_for('inspections_menu'))

    # Get vehicle-specific checklist items
    checklist_items = db_helpers.get_vehicle_checklist(vehicle_id)
    firefighters = db_helpers.get_all_firefighters()

    return render_template('inspect_vehicle.html',
                         vehicle=vehicle,
                         checklist_items=checklist_items,
                         firefighters=firefighters)

@app.route('/submit_inspection', methods=['POST'])
def submit_inspection():
    """Submit a vehicle inspection"""
    try:
        vehicle_id = int(request.form['vehicle_id'])
        inspector_number = request.form.get('inspector_number', '')
        additional_notes = request.form.get('additional_notes', '')
        inspection_date_str = request.form.get('inspection_date', '').strip()

        # Validate that inspector number is provided
        if not inspector_number:
            flash('Please select your firefighter number before submitting.')
            return redirect(url_for('inspect_vehicle', vehicle_id=vehicle_id))

        # Get inspector ID
        inspector = db_helpers.get_firefighter_by_number(inspector_number)

        if not inspector:
            flash('Invalid firefighter number selected.')
            return redirect(url_for('inspect_vehicle', vehicle_id=vehicle_id))

        inspector_id = inspector['id']

        # Parse inspection date (allow backdating for paper records)
        inspection_date = None
        if inspection_date_str:
            try:
                from datetime import date as date_type
                parsed = datetime.strptime(inspection_date_str, '%Y-%m-%d')
                inspection_date = parsed.replace(hour=12, minute=0, second=0).isoformat()
            except ValueError:
                flash('Invalid date format. Please use the date picker.')
                return redirect(url_for('inspect_vehicle', vehicle_id=vehicle_id))

        # Collect inspection results
        inspection_results = []
        checklist_items = db_helpers.get_inspection_checklist()

        for item in checklist_items:
            item_id = item['id']
            status = request.form.get(f'item_{item_id}', 'pass')
            notes = request.form.get(f'notes_{item_id}', '')

            inspection_results.append({
                'item_id': item_id,
                'status': status,
                'notes': notes
            })

        # Save inspection
        success, result = db_helpers.create_vehicle_inspection(
            vehicle_id,
            inspector_id,
            inspection_results,
            additional_notes,
            inspection_date=inspection_date
        )

        if success:
            vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
            flash(f'Inspection for {vehicle["name"]} completed successfully!')
            logger.info(f"Vehicle inspection completed: {vehicle['name']}")
            return redirect(url_for('inspections_menu'))
        else:
            flash(f'Error saving inspection: {result}')
            return redirect(url_for('inspect_vehicle', vehicle_id=vehicle_id))

    except Exception as e:
        logger.error(f"Submit inspection error: {str(e)}")
        flash('An error occurred while submitting the inspection.')
        return redirect(url_for('inspections_menu'))

@app.route('/inspection_history/<int:vehicle_id>')
def inspection_history(vehicle_id):
    """View inspection history for a vehicle"""
    vehicle = db_helpers.get_vehicle_by_id(vehicle_id)

    if not vehicle:
        flash('Vehicle not found!')
        return redirect(url_for('inspections_menu'))

    history = db_helpers.get_vehicle_inspection_history(vehicle_id)

    return render_template('inspection_history.html',
                         vehicle=vehicle,
                         history=history)

# ========== MAINTENANCE ROUTES ==========

@app.route('/maintenance')
@require_permission('maintenance')
def maintenance_menu():
    """Maintenance menu - select a vehicle"""
    vehicles = db_helpers.get_all_vehicles(include_inactive=True)
    alerts = db_helpers.get_all_alerts()

    # Create a set of vehicle IDs that have failed inspections
    failed_vehicle_ids = {v['id'] for v in alerts['inspections_failed']}

    # Add failed inspection info to each vehicle
    for vehicle in vehicles:
        vehicle['has_failed_inspection'] = vehicle['id'] in failed_vehicle_ids
        # Find the specific failure info if it exists
        for failed in alerts['inspections_failed']:
            if failed['id'] == vehicle['id']:
                vehicle['failed_inspection_notes'] = failed['notes']
                vehicle['failed_date'] = failed['failed_date']
                break

    return render_template('maintenance_menu.html', vehicles=vehicles)

@app.route('/maintenance/<int:vehicle_id>')
def maintenance_form(vehicle_id):
    """Maintenance work order form for a specific vehicle"""
    vehicle = db_helpers.get_vehicle_by_id(vehicle_id)

    if not vehicle:
        flash('Vehicle not found!')
        return redirect(url_for('maintenance_menu'))

    firefighters = db_helpers.get_all_firefighters()

    return render_template('maintenance_form.html',
                         vehicle=vehicle,
                         firefighters=firefighters)

@app.route('/submit_maintenance', methods=['POST'])
def submit_maintenance():
    """Handle maintenance work order submission"""
    try:
        vehicle_id = int(request.form['vehicle_id'])
        work_type = request.form['work_type']
        performed_by = request.form['performed_by']
        performed_date = request.form['performed_date']
        cost = request.form.get('cost', '')
        parts_used = request.form.get('parts_used', '')
        notes = request.form.get('notes', '')
        firefighter_number = request.form.get('firefighter_number', '')

        # Convert cost to float if provided
        cost_value = None
        if cost and cost.strip():
            try:
                cost_value = float(cost)
            except ValueError:
                flash('Invalid cost value')
                return redirect(url_for('maintenance_form', vehicle_id=vehicle_id))

        # Get firefighter ID if provided
        firefighter_id = None
        if firefighter_number:
            firefighter = db_helpers.get_firefighter_by_number(firefighter_number)
            if firefighter:
                firefighter_id = firefighter['id']

        # Handle invoice/receipt uploads (photo or PDF, multiple allowed)
        attachment_filenames = []
        for index, file in enumerate(request.files.getlist('invoice_files')):
            if file and file.filename and allowed_invoice_file(file.filename):
                filename = secure_filename(file.filename)
                filename = f"{int(datetime.now().timestamp())}_{index}_{filename}"
                file.save(os.path.join(MAINTENANCE_UPLOAD_FOLDER, filename))
                attachment_filenames.append(filename)
        attachments = ','.join(attachment_filenames)

        # Create maintenance record
        success, result = db_helpers.create_maintenance_record(
            vehicle_id=vehicle_id,
            work_type=work_type,
            performed_by=performed_by,
            performed_date=performed_date,
            cost=cost_value,
            parts_used=parts_used,
            notes=notes,
            firefighter_id=firefighter_id,
            attachments=attachments
        )

        if success:
            vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
            flash(f'Maintenance record for {vehicle["name"]} saved successfully!')
            logger.info(f"Maintenance record created for {vehicle['name']}: {work_type}")
            return redirect(url_for('maintenance_menu'))
        else:
            flash(f'Error saving maintenance record: {result}')
            return redirect(url_for('maintenance_form', vehicle_id=vehicle_id))

    except Exception as e:
        logger.error(f"Submit maintenance error: {str(e)}")
        flash('An error occurred while submitting the maintenance record.')
        return redirect(url_for('maintenance_menu'))

@app.route('/maintenance_history/<int:vehicle_id>')
def maintenance_history(vehicle_id):
    """View maintenance history for a vehicle"""
    vehicle = db_helpers.get_vehicle_by_id(vehicle_id)

    if not vehicle:
        flash('Vehicle not found!')
        return redirect(url_for('maintenance_menu'))

    history = db_helpers.get_maintenance_records_for_vehicle(vehicle_id)

    return render_template('maintenance_history.html',
                         vehicle=vehicle,
                         history=history)

# ========== INVENTORY ROUTES ==========

@app.route('/inventory')
@require_permission('inventory')
def inventory_menu():
    """Inventory management menu - select station or vehicle"""
    stations = db_helpers.get_all_stations()
    vehicles = db_helpers.get_all_vehicles(include_inactive=True)

    return render_template('inventory_menu.html',
                         stations=stations,
                         vehicles=vehicles)

@app.route('/inventory/station/<int:station_id>')
def station_inventory(station_id):
    """View and manage inventory for a specific station"""
    station = db_helpers.get_station_by_id(station_id) if hasattr(db_helpers, 'get_station_by_id') else None

    # If get_station_by_id doesn't exist, get station info from the list
    if not station:
        stations = db_helpers.get_all_stations()
        station = next((s for s in stations if s['id'] == station_id), None)

    if not station:
        flash('Station not found!')
        return redirect(url_for('inventory_menu'))

    inventory = db_helpers.get_station_inventory(station_id)
    vehicles = db_helpers.get_vehicles_by_station(station_id)
    all_items = db_helpers.get_all_inventory_items()

    return render_template('station_inventory.html',
                         station=station,
                         inventory=inventory,
                         vehicles=vehicles,
                         all_items=all_items)

@app.route('/inventory/vehicle/<int:vehicle_id>')
def vehicle_inventory(vehicle_id):
    """View and manage inventory for a specific vehicle"""
    vehicle = db_helpers.get_vehicle_by_id(vehicle_id)

    if not vehicle:
        flash('Vehicle not found!')
        return redirect(url_for('inventory_menu'))

    inventory = db_helpers.get_vehicle_inventory(vehicle_id)
    all_items = db_helpers.get_all_inventory_items()

    return render_template('vehicle_inventory.html',
                         vehicle=vehicle,
                         inventory=inventory,
                         all_items=all_items)

@app.route('/inventory/add_to_station', methods=['POST'])
def add_to_station_inventory():
    """Add an item to station inventory"""
    try:
        station_id = int(request.form['station_id'])
        item_id = int(request.form['item_id'])
        quantity = int(request.form['quantity'])
        notes = request.form.get('notes', '')

        success, message = db_helpers.add_item_to_station(station_id, item_id, quantity, notes)

        if success:
            flash('Item added to station inventory successfully!')
        else:
            flash(f'Error adding item: {message}')

        return redirect(url_for('station_inventory', station_id=station_id))

    except Exception as e:
        logger.error(f"Add to station inventory error: {str(e)}")
        flash('An error occurred while adding the item.')
        return redirect(url_for('inventory_menu'))

@app.route('/inventory/add_to_vehicle', methods=['POST'])
def add_to_vehicle_inventory():
    """Add an item to vehicle inventory"""
    try:
        vehicle_id = int(request.form['vehicle_id'])
        item_id = int(request.form['item_id'])
        quantity = int(request.form['quantity'])
        notes = request.form.get('notes', '')

        success, message = db_helpers.add_item_to_vehicle(vehicle_id, item_id, quantity, notes)

        if success:
            flash('Item added to vehicle inventory successfully!')
        else:
            flash(f'Error adding item: {message}')

        return redirect(url_for('vehicle_inventory', vehicle_id=vehicle_id))

    except Exception as e:
        logger.error(f"Add to vehicle inventory error: {str(e)}")
        flash('An error occurred while adding the item.')
        return redirect(url_for('inventory_menu'))

@app.route('/inventory/update_station_quantity', methods=['POST'])
def update_station_quantity():
    """Update quantity of an item in station inventory"""
    try:
        station_inventory_id = int(request.form['station_inventory_id'])
        new_quantity = int(request.form['new_quantity'])
        station_id = int(request.form['station_id'])

        success, message = db_helpers.update_station_inventory_quantity(station_inventory_id, new_quantity)

        if success:
            flash('Quantity updated successfully!')
        else:
            flash(f'Error updating quantity: {message}')

        return redirect(url_for('station_inventory', station_id=station_id))

    except Exception as e:
        logger.error(f"Update station quantity error: {str(e)}")
        flash('An error occurred while updating the quantity.')
        return redirect(url_for('inventory_menu'))

@app.route('/inventory/update_vehicle_quantity', methods=['POST'])
def update_vehicle_quantity():
    """Update quantity of an item in vehicle inventory"""
    try:
        vehicle_inventory_id = int(request.form['vehicle_inventory_id'])
        new_quantity = int(request.form['new_quantity'])
        vehicle_id = int(request.form['vehicle_id'])

        success, message = db_helpers.update_vehicle_inventory_quantity(vehicle_inventory_id, new_quantity)

        if success:
            flash('Quantity updated successfully!')
        else:
            flash(f'Error updating quantity: {message}')

        return redirect(url_for('vehicle_inventory', vehicle_id=vehicle_id))

    except Exception as e:
        logger.error(f"Update vehicle quantity error: {str(e)}")
        flash('An error occurred while updating the quantity.')
        return redirect(url_for('inventory_menu'))

@app.route('/inventory/remove_from_station/<int:station_inventory_id>/<int:station_id>')
def remove_from_station(station_inventory_id, station_id):
    """Remove an item from station inventory"""
    success, message = db_helpers.remove_item_from_station(station_inventory_id)

    if success:
        flash('Item removed from station inventory!')
    else:
        flash(f'Error removing item: {message}')

    return redirect(url_for('station_inventory', station_id=station_id))

@app.route('/inventory/remove_from_vehicle/<int:vehicle_inventory_id>/<int:vehicle_id>')
def remove_from_vehicle(vehicle_inventory_id, vehicle_id):
    """Remove an item from vehicle inventory"""
    success, message = db_helpers.remove_item_from_vehicle(vehicle_inventory_id)

    if success:
        flash('Item removed from vehicle inventory!')
    else:
        flash(f'Error removing item: {message}')

    return redirect(url_for('vehicle_inventory', vehicle_id=vehicle_id))

@app.route('/inventory/item/<int:item_id>')
def get_inventory_item_json(item_id):
    """Item details for the edit form"""
    item = db_helpers.get_inventory_item(item_id)
    if not item:
        return jsonify({'error': 'not found'}), 404
    return jsonify(item)

@app.route('/inventory/update_item/<int:item_id>', methods=['POST'])
def update_inventory_item(item_id):
    """Edit a catalog item (name, value, serial, etc.) after it was created"""
    cost_raw = request.form.get('cost_per_unit', '').strip()
    try:
        cost_value = float(cost_raw) if cost_raw else None
    except ValueError:
        flash('Invalid cost value')
        return redirect(request.referrer or url_for('inventory_menu'))
    name = request.form.get('name', '').strip()
    if not name:
        flash('Item name is required')
        return redirect(request.referrer or url_for('inventory_menu'))
    success, error = db_helpers.update_inventory_item(
        item_id=item_id,
        name=name,
        category=request.form.get('category', '').strip(),
        item_code=request.form.get('item_code', ''),
        serial_number=request.form.get('serial_number', ''),
        description=request.form.get('description', '').strip(),
        manufacturer=request.form.get('manufacturer', '').strip(),
        model_number=request.form.get('model_number', '').strip(),
        unit_of_measure=request.form.get('unit_of_measure', 'each'),
        cost_per_unit=cost_value,
    )
    flash(f'Item "{name}" updated.' if success else f'Error updating item: {error}')
    return redirect(request.referrer or url_for('inventory_menu'))

@app.route('/inventory/create_item', methods=['POST'])
def create_inventory_item():
    """Create a new inventory item in the master catalog"""
    try:
        name = request.form['name']
        category = request.form['category']
        item_code = request.form.get('item_code', '')
        unit_of_measure = request.form.get('unit_of_measure', 'each')
        cost_per_unit = request.form.get('cost_per_unit', '')

        cost_value = None
        if cost_per_unit and cost_per_unit.strip():
            try:
                cost_value = float(cost_per_unit)
            except ValueError:
                flash('Invalid cost value')
                return redirect(request.referrer or url_for('inventory_menu'))

        success, result = db_helpers.create_inventory_item(
            name=name,
            category=category,
            item_code=item_code,
            unit_of_measure=unit_of_measure,
            cost_per_unit=cost_value,
            serial_number=request.form.get('serial_number', '')
        )

        if success:
            flash(f'New item "{name}" created successfully!')
        else:
            flash(f'Error creating item: {result}')

        return redirect(request.referrer or url_for('inventory_menu'))

    except Exception as e:
        logger.error(f"Create inventory item error: {str(e)}")
        flash('An error occurred while creating the item.')
        return redirect(url_for('inventory_menu'))

# ========== VEHICLE MANAGEMENT ROUTES ==========

@app.route('/admin/vehicles')
@require_permission('vehicles_admin')
def manage_vehicles():
    """Manage vehicles - view, add, edit"""
    vehicles = db_helpers.get_all_vehicles(include_inactive=True)
    stations = db_helpers.get_all_stations()
    return render_template('manage_vehicles.html', vehicles=vehicles, stations=stations)

@app.route('/admin/vehicle/create', methods=['POST'])
def create_vehicle():
    """Create a new vehicle"""
    try:
        # Vehicle code is now optional - will be auto-generated if empty
        vehicle_code = request.form.get('vehicle_code', '').strip()
        name = request.form['name']
        vehicle_type = request.form.get('vehicle_type', '')
        status = request.form.get('status', 'active')
        station_id = request.form.get('station_id', '')
        year = request.form.get('year', '')
        make = request.form.get('make', '')
        model = request.form.get('model', '')
        vin = request.form.get('vin', '')
        license_plate = request.form.get('license_plate', '')
        purchase_cost = request.form.get('purchase_cost', '')
        current_value = request.form.get('current_value', '')
        notes = request.form.get('notes', '')

        # Fluid specifications
        oil_type = request.form.get('oil_type', '')
        antifreeze_type = request.form.get('antifreeze_type', '')
        brake_fluid_type = request.form.get('brake_fluid_type', '')
        power_steering_fluid_type = request.form.get('power_steering_fluid_type', '')
        transmission_fluid_type = request.form.get('transmission_fluid_type', '')

        # Handle vehicle image upload
        image_filename = ''
        if 'vehicle_image' in request.files:
            file = request.files['vehicle_image']
            if file and file.filename and allowed_image_file(file.filename):
                filename = secure_filename(file.filename)
                # Prefix with timestamp to avoid collisions
                filename = f"{int(datetime.now().timestamp())}_{filename}"
                file.save(os.path.join(VEHICLE_UPLOAD_FOLDER, filename))
                image_filename = filename

        # Convert empty strings to None for optional fields
        station_id = int(station_id) if station_id else None
        year = int(year) if year else None
        purchase_cost = float(purchase_cost) if purchase_cost else None
        current_value = float(current_value) if current_value else None

        success, result = db_helpers.create_vehicle(
            vehicle_code=vehicle_code,
            name=name,
            vehicle_type=vehicle_type,
            status=status,
            station_id=station_id,
            year=year,
            make=make,
            model=model,
            vin=vin,
            license_plate=license_plate,
            purchase_cost=purchase_cost,
            current_value=current_value,
            notes=notes,
            oil_type=oil_type,
            antifreeze_type=antifreeze_type,
            brake_fluid_type=brake_fluid_type,
            power_steering_fluid_type=power_steering_fluid_type,
            transmission_fluid_type=transmission_fluid_type,
            image_filename=image_filename
        )

        if success:
            # Get the actual vehicle code that was used (auto-generated or provided)
            vehicle_id = result
            vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
            actual_code = vehicle['code'] if vehicle else vehicle_code
            flash(f'Vehicle "{name}" created successfully with code {actual_code}!')
            logger.info(f"Vehicle created: {name} ({actual_code})")
        else:
            flash(f'Error creating vehicle: {result}')

        return redirect(url_for('manage_vehicles'))

    except Exception as e:
        logger.error(f"Create vehicle error: {str(e)}")
        flash('An error occurred while creating the vehicle.')
        return redirect(url_for('manage_vehicles'))

@app.route('/admin/vehicle/update/<int:vehicle_id>', methods=['POST'])
def update_vehicle(vehicle_id):
    """Update an existing vehicle"""
    try:
        vehicle_code = request.form.get('vehicle_code', '').strip()

        # If vehicle code is empty, keep the existing one
        if not vehicle_code:
            existing_vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
            if existing_vehicle:
                vehicle_code = existing_vehicle['code']

        name = request.form['name']
        vehicle_type = request.form.get('vehicle_type', '')
        station_id = request.form.get('station_id', '')
        year = request.form.get('year', '')
        make = request.form.get('make', '')
        model = request.form.get('model', '')
        vin = request.form.get('vin', '')
        license_plate = request.form.get('license_plate', '')
        purchase_cost = request.form.get('purchase_cost', '')
        current_value = request.form.get('current_value', '')
        notes = request.form.get('notes', '')
        status = request.form.get('status', 'active')

        # Fluid specifications
        oil_type = request.form.get('oil_type', '')
        antifreeze_type = request.form.get('antifreeze_type', '')
        brake_fluid_type = request.form.get('brake_fluid_type', '')
        power_steering_fluid_type = request.form.get('power_steering_fluid_type', '')
        transmission_fluid_type = request.form.get('transmission_fluid_type', '')

        # Handle vehicle image upload
        image_filename = None  # None means don't change existing image
        if 'vehicle_image' in request.files:
            file = request.files['vehicle_image']
            if file and file.filename and allowed_image_file(file.filename):
                # Delete old image if it exists
                existing_vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
                if existing_vehicle and existing_vehicle.get('image_filename'):
                    old_path = os.path.join(VEHICLE_UPLOAD_FOLDER, existing_vehicle['image_filename'])
                    if os.path.exists(old_path):
                        os.remove(old_path)
                filename = secure_filename(file.filename)
                filename = f"{int(datetime.now().timestamp())}_{filename}"
                file.save(os.path.join(VEHICLE_UPLOAD_FOLDER, filename))
                image_filename = filename

        # Handle image removal
        if request.form.get('remove_image') == '1':
            existing_vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
            if existing_vehicle and existing_vehicle.get('image_filename'):
                old_path = os.path.join(VEHICLE_UPLOAD_FOLDER, existing_vehicle['image_filename'])
                if os.path.exists(old_path):
                    os.remove(old_path)
            image_filename = ''

        # Convert empty strings to None for optional fields
        station_id = int(station_id) if station_id else None
        year = int(year) if year else None
        purchase_cost = float(purchase_cost) if purchase_cost else None
        current_value = float(current_value) if current_value else None

        success, message = db_helpers.update_vehicle(
            vehicle_id=vehicle_id,
            vehicle_code=vehicle_code,
            name=name,
            vehicle_type=vehicle_type,
            station_id=station_id,
            year=year,
            make=make,
            model=model,
            vin=vin,
            license_plate=license_plate,
            purchase_date=request.form.get('purchase_date', '').strip() or None,
            purchase_cost=purchase_cost,
            current_value=current_value,
            notes=notes,
            status=status,
            oil_type=oil_type,
            antifreeze_type=antifreeze_type,
            brake_fluid_type=brake_fluid_type,
            power_steering_fluid_type=power_steering_fluid_type,
            transmission_fluid_type=transmission_fluid_type,
            image_filename=image_filename
        )

        if success:
            flash(f'Vehicle "{name}" updated successfully!')
            logger.info(f"Vehicle updated: {name} ({vehicle_code})")
            logger.info(f"Fluid types saved - Oil: {oil_type}, Antifreeze: {antifreeze_type}, Brake: {brake_fluid_type}")
        else:
            flash(f'Error updating vehicle: {message}')
            logger.error(f"Failed to update vehicle {vehicle_id}: {message}")

        return redirect(url_for('manage_vehicles'))

    except Exception as e:
        logger.error(f"Update vehicle error: {str(e)}")
        logger.error(f"Fluid data attempted - Oil: {oil_type}, Antifreeze: {antifreeze_type}, Brake: {brake_fluid_type}")
        flash(f'An error occurred while updating the vehicle: {str(e)}')
        return redirect(url_for('manage_vehicles'))

@app.route('/admin/vehicle/delete/<int:vehicle_id>', methods=['POST'])
def delete_vehicle(vehicle_id):
    """Delete a vehicle"""
    try:
        success, message = db_helpers.delete_vehicle(vehicle_id)

        if success:
            flash(message)
            logger.info(f"Vehicle deleted: ID {vehicle_id}")
        else:
            flash(f'Error deleting vehicle: {message}')

        return redirect(url_for('manage_vehicles'))

    except Exception as e:
        logger.error(f"Delete vehicle error: {str(e)}")
        flash('An error occurred while deleting the vehicle.')
        return redirect(url_for('manage_vehicles'))

@app.route('/admin/vehicle/<int:vehicle_id>/checklist')
def manage_vehicle_checklist(vehicle_id):
    """Manage checklist items for a specific vehicle"""
    vehicle = db_helpers.get_vehicle_by_id(vehicle_id)

    if not vehicle:
        flash('Vehicle not found!')
        return redirect(url_for('manage_vehicles'))

    # Get all available checklist items
    all_items = db_helpers.get_all_checklist_items()

    # Get items currently assigned to this vehicle
    assigned_items = db_helpers.get_vehicle_checklist(vehicle_id)
    assigned_item_ids = [item['id'] for item in assigned_items]

    return render_template('manage_vehicle_checklist.html',
                         vehicle=vehicle,
                         all_items=all_items,
                         assigned_items=assigned_items,
                         assigned_item_ids=assigned_item_ids)

@app.route('/admin/vehicle/<int:vehicle_id>/checklist/update', methods=['POST'])
def update_vehicle_checklist(vehicle_id):
    """Update checklist assignments for a vehicle"""
    try:
        vehicle = db_helpers.get_vehicle_by_id(vehicle_id)

        if not vehicle:
            flash('Vehicle not found!')
            return redirect(url_for('manage_vehicles'))

        # Get selected checklist item IDs from the form
        selected_item_ids = request.form.getlist('checklist_items')
        selected_item_ids = [int(item_id) for item_id in selected_item_ids]

        # Update the vehicle's checklist assignments
        success = db_helpers.assign_checklist_to_vehicle(vehicle_id, selected_item_ids)

        if success:
            flash(f'Checklist updated for {vehicle["name"]}! {len(selected_item_ids)} items assigned.')
            logger.info(f"Vehicle checklist updated: {vehicle['name']} - {len(selected_item_ids)} items")
        else:
            flash('Error updating checklist assignments.')

        return redirect(url_for('manage_vehicle_checklist', vehicle_id=vehicle_id))

    except Exception as e:
        logger.error(f"Update vehicle checklist error: {str(e)}")
        flash('An error occurred while updating the checklist.')
        return redirect(url_for('manage_vehicle_checklist', vehicle_id=vehicle_id))

# ========== STATION MANAGEMENT ROUTES ==========

@app.route('/admin/stations')
def manage_stations():
    """Manage stations - view and add"""
    stations = db_helpers.get_all_stations()
    return render_template('manage_stations.html', stations=stations)

@app.route('/admin/station/create', methods=['POST'])
def create_station():
    """Create a new fire station"""
    try:
        name = request.form['name']
        address = request.form.get('address', '')
        is_primary = request.form.get('is_primary') == 'on'
        notes = request.form.get('notes', '')

        success, result = db_helpers.create_station(
            name=name,
            address=address,
            is_primary=is_primary,
            notes=notes
        )

        if success:
            flash(f'Station "{name}" created successfully!')
            logger.info(f"Station created: {name}")
        else:
            flash(f'Error creating station: {result}')

        return redirect(url_for('manage_stations'))

    except Exception as e:
        logger.error(f"Create station error: {str(e)}")
        flash('An error occurred while creating the station.')
        return redirect(url_for('manage_stations'))

@app.route('/admin/station/update/<int:station_id>', methods=['POST'])
def update_station(station_id):
    """Update an existing fire station"""
    try:
        name = request.form['name']
        address = request.form.get('address', '')
        is_primary = request.form.get('is_primary') == 'on'
        notes = request.form.get('notes', '')

        success = db_helpers.update_station(
            station_id=station_id,
            name=name,
            address=address,
            is_primary=is_primary,
            notes=notes
        )

        if success:
            flash(f'Station "{name}" updated successfully!')
            logger.info(f"Station updated: {name} (ID: {station_id})")
        else:
            flash('Error updating station.')

        return redirect(url_for('manage_stations'))

    except Exception as e:
        logger.error(f"Update station error: {str(e)}")
        flash('An error occurred while updating the station.')
        return redirect(url_for('manage_stations'))

@app.route('/admin/station/delete/<int:station_id>', methods=['POST'])
def delete_station(station_id):
    """Delete a fire station"""
    try:
        station = db_helpers.get_station_by_id(station_id)
        if station:
            success = db_helpers.delete_station(station_id)
            if success:
                flash(f'Station "{station["name"]}" deleted successfully!')
                logger.info(f"Station deleted: {station['name']} (ID: {station_id})")
            else:
                flash('Error deleting station.')
        else:
            flash('Station not found.')

        return redirect(url_for('manage_stations'))

    except Exception as e:
        logger.error(f"Delete station error: {str(e)}")
        flash('An error occurred while deleting the station.')
        return redirect(url_for('manage_stations'))

# ========== INSPECTION CHECKLIST MANAGEMENT ROUTES ==========

@app.route('/admin/checklist-items')
def manage_checklist_items():
    """Manage inspection checklist items"""
    items = db_helpers.get_all_checklist_items()
    return render_template('manage_checklist_items.html', items=items)

@app.route('/admin/checklist-item/create', methods=['POST'])
def create_checklist_item():
    """Create a new checklist item"""
    try:
        description = request.form['description']
        category = request.form.get('category', '')
        display_order = request.form.get('display_order', 0)

        success, result = db_helpers.create_checklist_item(
            description=description,
            category=category,
            display_order=int(display_order) if display_order else 0
        )

        if success:
            flash(f'Checklist item created successfully!')
            logger.info(f"Checklist item created: {description}")
        else:
            flash(f'Error creating checklist item: {result}')

        return redirect(url_for('manage_checklist_items'))

    except Exception as e:
        logger.error(f"Create checklist item error: {str(e)}")
        flash('An error occurred while creating the checklist item.')
        return redirect(url_for('manage_checklist_items'))

@app.route('/admin/checklist-item/toggle/<int:item_id>', methods=['POST'])
def toggle_checklist_item(item_id):
    """Toggle active status of a checklist item"""
    try:
        success = db_helpers.toggle_checklist_item(item_id)

        if success:
            flash('Checklist item status updated successfully!')
            logger.info(f"Checklist item {item_id} toggled")
        else:
            flash('Error updating checklist item status.')

        return redirect(url_for('manage_checklist_items'))

    except Exception as e:
        logger.error(f"Toggle checklist item error: {str(e)}")
        flash('An error occurred while updating the checklist item.')
        return redirect(url_for('manage_checklist_items'))

@app.route('/admin/checklist-item/delete/<int:item_id>', methods=['POST'])
def delete_checklist_item(item_id):
    """Delete a checklist item"""
    try:
        success = db_helpers.delete_checklist_item(item_id)

        if success:
            flash('Checklist item deleted successfully!')
            logger.info(f"Checklist item {item_id} deleted")
        else:
            flash('Error deleting checklist item.')

        return redirect(url_for('manage_checklist_items'))

    except Exception as e:
        logger.error(f"Delete checklist item error: {str(e)}")
        flash('An error occurred while deleting the checklist item.')
        return redirect(url_for('manage_checklist_items'))

@app.route('/admin/checklist-item/update-order/<int:item_id>', methods=['POST'])
def update_checklist_item_order(item_id):
    """Update the display order of a checklist item"""
    try:
        display_order = request.form.get('display_order', 0)
        success = db_helpers.update_checklist_item_order(item_id, int(display_order))

        if success:
            flash('Checklist item order updated successfully!')
            logger.info(f"Checklist item {item_id} order updated to {display_order}")
        else:
            flash('Error updating checklist item order.')

        return redirect(url_for('manage_checklist_items'))

    except Exception as e:
        logger.error(f"Update checklist item order error: {str(e)}")
        flash('An error occurred while updating the checklist item order.')
        return redirect(url_for('manage_checklist_items'))

# ========== EMR EQUIPMENT SEED ROUTE ==========

@app.route('/admin/seed-emr-checklist', methods=['POST'])
def seed_emr_checklist():
    """Seed the EMR equipment checklist items for rescue trucks (idempotent)"""
    try:
        existing_items = db_helpers.get_all_checklist_items()
        existing_descriptions = {item['description'] for item in existing_items}

        emr_items = [
            # EMR Equipment - General
            ("AED (qty: 1)", "EMR Equipment", 100),
            ("Adult AED pads (qty: 2)", "EMR Equipment", 101),
            ("Pediatric AED pads (qty: 2)", "EMR Equipment", 102),
            ("Electronic BP machine (qty: 1)", "EMR Equipment", 103),
            ("Adult BP cuff (qty: 1)", "EMR Equipment", 104),
            ("Pediatric BP cuff (qty: 1)", "EMR Equipment", 105),
            ("Rad 57 - Pulseoximeter/O2 monitor (qty: 1)", "EMR Equipment", 106),
            ("Small Fingertip Pulseoximeter (qty: 1)", "EMR Equipment", 107),
            ("Digital Scan Thermometer (qty: 1)", "EMR Equipment", 108),
            ("Portable LCSU Suction Device (qty: 1)", "EMR Equipment", 109),
            ("Suction Canister (qty: 2)", "EMR Equipment", 110),
            ("Suction tubing & tip set (qty: 4)", "EMR Equipment", 111),
            ("Long Backboard with immobilization (qty: 1)", "EMR Equipment", 112),
            ("Mega movers (qty: 2)", "EMR Equipment", 113),
            ("Manual BP Adult cuff set (qty: 1)", "EMR Equipment", 114),
            ("Manual BP Pediatric cuff set (qty: 1)", "EMR Equipment", 115),
            ("Stethoscope (qty: 1)", "EMR Equipment", 116),
            ("Size D - O2 Bottles (qty: 3)", "EMR Equipment", 117),
            ("Ambu Resuscitator BVM - Adult (qty: 1)", "EMR Equipment", 118),
            ("Ambu Resuscitator BVM - Child (qty: 1)", "EMR Equipment", 119),
            ("Ambu Resuscitator BVM - Infant (qty: 1)", "EMR Equipment", 120),
            ("Set of Oropharyngeal Airways - 6 sizes (qty: 1)", "EMR Equipment", 121),
            ("Nasal Cannulas (qty: 2)", "EMR Equipment", 122),
            ("Nonrebreather Mask (NRB) - Adult (qty: 2)", "EMR Equipment", 123),
            ("Nonrebreather Mask (NRB) - Child (qty: 2)", "EMR Equipment", 124),
            ("CPR Mask (qty: 1)", "EMR Equipment", 125),
            ("C-collar immobilization - Adult (qty: 3)", "EMR Equipment", 126),
            ("C-collar immobilization - Pediatric (qty: 1)", "EMR Equipment", 127),
            ("C-collar immobilization - Infant (qty: 1)", "EMR Equipment", 128),
            ("Sam Splints/Flexall (qty: 4)", "EMR Equipment", 129),
            ("OB Kit (qty: 1)", "EMR Equipment", 130),
            ("Long Bulb syringe (qty: 2)", "EMR Equipment", 131),
            ("Small Bulb syringe (qty: 1)", "EMR Equipment", 132),
            ("N95 masks - box of 20 (qty: 1)", "EMR Equipment", 133),
            ("Safety glasses (qty: 2)", "EMR Equipment", 134),
            ("PPE suits (qty: 5)", "EMR Equipment", 135),
            ("Penlight (qty: 3)", "EMR Equipment", 136),
            ("Disposable Gloves - Box Small (qty: 1)", "EMR Equipment", 137),
            ("Disposable Gloves - Box Medium (qty: 1)", "EMR Equipment", 138),
            ("Disposable Gloves - Box Large (qty: 1)", "EMR Equipment", 139),
            ("Disposable Gloves - Box X-Large (qty: 1)", "EMR Equipment", 140),
            ("Lysol disinfectant spray can (qty: 2)", "EMR Equipment", 141),
            ("Clorox disinfectant wipes container (qty: 1)", "EMR Equipment", 142),
            ("Germ-x hand sanitizer 10oz bottle (qty: 1)", "EMR Equipment", 143),
            ("Narcan Nasal Spray 4mg (qty: 4)", "EMR Equipment", 144),
            ("Medical Scissors (qty: 3)", "EMR Equipment", 145),
            ("Instant Cold Pack (qty: 3)", "EMR Equipment", 146),
            ("Instant Hot Pack (qty: 2)", "EMR Equipment", 147),
            ("Saline Solution Bottle 250ml (qty: 1)", "EMR Equipment", 148),
            ("Saline Wound Wash (qty: 1)", "EMR Equipment", 149),
            ("Saline Eye wash & cup (qty: 1)", "EMR Equipment", 150),
            ("Sterile Alcohol wipes Box 100 (qty: 1)", "EMR Equipment", 151),
            ("Report Book - blank patient care reports (qty: 1)", "EMR Equipment", 152),
            # Bandages
            ("Sterile Burn Sheets/Blankets 60x90\" (qty: 2)", "EMR Bandages", 200),
            ("Sterile 4\"x4\" dressings (qty: 30)", "EMR Bandages", 201),
            ("Roller Bandages 2\" or larger (qty: 12)", "EMR Bandages", 202),
            ("Sterile Occlusive dressing 3\"x9\" petroleum (qty: 10)", "EMR Bandages", 203),
            ("Triangular bandages (qty: 6)", "EMR Bandages", 204),
            ("Sterile ABD Pads/dressing 8\"x10\" (qty: 10)", "EMR Bandages", 205),
            ("Sterile ABD Pads/dressing 7\"x6\" (qty: 5)", "EMR Bandages", 206),
            ("Sterile Multi-trauma dressing 5\"x9\" (qty: 15)", "EMR Bandages", 207),
            ("Sterile Multi-trauma dressing 12\"x30\" (qty: 3)", "EMR Bandages", 208),
            ("Oval ear bandages (qty: 2)", "EMR Bandages", 209),
            ("Rolls of Tape cloth/clear 1\" & larger (qty: 3)", "EMR Bandages", 210),
            ("Wraps (qty: 5)", "EMR Bandages", 211),
            ("Tourniquet (qty: 2)", "EMR Bandages", 212),
            ("Band-Aids Box multi sizes box of 100 (qty: 1)", "EMR Bandages", 213),
            # Rescue 1 Only
            ("R1 ONLY: Emergency air splint - Arm (qty: 1)", "EMR R1 Only", 300),
            ("R1 ONLY: Emergency air splint - Leg (qty: 1)", "EMR R1 Only", 301),
            ("R1 ONLY: Hard arm splint (qty: 1)", "EMR R1 Only", 302),
            ("R1 ONLY: Hard leg splint (qty: 1)", "EMR R1 Only", 303),
            ("R1 ONLY: Arm sling (qty: 2)", "EMR R1 Only", 304),
        ]

        added = 0
        skipped = 0
        for description, category, order in emr_items:
            if description not in existing_descriptions:
                db_helpers.create_checklist_item(description, category, order)
                added += 1
            else:
                skipped += 1

        flash(f'EMR checklist seeded: {added} items added, {skipped} already existed. Now assign them to R1 and R2 in the vehicle checklist manager.')
        logger.info(f"EMR checklist seeded: {added} added, {skipped} skipped")

    except Exception as e:
        logger.error(f"EMR seed error: {str(e)}")
        flash(f'Error seeding EMR checklist: {str(e)}')

    return redirect(url_for('manage_checklist_items'))

# ========== BACKFILL MISSING INSPECTION RESULTS ==========

@app.route('/admin/backfill-inspection-results', methods=['POST'])
def backfill_inspection_results():
    """For every past inspection, add 'pass' for any assigned checklist items
    that weren't recorded (e.g. EMR items added after old inspections were done)."""
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    try:
        conn = db_helpers.get_db_connection()
        cursor = conn.cursor()

        # For each inspection, find checklist items assigned to that vehicle
        # that have no result row — insert them as 'pass'
        cursor.execute('SELECT id, vehicle_id FROM vehicle_inspections')
        inspections = cursor.fetchall()

        total_added = 0
        for insp_id, vehicle_id in inspections:
            # Items assigned to this vehicle
            cursor.execute('''
                SELECT ci.id FROM inspection_checklist_items ci
                JOIN vehicle_checklist_assignments vca ON ci.id = vca.checklist_item_id
                WHERE vca.vehicle_id = ? AND ci.is_active = 1
            ''', (vehicle_id,))
            assigned_ids = {row[0] for row in cursor.fetchall()}

            # Items already recorded for this inspection
            cursor.execute('SELECT checklist_item_id FROM inspection_results WHERE inspection_id = ?', (insp_id,))
            recorded_ids = {row[0] for row in cursor.fetchall()}

            missing = assigned_ids - recorded_ids
            for item_id in missing:
                cursor.execute('''
                    INSERT INTO inspection_results (inspection_id, checklist_item_id, status, notes)
                    VALUES (?, ?, 'pass', '')
                ''', (insp_id, item_id))
                total_added += 1

        conn.commit()
        conn.close()
        flash(f'Backfill complete: {total_added} missing item results added as Pass across all inspections.')
        logger.info(f'Inspection backfill: {total_added} results added')

    except Exception as e:
        logger.error(f'Backfill error: {str(e)}')
        flash(f'Error during backfill: {str(e)}')

    return redirect(url_for('manage_checklist_items'))

# ========== DASHBOARD ROUTE ==========

@app.route('/dashboard')
def dashboard():
    """Main dashboard with statistics and charts"""
    try:
        logger.info("Loading dashboard stats...")
        stats = db_helpers.get_dashboard_stats()
        logger.info("Loading hours by day...")
        hours_by_day = db_helpers.get_hours_by_day(30)
        logger.info("Loading activity breakdown...")
        activity_breakdown = db_helpers.get_activity_breakdown()
        logger.info("Loading vehicle status...")
        vehicle_status = db_helpers.get_vehicle_status_summary()
        logger.info("Loading top performers...")
        top_performers = db_helpers.get_top_performers(10)
        logger.info("Loading alerts...")
        alerts = db_helpers.get_all_alerts()
        logger.info("Loading recent activity...")
        recent_activity = db_helpers.get_recent_activity(10)

        return render_template('dashboard.html',
                             stats=stats,
                             hours_by_day=hours_by_day,
                             activity_breakdown=activity_breakdown,
                             vehicle_status=vehicle_status,
                             top_performers=top_performers,
                             alerts=alerts,
                             recent_activity=recent_activity)

    except Exception as e:
        import traceback
        logger.error(f"Dashboard error: {str(e)}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        flash(f'An error occurred while loading the dashboard: {str(e)}')
        return redirect(url_for('index'))

# ========== ALERTS DASHBOARD ROUTE ==========

@app.route('/alerts')
def alerts_dashboard():
    """Alerts dashboard showing all warnings and notifications"""
    alerts = db_helpers.get_all_alerts()
    display_settings = db_helpers.get_all_display_settings()
    stations = db_helpers.get_all_stations()
    users = [u for u in db_helpers.get_all_users() if u.get('email') and u.get('is_active')]
    scba_contact_email = db_helpers.get_setting('scba_notify_email', '')
    user_emails = {u['email'] for u in users}
    stored = [e.strip() for e in scba_contact_email.split(',') if e.strip()]
    extra_emails = ', '.join(e for e in stored if e not in user_emails)
    return render_template('alerts_dashboard.html', alerts=alerts, display_settings=display_settings,
                           stations=stations, users=users, scba_contact_email=scba_contact_email,
                           extra_emails=extra_emails)

@app.route('/api/display-settings/toggle', methods=['POST'])
def toggle_display_setting():
    """API endpoint to toggle display settings (inventory/maintenance QR codes)"""
    try:
        data = request.get_json()
        setting_key = data.get('setting_key')
        new_value = data.get('value')

        if setting_key not in ['show_inventory_qr', 'show_maintenance_qr', 'show_inspections_qr']:
            return jsonify({'success': False, 'error': 'Invalid setting key'}), 400

        if new_value not in ['true', 'false']:
            return jsonify({'success': False, 'error': 'Invalid value'}), 400

        success = db_helpers.update_display_setting(setting_key, new_value)

        if success:
            return jsonify({'success': True, 'setting_key': setting_key, 'value': new_value})
        else:
            return jsonify({'success': False, 'error': 'Failed to update setting'}), 500

    except Exception as e:
        logger.error(f"Error toggling display setting: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

# ========== BACKUP ROUTES ==========

@app.route('/admin/env-check')
def env_check():
    """Diagnostic route to check environment variables (admin only)"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    import sys
    env_info = {
        'DROPBOX_APP_KEY': '✓ Set' if os.getenv('DROPBOX_APP_KEY') else '✗ Missing',
        'DROPBOX_APP_SECRET': '✓ Set' if os.getenv('DROPBOX_APP_SECRET') else '✗ Missing',
        'DROPBOX_REFRESH_TOKEN': '✓ Set' if os.getenv('DROPBOX_REFRESH_TOKEN') else '✗ Missing',
        'FLASK_SECRET_KEY': '✓ Set' if os.getenv('FLASK_SECRET_KEY') else '✗ Missing',
        'Python Path': sys.path,
        'Current Working Dir': os.getcwd(),
        'File Location': __file__,
        'Dropbox SDK Available': db_helpers.DROPBOX_AVAILABLE,
    }

    # Check which .env files exist
    env_files = []
    test_paths = [
        os.path.join(os.path.dirname(__file__), '..', '.env'),
        os.path.join(os.path.dirname(__file__), '.env'),
        '/home/michealhelps/Fire-Department-Management-System/.env',
    ]
    for path in test_paths:
        exists = os.path.exists(path)
        env_files.append(f"{path}: {'✓ EXISTS' if exists else '✗ NOT FOUND'}")

    env_info['.env file checks'] = env_files

    # Format as HTML
    html = "<html><head><title>Environment Check</title></head><body>"
    html += "<h1>Environment Variables Check</h1>"
    html += "<pre>"
    for key, value in env_info.items():
        if isinstance(value, list):
            html += f"\n{key}:\n"
            for item in value:
                html += f"  {item}\n"
        else:
            html += f"{key}: {value}\n"
    html += "</pre>"
    html += '<p><a href="/admin/backups">Back to Backup Management</a></p>'
    html += "</body></html>"

    return html

@app.route('/admin/backups')
@require_permission('backups')
def backup_management():
    """Backup management page"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        # Get local backup status
        local_backup_status = db_helpers.get_backup_status()
        local_backups = db_helpers.list_database_backups()

        # Get Dropbox backup status
        dropbox_status = db_helpers.get_dropbox_backup_status()
        dropbox_backups_result = db_helpers.list_dropbox_backups()
        dropbox_backups = dropbox_backups_result.get('backups', [])

        return render_template('backup_management.html',
                             local_backup_status=local_backup_status,
                             local_backups=local_backups,
                             dropbox_status=dropbox_status,
                             dropbox_backups=dropbox_backups)
    except Exception as e:
        logger.error(f"Error loading backup management: {str(e)}")
        flash('An error occurred while loading backup information.')
        return redirect(url_for('admin_panel'))

@app.route('/admin/backups/create', methods=['POST'])
def create_backup():
    """Create a new database backup (and optionally upload to Dropbox)"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        # Get upload_to_dropbox parameter from form
        upload_to_dropbox = request.form.get('upload_to_dropbox', 'false').lower() == 'true'

        result = db_helpers.create_database_backup()

        if result['success']:
            logger.info(f"Manual backup created: {result['backup_filename']}")

            # Optionally upload to Dropbox
            if upload_to_dropbox:
                dropbox_result = db_helpers.upload_backup_to_dropbox(result['backup_path'])
                if dropbox_result['success']:
                    result['dropbox_uploaded'] = True
                    result['dropbox_path'] = dropbox_result['dropbox_path']
                    logger.info(f"Backup uploaded to Dropbox: {dropbox_result['dropbox_path']}")
                    flash(f"Backup created and uploaded to Dropbox: {result['backup_filename']}")
                else:
                    result['dropbox_uploaded'] = False
                    result['dropbox_error'] = dropbox_result['error']
                    logger.warning(f"Backup created but Dropbox upload failed: {dropbox_result['error']}")
                    flash(f"Backup created locally but Dropbox upload failed: {result['backup_filename']}")
            else:
                flash(f"Backup created successfully: {result['backup_filename']}")

            return jsonify(result)
        else:
            logger.error(f"Backup creation failed: {result.get('error')}")
            flash(f"Backup failed: {result.get('error')}")
            return jsonify(result), 500

    except Exception as e:
        logger.error(f"Error creating backup: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/admin/backups/download/<filename>')
def download_backup(filename):
    """Download a backup file"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        # Security: validate filename to prevent directory traversal
        if '..' in filename or '/' in filename:
            flash('Invalid filename.')
            return redirect(url_for('backup_management'))

        backup_dir = os.path.join(os.path.dirname(db_helpers.DATABASE_PATH), 'backups')
        backup_path = os.path.join(backup_dir, filename)

        if not os.path.exists(backup_path):
            flash('Backup file not found.')
            return redirect(url_for('backup_management'))

        return send_file(backup_path, as_attachment=True, download_name=filename)

    except Exception as e:
        logger.error(f"Error downloading backup: {str(e)}")
        flash('An error occurred while downloading the backup.')
        return redirect(url_for('backup_management'))

@app.route('/admin/backups/cleanup', methods=['POST'])
def cleanup_backups():
    """Cleanup old backups, keeping only the most recent"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        keep_count = int(request.form.get('keep_count', 10))
        result = db_helpers.cleanup_old_backups(keep_count)

        if result['success']:
            logger.info(f"Backup cleanup: {result['deleted_count']} backups deleted")
            flash(result['message'])
            return jsonify(result)
        else:
            flash(f"Cleanup failed: {result.get('error')}")
            return jsonify(result), 500

    except Exception as e:
        logger.error(f"Error during backup cleanup: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/admin/backups/settings', methods=['GET'])
def get_backup_settings():
    """Get current backup settings"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        local_interval = db_helpers.get_setting('local_backup_interval_hours', '1')
        dropbox_interval = db_helpers.get_setting('dropbox_backup_interval_hours', '1')
        max_local = db_helpers.get_setting('max_local_backups', '10')
        max_dropbox = db_helpers.get_setting('max_dropbox_backups', '20')
        return jsonify({
            'success': True,
            'local_interval_hours': local_interval,
            'dropbox_interval_hours': dropbox_interval,
            'max_local_backups': max_local,
            'max_dropbox_backups': max_dropbox
        })
    except Exception as e:
        logger.error(f"Error getting backup settings: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/admin/backups/settings', methods=['POST'])
def update_backup_settings():
    """Update backup interval settings"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        local_interval = request.form.get('local_interval_hours', '1')
        dropbox_interval = request.form.get('dropbox_interval_hours', '1')
        max_local = request.form.get('max_local_backups', '10')
        max_dropbox = request.form.get('max_dropbox_backups', '20')

        # Validate the intervals
        try:
            local_float = float(local_interval)
            dropbox_float = float(dropbox_interval)
            max_local_int = int(max_local)
            max_dropbox_int = int(max_dropbox)

            if local_float < 0 or local_float > 24:
                return jsonify({'success': False, 'error': 'Local interval must be between 0 and 24 hours'}), 400
            if dropbox_float < 0 or dropbox_float > 24:
                return jsonify({'success': False, 'error': 'Dropbox interval must be between 0 and 24 hours'}), 400
            if max_local_int < 1 or max_local_int > 100:
                return jsonify({'success': False, 'error': 'Max local backups must be between 1 and 100'}), 400
            if max_dropbox_int < 1 or max_dropbox_int > 200:
                return jsonify({'success': False, 'error': 'Max Dropbox backups must be between 1 and 200'}), 400
        except ValueError:
            return jsonify({'success': False, 'error': 'Invalid setting value'}), 400

        # Save the settings
        db_helpers.set_setting('local_backup_interval_hours', local_interval)
        db_helpers.set_setting('dropbox_backup_interval_hours', dropbox_interval)
        db_helpers.set_setting('max_local_backups', max_local)
        db_helpers.set_setting('max_dropbox_backups', max_dropbox)

        # Reset the backup check timer so new intervals take effect on next request
        _backup_check_state['dropbox'] = None
        _backup_check_state['local'] = None

        logger.info(f"Backup settings updated - Local: {local_interval}h (keep {max_local}), Dropbox: {dropbox_interval}h (keep {max_dropbox})")

        return jsonify({
            'success': True,
            'message': f'Backup settings updated successfully'
        })

    except Exception as e:
        logger.error(f"Error updating backup settings: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

# ========== REPORTS ROUTES ==========

@app.route('/reports')
@require_permission('reports')
def reports_menu():
    """Reports menu page"""
    return render_template('reports_menu.html')

@app.route('/reports/vehicle-inspections')
def vehicle_inspection_reports():
    """Vehicle inspection reports page"""
    return render_template('vehicle_inspection_reports.html')

@app.route('/reports/vehicle-inspections/detail-pdf')
def vehicle_inspection_detail_pdf():
    """Download a professionally formatted PDF of detailed inspection results"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    from reportlab.lib.pagesizes import letter
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, PageBreak
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    import io

    vehicle_id   = request.args.get('vehicle_id', type=int)
    start_date_s = request.args.get('start_date', '')
    end_date_s   = request.args.get('end_date', '')
    year         = request.args.get('year', type=int)

    if year:
        start_date_s = f'{year}-01-01'
        end_date_s   = f'{year}-12-31'

    if not vehicle_id:
        flash('Please select a vehicle first.')
        return redirect(url_for('vehicle_inspection_detail_view'))

    vehicle = db_helpers.get_vehicle_by_id(vehicle_id)
    if not vehicle:
        flash('Vehicle not found.')
        return redirect(url_for('vehicle_inspection_detail_view'))

    # Collect inspections (same logic as view route)
    history = db_helpers.get_vehicle_inspection_history(vehicle_id, limit=500)
    inspections = []
    for insp in history:
        insp_date_str = insp['date'][:10]
        if start_date_s and insp_date_str < start_date_s:
            continue
        if end_date_s and insp_date_str > end_date_s:
            continue
        items = db_helpers.get_inspection_details(insp['id'])
        categories = {}
        for item in items:
            cat = item['category'] or 'General'
            categories.setdefault(cat, []).append(item)
        # EMR categories after regular inspection categories
        categories = dict(sorted(categories.items(), key=lambda x: (1 if x[0].startswith('EMR') else 0, x[0])))
        inspections.append({
            'date': insp['date'][:10],
            'inspector': insp.get('inspector') or insp.get('full_name', 'Unknown'),
            'passed': insp['passed'],
            'notes': insp.get('notes') or insp.get('additional_notes', ''),
            'categories': categories,
            'total': len(items),
            'failed': sum(1 for i in items if i['status'] == 'fail'),
        })

    # ── Build PDF ──
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter,
                            leftMargin=0.65*inch, rightMargin=0.65*inch,
                            topMargin=0.65*inch, bottomMargin=0.65*inch)

    NAVY   = colors.HexColor('#1e3c72')
    GREEN  = colors.HexColor('#28a745')
    RED    = colors.HexColor('#dc3545')
    LGREY  = colors.HexColor('#f5f5f5')
    MGREY  = colors.HexColor('#cccccc')

    styles = getSampleStyleSheet()
    title_s  = ParagraphStyle('title',  parent=styles['Normal'], fontSize=18, textColor=colors.white,
                               fontName='Helvetica-Bold', alignment=TA_CENTER, spaceAfter=2)
    sub_s    = ParagraphStyle('sub',    parent=styles['Normal'], fontSize=10, textColor=colors.white,
                               fontName='Helvetica', alignment=TA_CENTER)
    cat_s    = ParagraphStyle('cat',    parent=styles['Normal'], fontSize=9,  textColor=NAVY,
                               fontName='Helvetica-Bold', spaceAfter=2, spaceBefore=4)
    item_s   = ParagraphStyle('item',   parent=styles['Normal'], fontSize=8,  textColor=colors.HexColor('#333333'),
                               fontName='Helvetica', leading=11)
    fail_s   = ParagraphStyle('fail',   parent=styles['Normal'], fontSize=8,  textColor=RED,
                               fontName='Helvetica-Bold', leading=11)
    notes_s  = ParagraphStyle('notes',  parent=styles['Normal'], fontSize=7,  textColor=colors.HexColor('#888888'),
                               fontName='Helvetica-Oblique', leading=10)

    story = []

    # Cover block
    label = f'{year} Annual Report' if year else (f'{start_date_s} – {end_date_s}' if start_date_s else 'All Inspections')
    cover = Table([[Paragraph(f'SVVFD — Vehicle Inspection Report', title_s)],
                   [Paragraph(f'{vehicle["name"]} ({vehicle.get("vehicle_code") or vehicle.get("code", "")})  ·  {label}', sub_s)]],
                  colWidths=[7.2*inch])
    cover.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), NAVY),
        ('TOPPADDING',    (0,0), (-1,-1), 10),
        ('BOTTOMPADDING', (0,0), (-1,-1), 10),
        ('LEFTPADDING',   (0,0), (-1,-1), 14),
        ('RIGHTPADDING',  (0,0), (-1,-1), 14),
        ('ROUNDEDCORNERS', [6]),
    ]))
    story.append(cover)
    story.append(Spacer(1, 0.18*inch))

    # Summary row
    passed_n = sum(1 for i in inspections if i['passed'])
    summary = Table([[
        Paragraph(f'<b>{len(inspections)}</b><br/><font size="7">Inspections</font>', styles['Normal']),
        Paragraph(f'<b><font color="#28a745">{passed_n}</font></b><br/><font size="7">Passed</font>', styles['Normal']),
        Paragraph(f'<b><font color="#dc3545">{len(inspections)-passed_n}</font></b><br/><font size="7">Had Failures</font>', styles['Normal']),
    ]], colWidths=[2.4*inch]*3)
    summary.setStyle(TableStyle([
        ('ALIGN',         (0,0), (-1,-1), 'CENTER'),
        ('BACKGROUND',    (0,0), (-1,-1), LGREY),
        ('BOX',           (0,0), (-1,-1), 0.5, MGREY),
        ('INNERGRID',     (0,0), (-1,-1), 0.5, MGREY),
        ('TOPPADDING',    (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('FONTSIZE',      (0,0), (-1,-1), 13),
        ('FONTNAME',      (0,0), (-1,-1), 'Helvetica-Bold'),
    ]))
    story.append(summary)
    story.append(PageBreak())

    # Each inspection
    for insp in inspections:
        result_color = GREEN if insp['passed'] else RED
        result_text  = '✓ PASSED' if insp['passed'] else '✗ FAILED'

        # Inspection header — vehicle name spans full width, then date/inspector/result row
        veh_name = vehicle.get('name', '')
        veh_code = vehicle.get('code') or vehicle.get('vehicle_code', '')
        hd_veh_s = ParagraphStyle('hdv', fontSize=9, textColor=colors.white, fontName='Helvetica',
                                   alignment=TA_CENTER)
        veh_hdr = Table([[Paragraph(f'{veh_name}  ({veh_code})', hd_veh_s)]],
                        colWidths=[7.2*inch])
        veh_hdr.setStyle(TableStyle([
            ('BACKGROUND',    (0,0), (-1,-1), NAVY),
            ('TOPPADDING',    (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ('LEFTPADDING',   (0,0), (-1,-1), 10),
            ('RIGHTPADDING',  (0,0), (-1,-1), 10),
        ]))
        story.append(veh_hdr)

        hdr = Table([[
            Paragraph(f'<b>{insp["date"]}</b>', ParagraphStyle('hd', fontSize=10, textColor=colors.white, fontName='Helvetica-Bold')),
            Paragraph(f'Inspector: {insp["inspector"]}', ParagraphStyle('hd2', fontSize=9, textColor=colors.white, fontName='Helvetica')),
            Paragraph(f'<b>{result_text}</b>', ParagraphStyle('hd3', fontSize=10, textColor=colors.white, fontName='Helvetica-Bold', alignment=TA_RIGHT)),
        ]], colWidths=[2.0*inch, 3.4*inch, 1.8*inch])
        hdr.setStyle(TableStyle([
            ('BACKGROUND',    (0,0), (-1,-1), result_color),
            ('TOPPADDING',    (0,0), (-1,-1), 7),
            ('BOTTOMPADDING', (0,0), (-1,-1), 7),
            ('LEFTPADDING',   (0,0), (-1,-1), 10),
            ('RIGHTPADDING',  (0,0), (-1,-1), 10),
            ('VALIGN',        (0,0), (-1,-1), 'MIDDLE'),
        ]))
        story.append(hdr)

        # Items by category — 2-column layout
        for cat, items in insp['categories'].items():
            story.append(Spacer(1, 0.06*inch))
            story.append(Paragraph(cat.upper(), cat_s))

            # Split into two columns
            left_items  = items[:len(items)//2 + len(items)%2]
            right_items = items[len(items)//2 + len(items)%2:]

            def make_item_para(item):
                icon  = '✓' if item['status'] == 'pass' else '✗'
                style = fail_s if item['status'] == 'fail' else item_s
                p = [Paragraph(f'{icon}  {item["description"]}', style)]
                if item.get('notes'):
                    p.append(Paragraph(f'    ⚠ {item["notes"]}', notes_s))
                return p

            rows = []
            for i in range(max(len(left_items), len(right_items))):
                left_cell  = make_item_para(left_items[i])  if i < len(left_items)  else [Paragraph('', item_s)]
                right_cell = make_item_para(right_items[i]) if i < len(right_items) else [Paragraph('', item_s)]
                rows.append([left_cell, right_cell])

            if rows:
                item_table = Table(rows, colWidths=[3.55*inch, 3.55*inch])
                item_table.setStyle(TableStyle([
                    ('VALIGN',       (0,0), (-1,-1), 'TOP'),
                    ('TOPPADDING',   (0,0), (-1,-1), 1),
                    ('BOTTOMPADDING',(0,0), (-1,-1), 1),
                    ('LEFTPADDING',  (0,0), (-1,-1), 4),
                    ('RIGHTPADDING', (0,0), (-1,-1), 4),
                    ('ROWBACKGROUNDS',(0,0),(-1,-1), [colors.white, LGREY]),
                ]))
                story.append(item_table)

        if insp['notes']:
            story.append(Spacer(1, 0.05*inch))
            story.append(Paragraph(f'<i>Notes: {insp["notes"]}</i>', notes_s))

        story.append(PageBreak())

    doc.build(story)
    buf.seek(0)

    vehicle_code = vehicle.get('code') or vehicle.get('vehicle_code', 'vehicle')
    filename = f'inspection_report_{vehicle_code}_{label.replace(" ","_").replace("–","-")}.pdf'
    return send_file(buf, mimetype='application/pdf',
                     as_attachment=True, download_name=filename)

@app.route('/reports/vehicle-inspections/detail-view')
def vehicle_inspection_detail_view():
    """On-screen detailed inspection report — all items listed per inspection"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    vehicles = db_helpers.get_all_vehicles()
    vehicle_id = request.args.get('vehicle_id', type=int)
    start_date_str = request.args.get('start_date', '')
    end_date_str = request.args.get('end_date', '')
    year = request.args.get('year', type=int)

    # If year is selected, override start/end date
    if year:
        start_date_str = f'{year}-01-01'
        end_date_str = f'{year}-12-31'

    inspections = []
    if vehicle_id:
        history = db_helpers.get_vehicle_inspection_history(vehicle_id, limit=500)
        for insp in history:
            # Compare date strings directly (first 10 chars = YYYY-MM-DD)
            # avoids timezone-aware vs naive datetime crashes
            insp_date_str = insp['date'][:10]

            if start_date_str and insp_date_str < start_date_str:
                continue
            if end_date_str and insp_date_str > end_date_str:
                continue

            items = db_helpers.get_inspection_details(insp['id'])
            categories = {}
            for item in items:
                cat = item['category'] or 'General'
                categories.setdefault(cat, []).append(item)
            categories = dict(sorted(categories.items(), key=lambda x: (1 if x[0].startswith('EMR') else 0, x[0])))

            inspections.append({
                'id': insp['id'],
                'date': insp['date'],
                'inspector': insp.get('inspector') or insp.get('full_name', 'Unknown'),
                'passed': insp['passed'],
                'notes': insp.get('notes') or insp.get('additional_notes', ''),
                'categories': categories,
                'total': len(items),
                'failed': sum(1 for i in items if i['status'] == 'fail'),
            })

    selected_vehicle = next((v for v in vehicles if v['id'] == vehicle_id), None)
    current_year = datetime.now().year
    years = list(range(current_year, 2019, -1))

    return render_template('inspection_detail_view.html',
                           vehicles=vehicles,
                           inspections=inspections,
                           selected_vehicle=selected_vehicle,
                           vehicle_id=vehicle_id,
                           start_date=start_date_str,
                           end_date=end_date_str,
                           selected_year=year,
                           years=years,
                           current_year=current_year)

@app.route('/reports/vehicle-inspections/detailed-export')
def export_detailed_inspections():
    """Export detailed vehicle inspection logs with all checklist items to CSV"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        # Get query parameters
        month_param = request.args.get('month')  # Format: YYYY-MM from HTML month input
        month = request.args.get('month') if not month_param or '-' in month_param else request.args.get('month')
        year = request.args.get('year')
        week = request.args.get('week')  # 'current' for current week

        output = StringIO()
        cw = csv.writer(output)

        # Determine date range for filtering
        start_date = None
        end_date = None
        title_suffix = 'ALL TIME'
        filename_suffix = 'all_time'

        if week == 'current':
            # Get current week (Sunday to Saturday)
            now = datetime.now(central)
            days_since_sunday = (now.weekday() + 1) % 7
            start_date = (now - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_date = start_date + timedelta(days=6, hours=23, minutes=59, seconds=59)
            title_suffix = f'WEEK OF {start_date.strftime("%B %d, %Y")}'
            filename_suffix = f'week_{start_date.strftime("%Y_%m_%d")}'
        elif month_param and '-' in month_param:
            # Handle YYYY-MM format from HTML month input
            year_val, month_val = month_param.split('-')
            title_suffix = datetime(int(year_val), int(month_val), 1).strftime('%B %Y')
            filename_suffix = f'{year_val}_{month_val}'
            month = month_val
            year = year_val
        elif month and year:
            title_suffix = datetime(int(year), int(month), 1).strftime('%B %Y')
            filename_suffix = f'{year}_{int(month):02d}'

        # Header row
        cw.writerow([f'DETAILED VEHICLE INSPECTION REPORT - {title_suffix}'])
        cw.writerow([])
        cw.writerow(['Vehicle Code', 'Vehicle Name', 'Inspection Date', 'Inspector', 'Overall Result',
                     'Checklist Item Category', 'Checklist Item', 'Item Status', 'Item Notes', 'Additional Notes'])

        vehicles = db_helpers.get_all_vehicles()

        for vehicle in vehicles:
            history = db_helpers.get_vehicle_inspection_history(vehicle['id'], limit=1000)

            for inspection in history:
                inspection_date = datetime.fromisoformat(inspection['date'])

                # Filter by date range
                if week == 'current':
                    if not (start_date <= inspection_date <= end_date):
                        continue
                elif month and year:
                    if inspection_date.month != int(month) or inspection_date.year != int(year):
                        continue

                date_str = inspection_date.strftime('%Y-%m-%d %I:%M %p')
                result = 'PASSED' if inspection['passed'] else 'FAILED'
                vehicle_code = vehicle.get('vehicle_code', vehicle.get('code', 'N/A'))
                vehicle_name = vehicle['name']
                inspector = inspection['inspector']
                additional_notes = inspection.get('notes', '')

                # Get detailed inspection results
                details = db_helpers.get_inspection_details(inspection['id'])

                if details:
                    # Write one row for each checklist item
                    for detail in details:
                        item_status = detail['status'].upper()
                        cw.writerow([
                            vehicle_code,
                            vehicle_name,
                            date_str,
                            inspector,
                            result,
                            detail.get('category', 'N/A'),
                            detail['description'],
                            item_status,
                            detail.get('notes', ''),
                            additional_notes
                        ])
                else:
                    # If no details, write just the inspection summary
                    cw.writerow([
                        vehicle_code,
                        vehicle_name,
                        date_str,
                        inspector,
                        result,
                        'N/A',
                        'No detailed items recorded',
                        'N/A',
                        '',
                        additional_notes
                    ])

        output.seek(0)

        # Generate filename
        filename = f'detailed_inspections_{filename_suffix}.csv'

        return send_file(
            BytesIO(output.getvalue().encode('utf-8')),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        print(f"Error exporting detailed inspections: {str(e)}")
        flash(f'Error exporting detailed inspections: {str(e)}')
        return redirect(url_for('vehicle_inspection_reports'))

@app.route('/reports/vehicle-inspections/detailed-export-pdf')
def export_detailed_inspections_pdf():
    """Export detailed vehicle inspection logs with all checklist items to PDF"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    try:
        month_param = request.args.get('month')  # Format: YYYY-MM from HTML month input
        month = request.args.get('month') if not month_param or '-' in month_param else request.args.get('month')
        year = request.args.get('year')
        week = request.args.get('week')  # 'current' for current week

        # Determine date range for filtering
        start_date = None
        end_date = None
        title_suffix = 'ALL TIME'
        filename_suffix = 'all_time'

        if week == 'current':
            now = datetime.now(central)
            days_since_sunday = (now.weekday() + 1) % 7
            start_date = (now - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_date = start_date + timedelta(days=6, hours=23, minutes=59, seconds=59)
            title_suffix = f'Week of {start_date.strftime("%B %d, %Y")}'
            filename_suffix = f'week_{start_date.strftime("%Y_%m_%d")}'
        elif month_param and '-' in month_param:
            year_val, month_val = month_param.split('-')
            title_suffix = datetime(int(year_val), int(month_val), 1).strftime('%B %Y')
            filename_suffix = f'{year_val}_{month_val}'
            month = month_val
            year = year_val
        elif month and year:
            title_suffix = datetime(int(year), int(month), 1).strftime('%B %Y')
            filename_suffix = f'{year}_{int(month):02d}'

        # Build table data
        data = [['Vehicle', 'Date', 'Inspector', 'Result', 'Category', 'Item', 'Status', 'Notes']]

        vehicles = db_helpers.get_all_vehicles()
        for vehicle in vehicles:
            history = db_helpers.get_vehicle_inspection_history(vehicle['id'], limit=1000)
            for insp in history:
                insp_date = datetime.fromisoformat(insp['date'])

                # Filter by date range
                if week == 'current':
                    if not (start_date <= insp_date <= end_date):
                        continue
                elif month and year:
                    if insp_date.month != int(month) or insp_date.year != int(year):
                        continue

                date_str = insp_date.strftime('%m/%d/%y %I:%M%p')
                result = 'PASS' if insp['passed'] else 'FAIL'
                vehicle_name = vehicle['name']
                inspector = insp['inspector']

                # Get detailed inspection results
                details = db_helpers.get_inspection_details(insp['id'])

                if details:
                    for detail in details:
                        item_status = detail['status'].upper()
                        item_notes = detail.get('notes', '')
                        # Truncate long notes for PDF display
                        if len(item_notes) > 40:
                            item_notes = item_notes[:37] + '...'

                        data.append([
                            vehicle_name,
                            date_str,
                            inspector,
                            result,
                            detail.get('category', 'N/A'),
                            detail['description'],
                            item_status,
                            item_notes
                        ])
                else:
                    data.append([
                        vehicle_name,
                        date_str,
                        inspector,
                        result,
                        'N/A',
                        'No items recorded',
                        'N/A',
                        ''
                    ])

        # Create PDF
        pdf = SimpleDocTemplate(
            BytesIO(),
            pagesize=landscape(letter),
            topMargin=0.5*inch,
            bottomMargin=0.5*inch,
            leftMargin=0.5*inch,
            rightMargin=0.5*inch
        )

        # Build elements
        elements = []
        styles = getSampleStyleSheet()

        # Title
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=16,
            textColor=colors.HexColor('#1e3c72'),
            spaceAfter=20,
            alignment=1  # Center
        )
        elements.append(Paragraph(f'Detailed Vehicle Inspection Report', title_style))
        elements.append(Paragraph(f'{title_suffix}', title_style))
        elements.append(Spacer(1, 0.2*inch))

        # Table style
        table_style = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e3c72')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 9),
            ('FONTSIZE', (0, 1), (-1, -1), 7),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('TOPPADDING', (0, 1), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8f9fa')])
        ])

        # Column widths for landscape orientation
        col_widths = [1.2*inch, 1*inch, 1*inch, 0.6*inch, 0.8*inch, 2*inch, 0.6*inch, 1.3*inch]

        table = Table(data, colWidths=col_widths, repeatRows=1)
        table.setStyle(table_style)
        elements.append(table)

        # Generate PDF
        buffer = BytesIO()
        pdf_obj = SimpleDocTemplate(
            buffer,
            pagesize=landscape(letter),
            topMargin=0.5*inch,
            bottomMargin=0.5*inch,
            leftMargin=0.5*inch,
            rightMargin=0.5*inch
        )
        pdf_obj.build(elements)
        buffer.seek(0)

        filename = f'detailed_inspections_{filename_suffix}.pdf'

        return send_file(
            buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        print(f"Error exporting detailed inspections PDF: {str(e)}")
        flash(f'Error exporting detailed inspections PDF: {str(e)}')
        return redirect(url_for('vehicle_inspection_reports'))

@app.route('/reports/hours', methods=['GET', 'POST'])
def hours_report():
    """Firefighter hours report"""
    try:
        start_date = request.args.get('start_date') or request.form.get('start_date')
        end_date = request.args.get('end_date') or request.form.get('end_date')
        firefighter_id = request.args.get('firefighter_id') or request.form.get('firefighter_id')
        export_format = request.args.get('export')

        if firefighter_id:
            firefighter_id = int(firefighter_id) if firefighter_id else None

        report_data = db_helpers.get_hours_report(start_date, end_date, firefighter_id)

        # Export to Excel
        if export_format == 'excel':
            wb = Workbook()
            ws = wb.active
            ws.title = "Hours Report"

            # Header styling
            header_fill = PatternFill(start_color="1F4788", end_color="1F4788", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=12)

            # Headers
            headers = ['Date', 'Firefighter #', 'Name', 'Activity', 'Time In', 'Time Out', 'Hours']
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center', vertical='center')

            # Data rows
            for row_num, entry in enumerate(report_data['data'], 2):
                ws.cell(row=row_num, column=1, value=entry['date'])
                ws.cell(row=row_num, column=2, value=entry['firefighter_number'])
                ws.cell(row=row_num, column=3, value=entry['firefighter_name'])
                ws.cell(row=row_num, column=4, value=entry['activity'])
                ws.cell(row=row_num, column=5, value=entry['time_in'])
                ws.cell(row=row_num, column=6, value=entry['time_out'] or 'Active')
                ws.cell(row=row_num, column=7, value=entry['hours'])

            # Total row
            total_row = len(report_data['data']) + 2
            ws.cell(row=total_row, column=6, value='TOTAL:').font = Font(bold=True)
            ws.cell(row=total_row, column=7, value=report_data['total_hours']).font = Font(bold=True)

            # Adjust column widths
            for col_num in range(1, 8):
                ws.column_dimensions[get_column_letter(col_num)].width = 18

            # Save to BytesIO
            output = BytesIO()
            wb.save(output)
            output.seek(0)

            filename = f"hours_report_{datetime.now().strftime('%Y%m%d')}.xlsx"
            return send_file(output, download_name=filename, as_attachment=True,
                           mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        # Get all firefighters for filter dropdown
        firefighters = db_helpers.get_all_firefighters()

        return render_template('report_hours.html',
                             report=report_data,
                             firefighters=firefighters,
                             start_date=start_date,
                             end_date=end_date,
                             selected_firefighter=firefighter_id)

    except Exception as e:
        logger.error(f"Hours report error: {str(e)}")
        flash('An error occurred while generating the report.')
        return redirect(url_for('reports_menu'))

@app.route('/reports/firefighter-summary', methods=['GET', 'POST'])
def firefighter_summary_report():
    """Firefighter summary report"""
    try:
        start_date = request.args.get('start_date') or request.form.get('start_date')
        end_date = request.args.get('end_date') or request.form.get('end_date')
        export_format = request.args.get('export')

        report_data = db_helpers.get_firefighter_summary_report(start_date, end_date)

        # Export to Excel
        if export_format == 'excel':
            wb = Workbook()
            ws = wb.active
            ws.title = "Firefighter Summary"

            header_fill = PatternFill(start_color="1F4788", end_color="1F4788", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=12)

            headers = ['Firefighter #', 'Name', 'Days Worked', 'Sessions', 'Total Hours']
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center')

            for row_num, entry in enumerate(report_data['data'], 2):
                ws.cell(row=row_num, column=1, value=entry['firefighter_number'])
                ws.cell(row=row_num, column=2, value=entry['firefighter_name'])
                ws.cell(row=row_num, column=3, value=entry['days_worked'])
                ws.cell(row=row_num, column=4, value=entry['sessions'])
                ws.cell(row=row_num, column=5, value=entry['total_hours'])

            total_row = len(report_data['data']) + 2
            ws.cell(row=total_row, column=4, value='TOTAL:').font = Font(bold=True)
            ws.cell(row=total_row, column=5, value=report_data['total_hours']).font = Font(bold=True)

            for col_num in range(1, 6):
                ws.column_dimensions[get_column_letter(col_num)].width = 18

            output = BytesIO()
            wb.save(output)
            output.seek(0)

            filename = f"firefighter_summary_{datetime.now().strftime('%Y%m%d')}.xlsx"
            return send_file(output, download_name=filename, as_attachment=True,
                           mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        return render_template('report_firefighter_summary.html',
                             report=report_data,
                             start_date=start_date,
                             end_date=end_date)

    except Exception as e:
        logger.error(f"Firefighter summary report error: {str(e)}")
        flash('An error occurred while generating the report.')
        return redirect(url_for('reports_menu'))

@app.route('/reports/activity', methods=['GET', 'POST'])
def activity_report():
    """Activity breakdown report"""
    try:
        start_date = request.args.get('start_date') or request.form.get('start_date')
        end_date = request.args.get('end_date') or request.form.get('end_date')
        export_format = request.args.get('export')

        report_data = db_helpers.get_activity_report(start_date, end_date)

        # Export to Excel
        if export_format == 'excel':
            wb = Workbook()
            ws = wb.active
            ws.title = "Activity Report"

            header_fill = PatternFill(start_color="1F4788", end_color="1F4788", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=12)

            headers = ['Activity Type', 'Sessions', 'Unique Firefighters', 'Total Hours']
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center')

            for row_num, entry in enumerate(report_data['data'], 2):
                ws.cell(row=row_num, column=1, value=entry['activity'])
                ws.cell(row=row_num, column=2, value=entry['sessions'])
                ws.cell(row=row_num, column=3, value=entry['unique_firefighters'])
                ws.cell(row=row_num, column=4, value=entry['total_hours'])

            total_row = len(report_data['data']) + 2
            ws.cell(row=total_row, column=3, value='TOTAL:').font = Font(bold=True)
            ws.cell(row=total_row, column=4, value=report_data['total_hours']).font = Font(bold=True)

            for col_num in range(1, 5):
                ws.column_dimensions[get_column_letter(col_num)].width = 22

            output = BytesIO()
            wb.save(output)
            output.seek(0)

            filename = f"activity_report_{datetime.now().strftime('%Y%m%d')}.xlsx"
            return send_file(output, download_name=filename, as_attachment=True,
                           mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        return render_template('report_activity.html',
                             report=report_data,
                             start_date=start_date,
                             end_date=end_date)

    except Exception as e:
        logger.error(f"Activity report error: {str(e)}")
        flash('An error occurred while generating the report.')
        return redirect(url_for('reports_menu'))

@app.route('/reports/maintenance-costs', methods=['GET', 'POST'])
def maintenance_costs_report():
    """Maintenance costs report"""
    try:
        start_date = request.args.get('start_date') or request.form.get('start_date')
        end_date = request.args.get('end_date') or request.form.get('end_date')
        vehicle_id = request.args.get('vehicle_id') or request.form.get('vehicle_id')
        export_format = request.args.get('export')

        if vehicle_id:
            vehicle_id = int(vehicle_id) if vehicle_id else None

        report_data = db_helpers.get_maintenance_cost_report(start_date, end_date, vehicle_id)

        # Export to Excel
        if export_format == 'excel':
            wb = Workbook()
            ws = wb.active
            ws.title = "Maintenance Costs"

            header_fill = PatternFill(start_color="1F4788", end_color="1F4788", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=12)

            headers = ['Date', 'Vehicle', 'WO #', 'Title', 'Status', 'Priority', 'Labor Cost', 'Parts Cost', 'Total Cost']
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center')

            for row_num, entry in enumerate(report_data['data'], 2):
                ws.cell(row=row_num, column=1, value=entry['reported_date'])
                ws.cell(row=row_num, column=2, value=f"{entry['vehicle_name']} ({entry['vehicle_code']})")
                ws.cell(row=row_num, column=3, value=entry['work_order_id'])
                ws.cell(row=row_num, column=4, value=entry['title'])
                ws.cell(row=row_num, column=5, value=entry['status'])
                ws.cell(row=row_num, column=6, value=entry['priority'])
                ws.cell(row=row_num, column=7, value=f"${entry['labor_cost']:.2f}")
                ws.cell(row=row_num, column=8, value=f"${entry['parts_cost']:.2f}")
                ws.cell(row=row_num, column=9, value=f"${entry['total_cost']:.2f}")

            total_row = len(report_data['data']) + 2
            ws.cell(row=total_row, column=6, value='TOTALS:').font = Font(bold=True)
            ws.cell(row=total_row, column=7, value=f"${report_data['total_labor_cost']:.2f}").font = Font(bold=True)
            ws.cell(row=total_row, column=8, value=f"${report_data['total_parts_cost']:.2f}").font = Font(bold=True)
            ws.cell(row=total_row, column=9, value=f"${report_data['total_cost']:.2f}").font = Font(bold=True)

            for col_num in range(1, 10):
                ws.column_dimensions[get_column_letter(col_num)].width = 16

            output = BytesIO()
            wb.save(output)
            output.seek(0)

            filename = f"maintenance_costs_{datetime.now().strftime('%Y%m%d')}.xlsx"
            return send_file(output, download_name=filename, as_attachment=True,
                           mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        vehicles = db_helpers.get_all_vehicles()

        return render_template('report_maintenance_costs.html',
                             report=report_data,
                             vehicles=vehicles,
                             start_date=start_date,
                             end_date=end_date,
                             selected_vehicle=vehicle_id)

    except Exception as e:
        logger.error(f"Maintenance costs report error: {str(e)}", exc_info=True)
        flash(f'An error occurred while generating the report: {str(e)}')
        return redirect(url_for('reports_menu'))

@app.route('/reports/inventory-value', methods=['GET'])
def inventory_value_report():
    """Inventory value report"""
    try:
        export_format = request.args.get('export')

        report_data = db_helpers.get_inventory_value_report()

        # Export to Excel
        if export_format == 'excel':
            wb = Workbook()

            # Station Inventory Sheet
            ws1 = wb.active
            ws1.title = "Station Inventory"

            header_fill = PatternFill(start_color="1F4788", end_color="1F4788", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=12)

            headers = ['Location', 'Item Name', 'Category', 'Quantity', 'Cost/Unit', 'Total Value']
            for col_num, header in enumerate(headers, 1):
                cell = ws1.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center')

            for row_num, entry in enumerate(report_data['station_inventory'], 2):
                ws1.cell(row=row_num, column=1, value=entry['location'])
                ws1.cell(row=row_num, column=2, value=entry['item_name'])
                ws1.cell(row=row_num, column=3, value=entry['category'])
                ws1.cell(row=row_num, column=4, value=entry['quantity'])
                ws1.cell(row=row_num, column=5, value=f"${entry['cost_per_unit']:.2f}")
                ws1.cell(row=row_num, column=6, value=f"${entry['total_value']:.2f}")

            total_row = len(report_data['station_inventory']) + 2
            ws1.cell(row=total_row, column=5, value='TOTAL:').font = Font(bold=True)
            ws1.cell(row=total_row, column=6, value=f"${report_data['station_total']:.2f}").font = Font(bold=True)

            for col_num in range(1, 7):
                ws1.column_dimensions[get_column_letter(col_num)].width = 18

            # Vehicle Inventory Sheet
            ws2 = wb.create_sheet(title="Vehicle Inventory")

            for col_num, header in enumerate(headers, 1):
                cell = ws2.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center')

            for row_num, entry in enumerate(report_data['vehicle_inventory'], 2):
                ws2.cell(row=row_num, column=1, value=entry['location'])
                ws2.cell(row=row_num, column=2, value=entry['item_name'])
                ws2.cell(row=row_num, column=3, value=entry['category'])
                ws2.cell(row=row_num, column=4, value=entry['quantity'])
                ws2.cell(row=row_num, column=5, value=f"${entry['cost_per_unit']:.2f}")
                ws2.cell(row=row_num, column=6, value=f"${entry['total_value']:.2f}")

            total_row = len(report_data['vehicle_inventory']) + 2
            ws2.cell(row=total_row, column=5, value='TOTAL:').font = Font(bold=True)
            ws2.cell(row=total_row, column=6, value=f"${report_data['vehicle_total']:.2f}").font = Font(bold=True)

            for col_num in range(1, 7):
                ws2.column_dimensions[get_column_letter(col_num)].width = 18

            output = BytesIO()
            wb.save(output)
            output.seek(0)

            filename = f"inventory_value_{datetime.now().strftime('%Y%m%d')}.xlsx"
            return send_file(output, download_name=filename, as_attachment=True,
                           mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        return render_template('report_inventory_value.html', report=report_data)

    except Exception as e:
        logger.error(f"Inventory value report error: {str(e)}")
        flash('An error occurred while generating the report.')
        return redirect(url_for('reports_menu'))

# ========== ISO HOSE TESTING ROUTES ==========

@app.route('/iso-hose-testing')
@require_permission('hose_testing')
def iso_hose_testing():
    """Main ISO hose testing page"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    hoses = db_helpers.get_hoses_on_vehicles()
    current_year = datetime.now().year
    summary = db_helpers.get_hose_testing_summary(current_year)

    return render_template('iso_hose_testing.html',
                         hoses=hoses,
                         current_year=current_year,
                         summary=summary)

@app.route('/iso-hose-testing/annual-test/<int:test_year>')
def annual_hose_test(test_year):
    """Annual testing interface for a specific year"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    from datetime import datetime
    current_year = datetime.now().year

    # Get all hoses
    all_hoses = db_helpers.get_hoses_on_vehicles()

    # If viewing current year, show hoses tested last year OR already tested this year OR new hoses with no history
    # If viewing future year, show only hoses tested in previous year (baseline)
    if test_year == current_year:
        # Current year: show ALL in-service hoses — every hose needs annual testing
        hoses = []
        for hose in all_hoses:
            tests = db_helpers.get_hose_test_history(hose['id'], years=None)
            hoses.append(hose)
            hose['test'] = next((t for t in tests if t['test_year'] == test_year), None)
    elif test_year > current_year:
        # Future year: only show hoses tested in previous year (baseline)
        previous_year = test_year - 1
        hoses = []
        for hose in all_hoses:
            tests = db_helpers.get_hose_test_history(hose['id'], years=None)
            was_tested_last_year = any(t['test_year'] == previous_year for t in tests)
            if was_tested_last_year:
                hoses.append(hose)
                hose['test'] = next((t for t in tests if t['test_year'] == test_year), None)
    else:
        # Historical year - show all hoses that existed then
        hoses = all_hoses
        for hose in hoses:
            tests = db_helpers.get_hose_test_history(hose['id'], years=None)
            hose['test'] = next((t for t in tests if t['test_year'] == test_year), None)

    summary = db_helpers.get_hose_testing_summary(test_year)

    # Get all active vehicles for the dropdown
    vehicles = db_helpers.get_all_vehicles()

    return render_template('annual_hose_test.html',
                         hoses=hoses,
                         test_year=test_year,
                         summary=summary,
                         vehicles=vehicles)

@app.route('/iso-hose-testing/save-test', methods=['POST'])
def save_hose_test():
    """Save a hose test result"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        item_id = int(request.form['item_id'])
        test_year = int(request.form['test_year'])
        test_date = request.form['test_date']
        test_result = request.form['test_result']
        test_pressure = request.form.get('test_pressure')
        failure_reason = request.form.get('failure_reason', '')
        repair_status = request.form.get('repair_status', '')

        success, message = db_helpers.save_hose_test(
            item_id=item_id,
            test_year=test_year,
            test_date=test_date,
            test_result=test_result,
            test_pressure=int(test_pressure) if test_pressure else None,
            tested_by=None,  # No longer using tested_by field
            failure_reason=failure_reason if failure_reason else None,
            repair_status=repair_status if repair_status else None
        )

        if success:
            # If marked as Complete Loss, remove from vehicle
            if repair_status == 'Complete Loss':
                conn = db_helpers.get_db_connection()
                cursor = conn.cursor()
                cursor.execute('DELETE FROM vehicle_inventory WHERE item_id = ?', (item_id,))
                conn.commit()
                conn.close()
                logger.info(f"Hose {item_id} marked as Complete Loss and removed from vehicle")

            return jsonify({'success': True, 'message': message})
        else:
            return jsonify({'success': False, 'error': message}), 500

    except Exception as e:
        logger.error(f"Error saving hose test: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/iso-hose-testing/move-hose', methods=['POST'])
def move_hose():
    """Move a hose to a different vehicle or station spare location"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        item_id = int(request.form['item_id'])
        location_value = request.form['location_value']  # Format: "vehicle_123" or "spare_Station 1"

        conn = db_helpers.get_db_connection()
        cursor = conn.cursor()

        # First, always remove from vehicle_inventory
        cursor.execute('DELETE FROM vehicle_inventory WHERE item_id = ?', (item_id,))

        if location_value.startswith('vehicle_'):
            # Moving to a vehicle
            new_vehicle_id = int(location_value.replace('vehicle_', ''))

            # Clear location_type
            cursor.execute('UPDATE inventory_items SET location_type = NULL WHERE id = ?', (item_id,))
            conn.commit()
            conn.close()

            # Add to vehicle (quantity=1 for hoses)
            success, message = db_helpers.add_item_to_vehicle(new_vehicle_id, item_id, quantity=1)

            if success:
                return jsonify({'success': True, 'message': 'Hose moved to vehicle'})
            else:
                return jsonify({'success': False, 'error': message}), 500

        elif location_value.startswith('spare_'):
            # Moving to station spares
            station_name = location_value.replace('spare_', '')
            location_type = f"{station_name} Spares"

            # Set location_type (hose is no longer on a vehicle)
            cursor.execute('UPDATE inventory_items SET location_type = ? WHERE id = ?', (location_type, item_id))
            conn.commit()
            conn.close()

            return jsonify({'success': True, 'message': f'Hose moved to {location_type}'})

        else:
            conn.close()
            return jsonify({'success': False, 'error': 'Invalid location value'}), 400

    except Exception as e:
        logger.error(f"Error moving hose: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/iso-hose-testing/add-hose', methods=['POST'])
def add_hose():
    """Add a new hose to inventory"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        hose_id = request.form['item_code'].strip()  # This is the physical ID on the hose
        diameter = float(request.form['diameter'])
        vehicle_id = int(request.form['vehicle_id'])
        hose_type = request.form.get('hose_type', 'Fire Hose')

        # Create the hose in inventory
        conn = db_helpers.get_db_connection()
        cursor = conn.cursor()

        # Use HOSE- prefix for internal item_code to prevent conflicts with other inventory
        internal_code = f'HOSE-{hose_id}'

        # Check if this hose ID already exists
        cursor.execute('SELECT id FROM inventory_items WHERE item_code = ?', (internal_code,))
        existing = cursor.fetchone()

        if existing:
            conn.close()
            return jsonify({'success': False, 'error': f'Hose "{hose_id}" already exists in inventory'}), 400

        cursor.execute('''
            INSERT INTO inventory_items
            (name, item_code, category, diameter, hose_type, unit_of_measure)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (hose_id, internal_code, 'Hose', diameter, hose_type, 'each'))

        conn.commit()
        item_id = cursor.lastrowid
        conn.close()

        if item_id:
            # Assign to vehicle (quantity=1 for hoses)
            success, message = db_helpers.add_item_to_vehicle(vehicle_id, item_id, quantity=1)
            if success:
                return jsonify({'success': True, 'message': 'Hose added successfully', 'item_id': item_id, 'item_code': hose_id})
            else:
                return jsonify({'success': False, 'error': message}), 500
        else:
            return jsonify({'success': False, 'error': 'Failed to create hose'}), 500

    except Exception as e:
        logger.error(f"Error adding hose: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/iso-hose-testing/delete-hose', methods=['POST'])
def delete_hose():
    """Delete a hose from inventory"""
    if not session.get('logged_in'):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        item_id = int(request.form['item_id'])

        conn = db_helpers.get_db_connection()
        cursor = conn.cursor()

        # Delete from vehicle_inventory first (if assigned)
        cursor.execute('DELETE FROM vehicle_inventory WHERE item_id = ?', (item_id,))

        # Delete all test records
        cursor.execute('DELETE FROM iso_hose_tests WHERE item_id = ?', (item_id,))

        # Delete from inventory_items
        cursor.execute('DELETE FROM inventory_items WHERE id = ?', (item_id,))

        conn.commit()
        conn.close()

        logger.info(f"Hose {item_id} deleted successfully")
        return jsonify({'success': True, 'message': 'Hose deleted successfully'})

    except Exception as e:
        logger.error(f"Error deleting hose: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/iso-hose-testing/compliance-review')
def hose_compliance_review():
    """Internal admin page for hose compliance review and year closeout"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    from datetime import datetime
    current_year = int(db_helpers.get_setting('hose_testing_current_year', str(datetime.now().year)))

    compliance = db_helpers.get_hose_compliance_data(current_year)

    return render_template('hose_compliance_review.html',
                         compliance=compliance,
                         current_year=current_year,
                         can_close_year=compliance['can_close_year'])

@app.route('/iso-hose-testing/close-year', methods=['POST'])
def close_testing_year():
    """Close out a testing year and prepare for next year"""
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))

    year = int(request.form['year'])
    result = db_helpers.close_testing_year(year)

    if result['success']:
        flash(f"✓ {result['message']}")
    else:
        flash(f"Error: {result.get('message', 'Unknown error')}")

    return redirect(url_for('hose_compliance_review'))

@app.route('/reports/iso-hose-testing')
def iso_hose_testing_report():
    """ISO Hose Testing Report"""
    if not session.get('logged_in'):
        return redirect(url_for('admin'))

    # Get year parameter or default to current year
    year = request.args.get('year', type=int)
    if not year:
        year = datetime.now().year

    export_format = request.args.get('export', '').lower()

    # Get all tested hoses for the year
    conn = db_helpers.get_db_connection()
    cursor = conn.cursor()

    cursor.execute('''
        SELECT
            i.name as hose_id,
            i.diameter,
            t.test_pressure,
            t.test_result,
            t.test_date,
            v.vehicle_code,
            t.failure_reason,
            t.repair_status
        FROM iso_hose_tests t
        JOIN inventory_items i ON t.item_id = i.id
        LEFT JOIN vehicle_inventory vi ON i.id = vi.item_id
        LEFT JOIN vehicles v ON vi.vehicle_id = v.id
        WHERE t.test_year = ?
        AND t.test_date IS NOT NULL
        ORDER BY v.vehicle_code, i.name
    ''', (year,))

    hoses = []
    for row in cursor.fetchall():
        hoses.append({
            'hose_id': row[0],
            'diameter': row[1],
            'test_pressure': row[2] or 250,
            'test_result': row[3],
            'test_date': row[4],
            'vehicle_code': row[5] or 'Unassigned',
            'failure_reason': row[6] or '',
            'repair_status': row[7] or ''
        })

    conn.close()

    # Handle CSV export
    if export_format == 'csv':
        import csv
        from io import StringIO

        output = StringIO()
        writer = csv.writer(output)

        # Write header
        writer.writerow(['Vehicle', 'Hose ID', 'Size', 'Test PSI', 'Status', 'Test Date', 'Failure Reason', 'Repair Status'])

        # Write data
        for hose in hoses:
            writer.writerow([
                hose['vehicle_code'],
                hose['hose_id'],
                f"{hose['diameter']}\"",
                f"{hose['test_pressure']} PSI",
                hose['test_result'],
                hose['test_date'],
                hose['failure_reason'],
                hose['repair_status']
            ])

        output.seek(0)
        return send_file(
            BytesIO(output.getvalue().encode('utf-8')),
            mimetype='text/csv',
            as_attachment=True,
            download_name=f'ISO_Hose_Testing_{year}.csv'
        )

    # Handle PDF export using ReportLab (same as other reports)
    if export_format == 'pdf':
        try:
            buffer = BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=landscape(letter),
                                  topMargin=0.5*inch, bottomMargin=0.5*inch)
            elements = []
            styles = getSampleStyleSheet()

            # Title
            title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'],
                                       alignment=TA_CENTER, fontSize=18, spaceAfter=20)
            title = Paragraph(f"<b>ISO HOSE TESTING REPORT - {year}</b>", title_style)
            elements.append(title)
            elements.append(Spacer(1, 0.25*inch))

            # Summary statistics
            total_tested = len(hoses)
            passed = len([h for h in hoses if h['test_result'] == 'PASS'])
            failed = len([h for h in hoses if h['test_result'] == 'FAIL'])

            summary_text = f"Total Tested: {total_tested} | Passed: {passed} | Failed: {failed}"
            summary = Paragraph(summary_text, styles['Normal'])
            elements.append(summary)
            elements.append(Spacer(1, 0.25*inch))

            # Table data
            data = [['Vehicle', 'Hose ID', 'Size', 'Test PSI', 'Status', 'Test Date', 'Notes']]

            for hose in hoses:
                notes = ''
                if hose['failure_reason']:
                    notes = hose['failure_reason']
                if hose['repair_status']:
                    notes += (' - ' if notes else '') + hose['repair_status']

                data.append([
                    hose['vehicle_code'],
                    hose['hose_id'],
                    f"{hose['diameter']}\"",
                    f"{hose['test_pressure']} PSI",
                    hose['test_result'],
                    hose['test_date'],
                    notes[:30] if notes else ''  # Limit notes length
                ])

            # Create table
            table = Table(data, colWidths=[1.2*inch, 1.2*inch, 0.8*inch, 1*inch, 1*inch, 1.2*inch, 2.5*inch])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('FONTSIZE', (0, 1), (-1, -1), 9),
            ]))
            elements.append(table)

            doc.build(elements)
            buffer.seek(0)

            return send_file(buffer, mimetype='application/pdf',
                           as_attachment=True,
                           download_name=f'ISO_Hose_Testing_{year}.pdf')

        except Exception as e:
            logger.error(f"PDF Export error: {str(e)}")
            flash('An error occurred during PDF export.')
            return redirect(url_for('iso_hose_testing_report', year=year))

    # Get available years
    available_years = db_helpers.get_available_test_years()
    if year not in available_years:
        available_years = sorted(set(available_years) | {year}, reverse=True)

    return render_template('reports/iso_hose_testing_report.html',
                         hoses=hoses,
                         year=year,
                         available_years=available_years)

# ---------------------------------------------------------------------------
# Radio Live Transcription
# ---------------------------------------------------------------------------
import json
import threading
import glob

_radio_lock = threading.Lock()
_radio_dir = os.path.join(os.path.dirname(__file__), 'radio_logs')
os.makedirs(_radio_dir, exist_ok=True)

def _today_log_path():
    return os.path.join(_radio_dir, f"radio_{datetime.now().strftime('%Y-%m-%d')}.json")

def _load_radio_log(path=None):
    path = path or _today_log_path()
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return []

def _save_radio_log(entries, path=None):
    path = path or _today_log_path()
    with open(path, 'w') as f:
        json.dump(entries, f)

@app.route('/radio/live')
@require_permission('radio')
def radio_live():
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))
    with _radio_lock:
        entries = _load_radio_log()
    dates = sorted([
        os.path.basename(p).replace('radio_', '').replace('.json', '')
        for p in glob.glob(os.path.join(_radio_dir, 'radio_*.json'))
    ], reverse=True)
    return render_template('radio_live.html', entries=list(reversed(entries)), dates=dates,
                            logged_in=bool(session.get('logged_in')))

@app.route('/radio/archive/<date>')
def radio_archive(date):
    if not session.get('logged_in'):
        flash('Please log in first!')
        return redirect(url_for('admin'))
    path = os.path.join(_radio_dir, f'radio_{date}.json')
    with _radio_lock:
        entries = _load_radio_log(path)
    dates = sorted([
        os.path.basename(p).replace('radio_', '').replace('.json', '')
        for p in glob.glob(os.path.join(_radio_dir, 'radio_*.json'))
    ], reverse=True)
    return render_template('radio_live.html', entries=list(reversed(entries)), dates=dates, viewing_date=date,
                            logged_in=bool(session.get('logged_in')))

@app.route('/api/radio/transcription', methods=['POST'])
def radio_transcription():
    data = request.get_json(silent=True)
    if not data or 'text' not in data:
        return jsonify({'error': 'missing text'}), 400
    entry = {
        'text': data['text'],
        'timestamp': data.get('timestamp', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    }
    with _radio_lock:
        entries = _load_radio_log()
        entries.append(entry)
        _save_radio_log(entries)
    return jsonify({'ok': True})

@app.route('/api/radio/entries')
def radio_entries():
    if not session.get('logged_in'):
        return jsonify({'error': 'unauthorized'}), 403
    with _radio_lock:
        entries = _load_radio_log()
    return jsonify(list(reversed(entries[-50:])))

@app.route('/api/radio/clear', methods=['POST'])
def radio_clear():
    if not session.get('logged_in'):
        return jsonify({'error': 'unauthorized'}), 403
    with _radio_lock:
        _save_radio_log([])
    return jsonify({'ok': True})

# ========== SCBA AIR BOTTLE ROUTES ==========

@app.route('/scba')
@require_permission('scba')
def scba_bottles():
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    bottles = db_helpers.get_all_scba_bottles()
    composite = [b for b in bottles if b['bottle_type'] == 'composite']
    aluminum  = [b for b in bottles if b['bottle_type'] == 'aluminum']
    scba_alerts = db_helpers.get_scba_alerts()
    users = [u for u in db_helpers.get_all_users() if u.get('email') and u.get('is_active')]
    scba_contact_email = db_helpers.get_setting('scba_notify_email', '')
    user_emails = {u['email'] for u in users}
    stored = [e.strip() for e in scba_contact_email.split(',') if e.strip()]
    extra_emails = ', '.join(e for e in stored if e not in user_emails)
    return render_template('scba_bottles.html',
                           composite=composite, aluminum=aluminum,
                           scba_alerts=scba_alerts,
                           users=users,
                           scba_contact_email=scba_contact_email,
                           extra_emails=extra_emails)


@app.route('/scba/set-contact', methods=['POST'])
def scba_set_contact():
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    emails = request.form.getlist('contact_emails')
    extra_raw = request.form.get('extra_emails', '')
    extra = [e.strip() for e in extra_raw.replace(';', ',').split(',') if e.strip()]
    all_emails = list(dict.fromkeys(emails + extra))  # dedupe, preserve order
    combined = ','.join(all_emails)
    db_helpers.set_setting('scba_notify_email', combined)
    count = len(all_emails)
    flash(f'SCBA alert recipients updated ({count} recipient{"s" if count != 1 else ""}).', 'success')
    next_page = request.form.get('next', 'scba_bottles')
    return redirect(url_for(next_page))


@app.route('/scba/test-email')
def scba_test_email():
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from datetime import date

    to_addr   = 'mike@signpresenter.com'
    smtp_from = os.environ.get('SMTP_FROM_EMAIL', 'springvfd.alerts@gmail.com')
    smtp_pass = os.environ.get('SMTP_APP_PASSWORD', '')

    today = date.today().strftime('%B %d, %Y')

    # Sample bottles — one overdue, one upcoming — so you can see both sections
    sample_overdue = [{'bottle_type': 'composite', 'serial_number': '614561522',
                       'dot_spec': 'SP11194', 'location': 'P1/STN1',
                       'next_hydro_due': '2026-03-01', 'days_until': -178}]
    sample_warning = [{'bottle_type': 'aluminum',  'serial_number': 'T14782',
                       'dot_spec': '3AL-2216',   'location': 'E1/STN1',
                       'next_hydro_due': '2026-10-15', 'days_until': 66}]

    def bottle_rows(bottles, color, label):
        html = ''
        for b in bottles:
            days_str = (f"{abs(b['days_until'])} days overdue" if b['days_until'] < 0
                        else f"{b['days_until']} days remaining")
            html += f"""
            <tr>
              <td style="padding:8px 12px;border-bottom:1px solid #f1f5f9;">
                <strong>{b['bottle_type'].capitalize()}</strong><br>
                <span style="font-size:0.85em;color:#64748b;">#{b['serial_number']} &bull; {b['dot_spec']}</span>
              </td>
              <td style="padding:8px 12px;border-bottom:1px solid #f1f5f9;">{b['location']}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #f1f5f9;">{b['next_hydro_due']}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #f1f5f9;">
                <span style="background:{color};color:white;padding:2px 8px;border-radius:10px;font-size:0.8em;font-weight:600;">{label}</span><br>
                <span style="font-size:0.8em;color:#64748b;">{days_str}</span>
              </td>
            </tr>"""
        return html

    html_body = f"""
    <!DOCTYPE html><html><body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#f1f5f9;margin:0;padding:20px;">
    <div style="max-width:680px;margin:0 auto;background:white;border-radius:12px;overflow:hidden;box-shadow:0 4px 12px rgba(0,0,0,0.08);">
      <div style="background:linear-gradient(135deg,#1e3a5f,#2563eb);padding:24px 28px;color:white;">
        <div style="font-size:1.3rem;font-weight:700;">SVVFD SCBA Hydro Test Alert</div>
        <div style="font-size:0.85rem;opacity:0.8;margin-top:4px;">Spring Valley Volunteer Fire Department &bull; {today}</div>
        <div style="font-size:0.75rem;opacity:0.6;margin-top:6px;">⚠️ THIS IS A TEST EMAIL — sample data only</div>
      </div>
      <div style="padding:24px 28px;">
        <h2 style="color:#dc2626;margin:0 0 8px;">Overdue — Immediate Action Required</h2>
        <table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;border:1px solid #fca5a5;border-radius:8px;overflow:hidden;">
          <thead><tr style="background:#fee2e2;">
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#991b1b;">Bottle</th>
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#991b1b;">Location</th>
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#991b1b;">Due Date</th>
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#991b1b;">Status</th>
          </tr></thead>
          <tbody>{bottle_rows(sample_overdue, '#dc2626', 'OVERDUE')}</tbody>
        </table>
        <h2 style="color:#d97706;margin:24px 0 8px;">Due Within 90 Days</h2>
        <table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;border:1px solid #fcd34d;border-radius:8px;overflow:hidden;">
          <thead><tr style="background:#fffbeb;">
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#92400e;">Bottle</th>
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#92400e;">Location</th>
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#92400e;">Due Date</th>
            <th style="padding:10px 12px;text-align:left;font-size:0.8em;color:#92400e;">Status</th>
          </tr></thead>
          <tbody>{bottle_rows(sample_warning, '#d97706', 'DUE SOON')}</tbody>
        </table>
        <div style="margin-top:28px;padding-top:20px;border-top:1px solid #e2e8f0;text-align:center;">
          <a href="https://michealhelps.pythonanywhere.com/scba"
             style="background:#2563eb;color:white;padding:12px 28px;border-radius:8px;text-decoration:none;font-weight:600;display:inline-block;">
            View Full Bottle Inventory
          </a>
        </div>
      </div>
      <div style="background:#f8fafc;padding:14px 28px;text-align:center;font-size:0.78rem;color:#94a3b8;">
        Sent by SVVFD Alert System &bull; springvfd.alerts@gmail.com
      </div>
    </div>
    </body></html>"""

    plain = (f"TEST EMAIL — SVVFD SCBA Hydro Test Alert\nGenerated: {today}\n\n"
             "OVERDUE:\n  • Composite #614561522 | P1/STN1 | Due 2026-03-01 (178 days overdue)\n\n"
             "DUE SOON:\n  • Aluminum #T14782 | E1/STN1 | Due 2026-10-15 (66 days)\n\n"
             "View inventory: https://michealhelps.pythonanywhere.com/scba\n"
             "— SVVFD Alert System")

    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = '[TEST] SVVFD SCBA — Hydro Test Alert Sample'
        msg['From']    = f'SVVFD Alerts <{smtp_from}>'
        msg['To']      = to_addr
        msg.attach(MIMEText(plain, 'plain'))
        msg.attach(MIMEText(html_body, 'html'))
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            server.login(smtp_from, smtp_pass)
            server.sendmail(smtp_from, to_addr, msg.as_string())
        flash(f'Test email sent to {to_addr}', 'success')
    except Exception as e:
        flash(f'Email failed: {e}', 'danger')
    return redirect(url_for('scba_bottles'))


@app.route('/scba/add', methods=['POST'])
def scba_add():
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    try:
        db_helpers.add_scba_bottle(
            bottle_type         = request.form.get('bottle_type', '').strip(),
            dot_spec            = request.form.get('dot_spec', '').strip(),
            serial_number       = request.form.get('serial_number', '').strip(),
            manufacturer        = request.form.get('manufacturer', '').strip(),
            mfgr_date           = request.form.get('mfgr_date', '').strip() or None,
            hydro_date          = request.form.get('hydro_date', '').strip() or None,
            location            = request.form.get('location', '').strip(),
            station             = request.form.get('station', 'STN1').strip(),
            status              = request.form.get('status', 'active'),
            notes               = request.form.get('notes', '').strip(),
            out_of_service_date = request.form.get('out_of_service_date', '').strip() or None,
        )
        flash('Bottle added successfully.', 'success')
    except Exception as e:
        flash(f'Error adding bottle: {e}', 'error')
    return redirect(url_for('scba_bottles'))


@app.route('/scba/edit/<int:bottle_id>', methods=['POST'])
def scba_edit(bottle_id):
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    try:
        db_helpers.update_scba_bottle(
            bottle_id           = bottle_id,
            bottle_type         = request.form.get('bottle_type', '').strip(),
            dot_spec            = request.form.get('dot_spec', '').strip(),
            serial_number       = request.form.get('serial_number', '').strip(),
            manufacturer        = request.form.get('manufacturer', '').strip(),
            mfgr_date           = request.form.get('mfgr_date', '').strip() or None,
            hydro_date          = request.form.get('hydro_date', '').strip() or None,
            location            = request.form.get('location', '').strip(),
            station             = request.form.get('station', 'STN1').strip(),
            status              = request.form.get('status', 'active'),
            notes               = request.form.get('notes', '').strip(),
            out_of_service_date = request.form.get('out_of_service_date', '').strip() or None,
        )
        flash('Bottle updated successfully.', 'success')
    except Exception as e:
        flash(f'Error updating bottle: {e}', 'error')
    return redirect(url_for('scba_bottles'))


@app.route('/scba/delete/<int:bottle_id>', methods=['POST'])
def scba_delete(bottle_id):
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    db_helpers.delete_scba_bottle(bottle_id)
    flash('Bottle removed from inventory.', 'success')
    return redirect(url_for('scba_bottles'))


# ========== FIRE HYDRANT ROUTES ==========

def _float_or_none(value):
    try:
        return float(value) if str(value).strip() != '' else None
    except (TypeError, ValueError):
        return None


def _hydrant_form():
    number = request.form.get('number', '').strip()
    return dict(
        number    = int(number) if number.isdigit() else None,
        name      = request.form.get('name', '').strip(),
        latitude  = _float_or_none(request.form.get('latitude')),
        longitude = _float_or_none(request.form.get('longitude')),
        main_size = request.form.get('main_size', '').strip(),
        outlets   = request.form.get('outlets', '').strip(),
        owner     = request.form.get('owner', '').strip(),
        status    = request.form.get('status', 'active'),
        notes     = request.form.get('notes', '').strip(),
    )


@app.route('/hydrants')
@require_permission('hydrants')
def hydrants():
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    all_hydrants = db_helpers.get_all_hydrants()
    stats = db_helpers.get_hydrant_stats()
    map_points = [
        {'id': h['id'], 'number': h['number'], 'name': h['name'],
         'lat': h['latitude'], 'lng': h['longitude'], 'cls': h['flow_class'],
         'gpm': h['last_flow']['gpm'] if h['last_flow'] else None}
        for h in all_hydrants if h['latitude'] is not None
    ]
    return render_template('hydrants.html', hydrants=all_hydrants, stats=stats,
                           map_points=map_points,
                           today=datetime.now().strftime('%Y-%m-%d'))


@app.route('/hydrants/add', methods=['POST'])
def hydrant_add():
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    try:
        db_helpers.add_hydrant(**_hydrant_form())
        flash('Hydrant added.', 'success')
    except Exception as e:
        flash(f'Error adding hydrant: {e}', 'error')
    return redirect(url_for('hydrants'))


@app.route('/hydrants/edit/<int:hydrant_id>', methods=['POST'])
def hydrant_edit(hydrant_id):
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    try:
        db_helpers.update_hydrant(hydrant_id, **_hydrant_form())
        flash('Hydrant updated.', 'success')
    except Exception as e:
        flash(f'Error updating hydrant: {e}', 'error')
    return redirect(url_for('hydrants'))


@app.route('/hydrants/delete/<int:hydrant_id>', methods=['POST'])
def hydrant_delete(hydrant_id):
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    db_helpers.delete_hydrant(hydrant_id)
    flash('Hydrant deleted.', 'success')
    return redirect(url_for('hydrants'))


@app.route('/hydrants/<int:hydrant_id>/test', methods=['POST'])
def hydrant_test_add(hydrant_id):
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    try:
        db_helpers.add_hydrant_test(
            hydrant_id  = hydrant_id,
            test_date   = request.form.get('test_date', '').strip() or datetime.now().strftime('%Y-%m-%d'),
            gpm         = _float_or_none(request.form.get('gpm')),
            psi         = _float_or_none(request.form.get('psi')),
            nozzle_size = request.form.get('nozzle_size', '').strip(),
            tested_by   = request.form.get('tested_by', '').strip(),
            notes       = request.form.get('notes', '').strip(),
        )
        flash('Test recorded.', 'success')
    except Exception as e:
        flash(f'Error recording test: {e}', 'error')
    return redirect(url_for('hydrants'))


@app.route('/hydrants/test/delete/<int:test_id>', methods=['POST'])
def hydrant_test_delete(test_id):
    if not session.get('logged_in'):
        return redirect(url_for('admin'))
    db_helpers.delete_hydrant_test(test_id)
    flash('Test removed.', 'success')
    return redirect(url_for('hydrants'))


if __name__ == '__main__':
    # Get debug mode from environment variable (defaults to False for production)
    debug_mode = os.getenv('FLASK_DEBUG', 'False').lower() == 'true'
    app.run(debug=debug_mode, host='0.0.0.0', port=5001)
