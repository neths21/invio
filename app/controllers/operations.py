from datetime import datetime
from functools import wraps

from flask import (
    Blueprint, Response, abort, flash, redirect, render_template, request, url_for
)
from flask_login import current_user, login_required

from app import db
from app.models.models import AuditLog, Product, ProductBatch
from app.services import operations_service as ops_service
from app.services import purchasing_service as po_service

ops_bp = Blueprint('ops', __name__)


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _csv_response(data, name):
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return Response(data, mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename={name}_{stamp}.csv'})


# ---- CSV ----

@ops_bp.route('/products/export/csv')
@login_required
def export_products_csv():
    return _csv_response(ops_service.products_csv(), 'products')


@ops_bp.route('/transactions/export/csv')
@login_required
def export_transactions_csv():
    return _csv_response(ops_service.transactions_csv(), 'transactions')


@ops_bp.route('/products/import', methods=['GET', 'POST'])
@login_required
def import_products():
    result = None
    if request.method == 'POST':
        f = request.files.get('file')
        if not f or not f.filename:
            flash('Choose a CSV file to import.', 'danger')
        elif not f.filename.lower().endswith('.csv'):
            flash('Only .csv files can be imported.', 'danger')
        else:
            created, skipped, errors = ops_service.import_products(f.read(ops_service.MAX_IMPORT_BYTES + 1), current_user.id)
            result = {'created': created, 'skipped': skipped, 'errors': errors}
            if created:
                po_service.refresh_low_stock()
                flash(f'Imported {created} product(s).', 'success')
    return render_template('inventory/import_products.html', result=result, columns=ops_service.PRODUCT_COLUMNS)


# ---- Stock count ----

@ops_bp.route('/stock-count', methods=['GET', 'POST'])
@login_required
def stock_count():
    if request.method == 'POST':
        changed, unchanged, errors = ops_service.apply_stock_count(request.form, current_user.id)
        for e in errors:
            flash(e, 'danger')
        if changed or unchanged:
            flash(f'Stock count saved: {changed} adjusted, {unchanged} already matched.', 'success')
            if changed:
                po_service.refresh_low_stock()
        elif not errors:
            flash('Enter at least one counted quantity.', 'info')
        return redirect(url_for('ops.stock_count'))
    products = Product.query.order_by(Product.name).all()
    return render_template('inventory/stock_count.html', products=products)


# ---- Batches ----

@ops_bp.route('/batches', methods=['GET', 'POST'])
@login_required
def batches():
    errors, values = {}, {}
    if request.method == 'POST':
        values = request.form
        try:
            pid = int(request.form.get('product_id', ''))
        except ValueError:
            pid = None
        errors = ops_service.add_batch(
            pid, request.form.get('batch_number'), request.form.get('quantity'),
            request.form.get('expiry_date'), request.form.get('notes'), current_user.id)
        if not errors:
            po_service.refresh_low_stock()
            flash('Batch recorded and stock updated.', 'success')
            return redirect(url_for('ops.batches'))
    rows = [(b, *ops_service.batch_state(b)) for b in ops_service.active_batches()]
    first_for = {}
    for b, state, _ in rows:
        if state != 'expired':
            first_for.setdefault(b.product_id, b.id)   # FEFO: earliest non-expired batch per product
    counts = {k: sum(1 for _, s, _ in rows if s == k) for k in ('expired', 'soon')}
    return render_template(
        'inventory/batches.html', rows=rows, first_for=first_for, counts=counts,
        products=Product.query.order_by(Product.name).all(), errors=errors, values=values,
        warn_days=ops_service.EXPIRY_WARN_DAYS)


@ops_bp.route('/batches/<int:batch_id>/write-off', methods=['POST'])
@login_required
def write_off_batch(batch_id):
    batch = ProductBatch.query.get_or_404(batch_id)
    units = ops_service.write_off_batch(batch, current_user.id)
    po_service.refresh_low_stock()
    flash(f'Wrote off batch {batch.batch_number}: {units} unit(s) removed from stock.', 'success')
    return redirect(url_for('ops.batches'))


# ---- Audit log ----

@ops_bp.route('/audit-log')
@admin_required
def audit_log():
    page = request.args.get('page', 1, type=int)
    pagination = AuditLog.query.order_by(AuditLog.created_at.desc()).paginate(page=page, per_page=50, error_out=False)
    return render_template('inventory/audit_log.html', pagination=pagination)
