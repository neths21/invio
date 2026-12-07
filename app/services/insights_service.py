"""Inventory insights: ABC analysis, stock valuation, dead stock, demand-trend
forecasting (linear regression) and auto-drafted purchase orders.

All numbers come from existing products / transactions / purchase orders.
"""
from collections import defaultdict
from datetime import datetime, timedelta

import numpy as np
from sklearn.linear_model import LinearRegression

from app import db
from app.models.models import (
    InventoryTransaction, Product, PurchaseOrder, PurchaseOrderItem, Supplier
)

OUT_TYPES = {'sale', 'out'}
OPEN_PO_STATUSES = ('pending', 'approved')
A_CUTOFF, B_CUTOFF = 0.80, 0.95   # cumulative revenue share for classes A and B
MIN_WEEKS_FOR_TREND = 3


def _sales_by_product(since):
    """{product_id: [(date, qty, revenue), ...]} for outgoing movements since `since`."""
    sales = defaultdict(list)
    rows = InventoryTransaction.query.filter(InventoryTransaction.transaction_date >= since).all()
    for t in rows:
        if (t.transaction_type or '').lower() in OUT_TYPES:
            qty = abs(t.quantity or 0)
            price = t.unit_price if t.unit_price is not None else 0
            sales[t.product_id].append((t.transaction_date, qty, qty * price))
    return sales


def _last_sale_dates():
    """{product_id: datetime of latest outgoing movement}, over all history."""
    last = {}
    for pid, ttype, when in db.session.query(
        InventoryTransaction.product_id,
        InventoryTransaction.transaction_type,
        InventoryTransaction.transaction_date,
    ):
        if (ttype or '').lower() in OUT_TYPES and when and (pid not in last or when > last[pid]):
            last[pid] = when
    return last


def _trend(entries, days, now):
    """Fit a line to weekly units sold; return (daily_rate_next_4_weeks, label)."""
    weeks = max(days // 7, 1)
    start = now - timedelta(days=weeks * 7)
    weekly = np.zeros(weeks)
    for when, qty, _ in entries:
        idx = min(int((when - start).days // 7), weeks - 1)
        if idx >= 0:
            weekly[idx] += qty
    avg_daily = weekly.sum() / (weeks * 7)
    if weeks < MIN_WEEKS_FOR_TREND or weekly.sum() == 0:
        return avg_daily, 'steady'

    x = np.arange(weeks).reshape(-1, 1)
    model = LinearRegression().fit(x, weekly)
    future = model.predict(np.arange(weeks, weeks + 4).reshape(-1, 1)).clip(min=0)
    rate = float(future.mean()) / 7
    mean_week = weekly.mean()
    change = model.coef_[0] * weeks / mean_week if mean_week else 0   # drift over the window
    label = 'rising' if change > 0.15 else 'falling' if change < -0.15 else 'steady'
    return rate, label


def build_insights(days=90, dead_days=60):
    now = datetime.utcnow()
    since = now - timedelta(days=days)
    products = Product.query.order_by(Product.name).all()
    sales = _sales_by_product(since)
    last_sale = _last_sale_dates()

    items = []
    for p in products:
        entries = sales.get(p.id, [])
        stock = p.quantity_in_stock or 0
        price = p.unit_price or 0
        rate, trend = _trend(entries, days, now)
        items.append({
            'product': p,
            'stock': stock,
            'stock_value': stock * price,
            'units_sold': sum(q for _, q, _ in entries),
            'revenue': sum(r for _, _, r in entries),
            'daily_rate': rate,
            'trend': trend,
            'cover_days': (stock / rate) if rate > 0 else None,
            'last_sale': last_sale.get(p.id),
        })

    # ABC: rank by revenue, class by cumulative share
    total_rev = sum(i['revenue'] for i in items)
    cumulative = 0.0
    for i in sorted(items, key=lambda i: i['revenue'], reverse=True):
        if total_rev <= 0 or i['revenue'] <= 0:
            i['abc'] = 'C'
            i['share'] = 0.0
            continue
        share_before = cumulative / total_rev
        cumulative += i['revenue']
        i['share'] = i['revenue'] / total_rev
        i['abc'] = 'A' if share_before < A_CUTOFF else 'B' if share_before < B_CUTOFF else 'C'

    total_value = sum(i['stock_value'] for i in items)
    classes = {}
    for c in 'ABC':
        members = [i for i in items if i['abc'] == c]
        classes[c] = {
            'count': len(members),
            'revenue': sum(i['revenue'] for i in members),
            'revenue_pct': (sum(i['revenue'] for i in members) / total_rev * 100) if total_rev else 0,
            'stock_value': sum(i['stock_value'] for i in members),
        }

    cutoff = now - timedelta(days=dead_days)
    dead = [
        i for i in items
        if i['stock'] > 0 and (i['last_sale'] is None or i['last_sale'] < cutoff)
    ]
    dead.sort(key=lambda i: i['stock_value'], reverse=True)

    return {
        'days': days,
        'dead_days': dead_days,
        'items': sorted(items, key=lambda i: i['revenue'], reverse=True),
        'classes': classes,
        'total_value': total_value,
        'total_revenue': total_rev,
        'dead': dead,
        'dead_value': sum(i['stock_value'] for i in dead),
        'at_risk': sorted(
            [i for i in items if i['cover_days'] is not None and i['cover_days'] <= 14],
            key=lambda i: i['cover_days'],
        ),
        'suggestions': suggest_orders(),
        'scorecards': supplier_scorecards(),
    }


def suggest_orders():
    """Group products at/below reorder level by supplier, skipping any already on an open PO.

    Returns a list of {'supplier': Supplier, 'lines': [{'product', 'quantity', 'unit_price'}], 'total'}.
    Products without a supplier can't be ordered automatically and are skipped.
    """
    on_order = {
        pid for (pid,) in db.session.query(PurchaseOrderItem.product_id)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.purchase_order_id)
        .filter(PurchaseOrder.status.in_(OPEN_PO_STATUSES))
    }
    grouped = defaultdict(list)
    low = Product.query.filter(
        Product.quantity_in_stock <= Product.reorder_level,
        Product.supplier_id.isnot(None),
    ).order_by(Product.name).all()
    for p in low:
        if p.id in on_order:
            continue
        # order enough to clear the reorder level, never less than the usual reorder quantity
        shortfall = (p.reorder_level or 0) - (p.quantity_in_stock or 0) + 1
        qty = max(p.reorder_quantity or 0, shortfall, 1)
        grouped[p.supplier_id].append({'product': p, 'quantity': qty, 'unit_price': p.unit_price or 0})

    suppliers = {s.id: s for s in Supplier.query.filter(Supplier.id.in_(list(grouped))).all()} if grouped else {}
    out = []
    for sid, lines in grouped.items():
        out.append({
            'supplier': suppliers[sid],
            'lines': lines,
            'total': sum(l['quantity'] * l['unit_price'] for l in lines),
        })
    return sorted(out, key=lambda s: s['supplier'].name.lower())


def create_draft_orders(user_id):
    """Create one pending PO per supplier from the current suggestions. Returns the new orders."""
    orders = []
    for s in suggest_orders():
        po = PurchaseOrder(
            supplier_id=s['supplier'].id,
            status='pending',
            notes='Auto-drafted from low-stock suggestions.',
            created_by=user_id,
            total_amount=s['total'],
        )
        db.session.add(po)
        db.session.flush()
        for l in s['lines']:
            db.session.add(PurchaseOrderItem(
                purchase_order_id=po.id,
                product_id=l['product'].id,
                quantity=l['quantity'],
                unit_price=l['unit_price'],
                total_price=l['quantity'] * l['unit_price'],
            ))
        orders.append(po)
    db.session.commit()
    return orders


def supplier_scorecards():
    """Per-supplier delivery performance from purchase orders.

    A received order counts as on time when it was marked received no later than its
    expected delivery date (orders with no expected date are left out of the on-time rate).
    """
    cards = []
    for sup in Supplier.query.order_by(Supplier.name).all():
        orders = PurchaseOrder.query.filter_by(supplier_id=sup.id).all()
        if not orders:
            continue
        received = [o for o in orders if o.status == 'received']
        timed = [o for o in received if o.expected_delivery_date and o.updated_at]
        on_time = [o for o in timed if o.updated_at.date() <= o.expected_delivery_date.date()]
        leads = [(o.updated_at - o.order_date).days for o in received if o.updated_at and o.order_date]
        cards.append({
            'supplier': sup,
            'orders': len(orders),
            'received': len(received),
            'canceled': sum(1 for o in orders if o.status == 'canceled'),
            'on_time_pct': (len(on_time) / len(timed) * 100) if timed else None,
            'avg_lead_days': (sum(leads) / len(leads)) if leads else None,
            'spend': sum(o.total_amount or 0 for o in received),
        })
    return sorted(cards, key=lambda c: (c['on_time_pct'] is None, -(c['on_time_pct'] or 0)))
