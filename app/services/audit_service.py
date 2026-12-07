"""Audit trail. `record()` only adds to the session: the caller's commit saves it,
so an action and its audit row succeed or fail together."""
from flask_login import current_user

from app import db
from app.models.models import AuditLog


def record(action, entity=None, entity_id=None, detail=None):
    user = current_user if getattr(current_user, 'is_authenticated', False) else None
    db.session.add(AuditLog(
        user_id=user.id if user else None,
        username=user.username if user else None,
        action=action,
        entity=entity,
        entity_id=entity_id,
        detail=(detail or '')[:300] or None,
    ))
