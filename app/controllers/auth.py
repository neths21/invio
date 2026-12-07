from flask import current_app, Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import check_password_hash, generate_password_hash
from app import db, login_manager
from app.models.models import User
from app.controllers.forms import LoginForm, RegisterForm
from app.services import security_service as sec

auth_bp = Blueprint('auth', __name__)

# Configure Werkzeug to use a simpler hashing method that produces shorter hashes
# Method 'pbkdf2:sha256:150000' produces shorter hashes than the default scrypt
HASH_METHOD = 'pbkdf2:sha256:600000'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    # If user is already logged in, redirect to dashboard
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
        
    form = LoginForm()
    
    if form.validate_on_submit():
        username = form.username.data.strip().lower()
        ip = sec.client_ip()
        if sec.is_blocked('login_user', username) or sec.is_blocked('login_ip', ip):
            flash('Too many failed attempts. Please wait 15 minutes and try again.', 'danger')
            return render_template('auth/login.html', form=form), 429

        user = User.query.filter(db.func.lower(User.username) == username).first()

        # Check if user exists and password is correct
        if user and check_password_hash(user.password_hash, form.password.data):
            sec.clear('login_user', username)
            login_user(user, remember=form.remember.data)

            # Only follow same-site relative redirects
            return redirect(sec.safe_next(request.args.get('next')) or url_for('main.index'))

        sec.record_failure('login_user', username)
        sec.record_failure('login_ip', ip)
        flash('Invalid username or password', 'danger')

    return render_template('auth/login.html', form=form)

@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out', 'info')
    return redirect(url_for('auth.login'))

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    # If user is already logged in, redirect to dashboard
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
        
    form = RegisterForm()
    
    if form.validate_on_submit():
        ip = sec.client_ip()
        if sec.is_blocked('register_ip', ip):
            flash('Too many sign-ups from this address. Please try again later.', 'danger')
            return render_template('auth/register.html', form=form), 429
        sec.record_failure('register_ip', ip)
        # Check if username or email already exists
        if User.query.filter(db.func.lower(User.username) == form.username.data.lower()).first():
            flash('Username already exists', 'danger')
            return render_template('auth/register.html', form=form)
            
        if User.query.filter_by(email=form.email.data).first():
            flash('Email already registered', 'danger')
            return render_template('auth/register.html', form=form)        # Create new user
        user = User(
            username=form.username.data,
            email=form.email.data,
            password_hash=generate_password_hash(form.password.data, method=HASH_METHOD)
        )
        
        try:
            db.session.add(user)
            db.session.commit()
            flash('Registration successful! You can now log in.', 'success')
            return redirect(url_for('auth.login'))
        except Exception as e:
            db.session.rollback()
            flash('An error occurred during registration. Please try again.', 'danger')
            current_app.logger.exception('Registration failed')
            return render_template('auth/register.html', form=form)
    
    return render_template('auth/register.html', form=form)
