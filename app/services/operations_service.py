"""CSV import/export, stock counts and batch (lot) tracking."""
import csv
import io
from datetime import date, datetime

from app import db
from app.models.models import (
    Category, InventoryTransaction, Product, ProductBatch, Supplier
)
from app.services import audit_service

MAX_IMPORT_BYTES = 1_000_000
MAX_IMPORT_ROWS = 1000
EXPIRY_WARN_DAYS = 30

PRODUCT_COLUMNS = [
    'name', 'sku', 'unit_price', 'quantity_in_stock',
    'reorder_level', 'reorder_quantity', 'category', 'supplier',
]


# ---------- CSV ----------

def _safe(value):
    """Stop spreadsheet apps treating exported text as a formula."""
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


def _to_csv(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([_safe(v) for v in r])
    return buf.getvalue().encode('utf-8-sig')   # BOM so Excel reads UTF-8


def products_csv():
    rows = [
        (p.name, p.sku or '', p.unit_price, p.quantity_in_stock, p.reorder_level, p.reorder_quantity,
         p.category.name if p.category else '', p.supplier.name if p.supplier else '')
        for p in Product.query.order_by(Product.name).all()
    ]
    return _to_csv(PRODUCT_COLUMNS, rows)


def transactions_csv():
    rows = [
        (t.transaction_date.strftime('%Y-%m-%d %H:%M') if t.transaction_date else '',
         t.product.name if getattr(t, 'product', None) else t.product_id,
         t.transaction_type, t.quantity, t.unit_price, t.total_price, t.notes or '')
        for t in InventoryTransaction.query.order_by(InventoryTransaction.transaction_date.desc()).all()
    ]
    return _to_csv(['date', 'product', 'type', 'quantity', 'unit_price', 'total_price', 'notes'], rows)


def import_products(raw, user_id):
    """Create products from CSV bytes. Returns (created, skipped, errors).

    Rows with problems are reported by line number and skipped; good rows are still saved.
    Existing SKUs are skipped, never overwritten.
    """
    if len(raw) > MAX_IMPORT_BYTES:
        return 0, 0, ['File is larger than 1 MB.']
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return 0, 0, ['File must be UTF-8 encoded CSV.']

    reader = csv.DictReader(io.StringIO(text))
    headers = {(h or '').strip().lower() for h in (reader.fieldnames or [])}
    missing = {'name', 'unit_price'} - headers
    if missing:
        return 0, 0, [f'Missing required column(s): {", ".join(sorted(missing))}.']

    categories = {c.name.lower(): c for c in Category.query.all()}
    suppliers = {s.name.lower(): s for s in Supplier.query.all()}
    skus = {p.sku for p in Product.query.filter(Product.sku.isnot(None)).all()}
    created, skipped, errors = 0, 0, []

    for line, row in enumerate(reader, start=2):
        if line - 1 > MAX_IMPORT_ROWS:
            errors.append(f'Stopped at {MAX_IMPORT_ROWS} rows.')
            break
        row = {(k or '').strip().lower(): (v or '').strip() for k, v in row.items()}
        name = row.get('name', '')
        sku = row.get('sku') or None
        try:
            if not name or len(name) > 100:
                raise ValueError('name is required (max 100 characters)')
            price = float(row.get('unit_price', ''))
            qty = int(row.get('quantity_in_stock') or 0)
            level = int(row.get('reorder_level') or 10)
            reorder_qty = int(row.get('reorder_quantity') or 50)
            if price < 0 or qty < 0 or level < 0 or reorder_qty < 0:
                raise ValueError('numbers cannot be negative')
            if sku and len(sku) > 50:
                raise ValueError('sku is longer than 50 characters')
        except ValueError as e:
            msg = str(e) if str(e).startswith(('name', 'numbers', 'sku')) else 'unit_price and the quantity columns must be numbers'
            errors.append(f'Line {line}: {msg}.')
            continue
        if sku and sku in skus:
            skipped += 1
            continue

        cat = None
        if row.get('category'):
            cat = categories.get(row['category'].lower())
            if not cat:
                cat = Category(name=row['category'][:64])
                db.session.add(cat)
                db.session.flush()
                categories[cat.name.lower()] = cat
        sup = suppliers.get(row.get('supplier', '').lower()) if row.get('supplier') else None
        if row.get('supplier') and not sup:
            errors.append(f'Line {line}: supplier "{row["supplier"]}" does not exist (product imported without one).')

        p = Product(name=name, sku=sku, unit_price=price, quantity_in_stock=qty,
                    reorder_level=level, reorder_quantity=reorder_qty,
                    category_id=cat.id if cat else None, supplier_id=sup.id if sup else None)
        db.session.add(p)
        db.session.flush()
        if qty > 0:
            db.session.add(InventoryTransaction(
                product_id=p.id, transaction_type='purchase', quantity=qty, unit_price=price,
                total_price=price * qty, notes='Initial inventory (CSV import)', created_by=user_id))
        if sku:
            skus.add(sku)
        created += 1

    audit_service.record('product.import', 'product', None, f'{created} created, {skipped} skipped, {len(errors)} problem(s)')
    db.session.commit()
    return created, skipped, errors


# ---------- Stock count ----------

def apply_stock_count(form, user_id):
    """Apply physical counts from fields named counted[<product_id>].

    Blank fields are ignored. Each variance becomes an 'adjustment' transaction.
    Returns (changed, unchanged, errors).
    """
    changed = unchanged = 0
    errors = []
    for key, value in form.items():
        if not (key.startswith('counted[') and key.endswith(']')):
            continue
        value = value.strip()
        if value == '':
            continue
        try:
            pid = int(key[8:-1])
            counted = int(value)
            if counted < 0:
                raise ValueError
        except ValueError:
            errors.append(f'"{value}" is not a valid count.')
            continue
        p = Product.query.get(pid)
        if not p:
            continue
        system = p.quantity_in_stock or 0
        if counted == system:
            unchanged += 1
            continue
        diff = counted - system
        p.quantity_in_stock = counted
        price = p.unit_price or 0
        db.session.add(InventoryTransaction(
            product_id=p.id, transaction_type='adjustment', quantity=abs(diff), unit_price=price,
            total_price=price * abs(diff),
            notes=f'Stock count: system {system}, counted {counted} ({"+" if diff > 0 else ""}{diff})',
            created_by=user_id))
        audit_service.record('stock.count', 'product', p.id, f'{p.name}: {system} -> {counted}')
        changed += 1
    db.session.commit()
    return changed, unchanged, errors


# ---------- Batches ----------

def batch_state(batch, today=None):
    """('expired'|'soon'|'ok'|'none', days_left)"""
    today = today or date.today()
    if not batch.expiry_date:
        return 'none', None
    days = (batch.expiry_date - today).days
    if days < 0:
        return 'expired', days
    return ('soon' if days <= EXPIRY_WARN_DAYS else 'ok'), days


def active_batches():
    """Batches with stock, soonest expiry first (FEFO); no-expiry batches last."""
    rows = ProductBatch.query.filter(ProductBatch.quantity > 0).all()
    rows.sort(key=lambda b: (b.expiry_date is None, b.expiry_date or date.max, b.received_at or datetime.min))
    return rows


def add_batch(product_id, batch_number, quantity, expiry_date, notes, user_id):
    """Record a lot and add its units to stock. Returns {field: message} errors."""
    errors = {}
    product = Product.query.get(product_id) if product_id else None
    if not product:
        errors['product_id'] = 'Choose a product.'
    batch_number = (batch_number or '').strip()
    if not batch_number or len(batch_number) > 50:
        errors['batch_number'] = 'Enter a batch number (max 50 characters).'
    try:
        qty = int(quantity)
        if qty < 1:
            raise ValueError
    except (TypeError, ValueError):
        qty = 0
        errors['quantity'] = 'Quantity must be a whole number of at least 1.'
    expiry = None
    if expiry_date:
        try:
            expiry = datetime.strptime(expiry_date, '%Y-%m-%d').date()
        except ValueError:
            errors['expiry_date'] = 'Enter a valid date.'
    if errors:
        return errors

    db.session.add(ProductBatch(product_id=product.id, batch_number=batch_number, quantity=qty,
                                expiry_date=expiry, notes=(notes or '').strip()[:200] or None,
                                created_by=user_id))
    product.quantity_in_stock = (product.quantity_in_stock or 0) + qty
    price = product.unit_price or 0
    db.session.add(InventoryTransaction(
        product_id=product.id, transaction_type='purchase', quantity=qty, unit_price=price,
        total_price=price * qty, notes=f'Batch {batch_number} received', created_by=user_id))
    audit_service.record('batch.add', 'product', product.id, f'{product.name}: batch {batch_number}, {qty} units')
    db.session.commit()
    return {}


def write_off_batch(batch, user_id):
    """Remove a batch's remaining units from stock (e.g. expired). Returns units removed."""
    product = batch.product
    units = min(batch.quantity, product.quantity_in_stock or 0)
    price = product.unit_price or 0
    if units > 0:
        product.quantity_in_stock -= units
        db.session.add(InventoryTransaction(
            product_id=product.id, transaction_type='adjustment', quantity=units, unit_price=price,
            total_price=price * units, notes=f'Write-off: batch {batch.batch_number}', created_by=user_id))
    audit_service.record('batch.write_off', 'product', product.id,
                         f'{product.name}: batch {batch.batch_number}, {batch.quantity} units')
    batch.quantity = 0
    db.session.commit()
    return units
