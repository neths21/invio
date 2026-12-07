"""Login/registration throttling and redirect safety."""
import os
from datetime import datetime, timedelta
from urllib.parse import urlparse

from flask import request

from app import db
from app.models.models import LoginAttempt

WINDOW = timedelta(minutes=15)
LIMITS = {'login_user': 5, 'login_ip': 20, 'register_ip': 10}


def client_ip():
    # Behind Vercel's proxy the real client address is in this header; elsewhere use the socket.
    if os.getenv('VERCEL'):
        fwd = request.headers.get('x-vercel-forwarded-for') or request.headers.get('x-forwarded-for', '')
        if fwd:
            return fwd.split(',')[0].strip()[:120]
    return (request.remote_addr or 'unknown')[:120]


def _count(kind, key):
    since = datetime.utcnow() - WINDOW
    return LoginAttempt.query.filter(
        LoginAttempt.kind == kind, LoginAttempt.key == key, LoginAttempt.created_at >= since
    ).count()


def is_blocked(kind, key):
    return _count(kind, key) >= LIMITS[kind]


def record_failure(kind, key):
    db.session.add(LoginAttempt(kind=kind, key=key[:120]))
    db.session.commit()


def clear(kind, key):
    LoginAttempt.query.filter_by(kind=kind, key=key[:120]).delete()
    # opportunistic cleanup of old rows
    LoginAttempt.query.filter(LoginAttempt.created_at < datetime.utcnow() - timedelta(days=1)).delete()
    db.session.commit()


def safe_next(target):
    """Only allow same-site relative redirects (blocks //evil.com, https://evil.com, \\evil)."""
    if not target or not target.startswith('/') or target.startswith('//') or '\\' in target:
        return None
    parts = urlparse(target)
    return target if not parts.scheme and not parts.netloc else None
