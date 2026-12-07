import os
import sys
from flask import Flask, flash, jsonify, redirect, request, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_mail import Mail
from flask_wtf.csrf import CSRFError, CSRFProtect
from dotenv import load_dotenv

# ─── 1) Load environment variables ─────────────────────────────────────────────
print("Loading environment variables...")
load_dotenv()

required_vars = ['DATABASE_URL', 'SECRET_KEY', 'MAIL_SERVER', 'MAIL_USERNAME', 'MAIL_PASSWORD']
missing = [v for v in required_vars if not os.getenv(v)]
if missing:
    print(f"ERROR: Missing required env vars: {missing}")
    sys.exit(1)

# ─── 2) Initialize extensions ─────────────────────────────────────────────────
db            = SQLAlchemy()
migrate       = Migrate()
login_manager = LoginManager()
mail          = Mail()
csrf          = CSRFProtect()

login_manager.login_view = 'auth.login'


def create_app():
    print("Creating Flask application...")
    app = Flask(__name__)

    # ─── 3) Core config from .env ───────────────────────────────────────────────
    app.config['SECRET_KEY']            = os.getenv('SECRET_KEY')
    if not app.config['SECRET_KEY']:
        raise RuntimeError('SECRET_KEY is not set. Add it to your environment (see README).')
    app.config['MAX_CONTENT_LENGTH']    = 8 * 1024 * 1024   # reject oversized uploads/requests
    database_url                        = os.getenv('DATABASE_URL')
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)
        print("Converted postgres:// → postgresql:// in DATABASE_URL")
    app.config['SQLALCHEMY_DATABASE_URI']       = database_url
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_ECHO']               = False  # set True for debug
    app.config['SQLALCHEMY_ENGINE_OPTIONS']     = {
        'pool_pre_ping': True,
        'pool_recycle': 3600,
        'connect_args': { 'connect_timeout': 10 }
    }

    # ─── 4) Mail config from .env ───────────────────────────────────────────────
    app.config['MAIL_SERVER']         = os.getenv('MAIL_SERVER')
    app.config['MAIL_PORT']           = int(os.getenv('MAIL_PORT', 587))
    app.config['MAIL_USE_TLS']        = os.getenv('MAIL_USE_TLS', 'True').lower() in ('true', '1', 'yes')
    app.config['MAIL_USE_SSL']        = os.getenv('MAIL_USE_SSL', 'False').lower() in ('true', '1', 'yes')
    app.config['MAIL_USERNAME']       = os.getenv('MAIL_USERNAME')
    app.config['MAIL_PASSWORD']       = os.getenv('MAIL_PASSWORD')
    app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER')

    # ─── 5) Initialize extensions ────────────────────────────────────────────────
    print("Initializing Flask extensions...")
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    mail.init_app(app)
    csrf.init_app(app)

    # Session cookie hardening (Secure is only forced outside local development)
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_SECURE'] = bool(os.getenv('VERCEL') or os.getenv('SESSION_COOKIE_SECURE'))
    app.config['REMEMBER_COOKIE_HTTPONLY'] = True
    app.config['REMEMBER_COOKIE_SAMESITE'] = 'Lax'
    app.config['REMEMBER_COOKIE_SECURE'] = app.config['SESSION_COOKIE_SECURE']

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        if request.endpoint and request.endpoint != 'static':
            resp.headers.setdefault('Cache-Control', 'no-store')   # keep inventory data out of shared caches
        return resp

    @app.errorhandler(413)
    def too_large(err):
        flash('That upload is too large.', 'danger')
        return redirect(request.referrer or url_for('main.index'))

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        # Expired/missing token: ask the user to retry instead of showing a bare 400
        if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest' \
                or request.path.endswith('/api'):
            return jsonify(success=False, error='Your session expired. Reload the page and try again.'), 400
        flash('Your session expired or the form was invalid. Please try again.', 'warning')
        return redirect(request.referrer or url_for('main.index'))

    # ─── 6) Register blueprints ──────────────────────────────────────────────────
    print("Registering blueprints...")
    from app.controllers.main      import main_bp
    from app.controllers.auth      import auth_bp
    from app.controllers.inventory import inventory_bp
    from app.controllers.operations import ops_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp,      url_prefix='/auth')
    app.register_blueprint(inventory_bp, url_prefix='/inventory')
    app.register_blueprint(ops_bp,       url_prefix='/inventory')

    # ─── 6a) Currency filters (Indian Rupees, lakh/crore grouping) ──────────────
    def _inr(value, decimals=2):
        try:
            v = float(value or 0)
        except (TypeError, ValueError):
            return "₹0.00"
        sign = "-" if v < 0 else ""
        whole, _, frac = f"{abs(v):.{decimals}f}".partition(".")
        if len(whole) > 3:
            head, tail = whole[:-3], whole[-3:]
            groups = []
            while len(head) > 2:
                groups.insert(0, head[-2:]); head = head[:-2]
            if head:
                groups.insert(0, head)
            whole = ",".join(groups + [tail])
        return f"{sign}₹{whole}" + (f".{frac}" if decimals else "")

    def _inr_short(value):
        v = float(value or 0)
        for limit, suffix in ((1e7, " Cr"), (1e5, " L"), (1e3, " K")):
            if abs(v) >= limit:
                return f"₹{v / limit:,.2f}{suffix}"
        return f"₹{v:,.2f}"

    app.jinja_env.filters["inr"] = _inr
    app.jinja_env.filters["inr_short"] = _inr_short

    # ─── 6b) Make notifications available to every page (topbar bell) ─────────
    @app.context_processor
    def inject_notifications():
        from flask_login import current_user
        if not getattr(current_user, 'is_authenticated', False):
            return {}
        try:
            from app.models.models import Notification
            return {
                'notification_count': Notification.query.filter_by(is_read=False).count(),
                'notifications': Notification.query.order_by(Notification.created_at.desc()).limit(5).all(),
            }
        except Exception:
            return {}

    # ─── 7) Create DB tables & test connection ──────────────────────────────────
    with app.app_context():
        try:
            from sqlalchemy import text
            # quick test
            db.session.execute(text("SELECT 1"))
            print("Database connection OK, creating tables if needed...")
            # Import your models so SQLAlchemy knows about them
            from app.models.models import (
                User, Supplier, Category, Product,
                InventoryTransaction, Notification,
                PurchaseOrder, PurchaseOrderItem, MLResult
            )
            db.create_all()
            print("All tables ensured.")
        except Exception as e:
            print("❌ Database setup error:", e)
            sys.exit(1)

    return app
