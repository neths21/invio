"""Business rules for purchase orders and stock changes.

Kept out of the route handlers so the rules live in one place:
  * purchase orders move pending -> approved -> received (or canceled);
    received/canceled are final;
  * receiving an order adds its quantities to stock exactly once;
  * stock changes refresh the low-stock notifications.
"""
from flask import current_app

from app import db
from app.models.models import (
    InventoryTransaction, Product, PurchaseOrderItem
)
from app.services.notification_service import NotificationService

# status -> statuses it may move to
TRANSITIONS = {
    'pending': {'approved', 'received', 'canceled'},
    'approved': {'received', 'canceled'},
    'received': set(),
    'canceled': set(),
}


def is_final(status):
    """Final orders can't be edited, re-statused or (if received) deleted."""
    return not TRANSITIONS.get(status, set())


def refresh_low_stock():
    """Create/clear low-stock notifications after stock changes. Never breaks the caller."""
    try:
        NotificationService().check_low_stock()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Low-stock notification refresh failed")


def parse_items(form_data):
    """Read items[i][product_id|quantity|unit_price] rows. Returns (items, error_message)."""
    items = []
    i = 0
    while f'items[{i}][product_id]' in form_data:
        n = i + 1
        try:
            product_id = int(form_data[f'items[{i}][product_id]'])
            quantity = int(form_data[f'items[{i}][quantity]'])
            unit_price = float(form_data[f'items[{i}][unit_price]'])
        except (KeyError, ValueError):
            return [], f'Item {n} has an invalid product, quantity or price.'
        if not 1 <= quantity <= 1_000_000:
            return [], f'Item {n}: quantity must be between 1 and 1,000,000.'
        if not 0 <= unit_price <= 100_000_000 or unit_price != unit_price:
            return [], f'Item {n}: unit price must be between 0 and 100,000,000.'
        if not Product.query.get(product_id):
            return [], f'Item {n}: that product no longer exists.'
        items.append({
            'product_id': product_id,
            'quantity': quantity,
            'unit_price': unit_price,
            'total_price': quantity * unit_price,
        })
        i += 1
    if not items:
        return [], 'Add at least one product to the purchase order.'
    return items, None


def save_items(order, items):
    """Replace the order's items and recompute its total."""
    PurchaseOrderItem.query.filter_by(purchase_order_id=order.id).delete()
    for it in items:
        db.session.add(PurchaseOrderItem(purchase_order_id=order.id, **it))
    order.total_amount = sum(it['total_price'] for it in items)
    db.session.flush()


def receive(order, user_id):
    """Add the order's quantities to stock and log one purchase transaction per line."""
    for item in PurchaseOrderItem.query.filter_by(purchase_order_id=order.id).all():
        product = Product.query.get(item.product_id)
        db.session.add(InventoryTransaction(
            product_id=item.product_id,
            transaction_type='purchase',
            quantity=item.quantity,
            unit_price=item.unit_price,
            total_price=item.total_price,
            notes=f"Received from PO #{order.id}",
            created_by=user_id,
        ))
        product.quantity_in_stock += item.quantity
