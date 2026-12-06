import logging
from concurrent.futures import ThreadPoolExecutor
import os
import uuid
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import google.generativeai as genai
from sqlalchemy import text, func
from sklearn.cluster import KMeans
from dotenv import load_dotenv

from app import db
from app.models.models import MLResult

# Load your Gemini key once
load_dotenv()
_api_key = os.getenv("GEMINI_API_KEY")
if _api_key:
    genai.configure(api_key=_api_key)
    _model = genai.GenerativeModel(os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest"))
else:
    # No key configured: analytics still works, using rule-based summaries.
    _model = None


class AnalysisService:
    @staticmethod
    def run_ml_analysis(days: int = 90):
        """
        1) Pull last `days` of transactions & product info
        2) Compute popularity_index & predicted_days_until_reorder
        3) Generate LLM summary per product
        4) Bulk-insert into ml_results table
        """
        run_id   = str(uuid.uuid4())
        run_date = datetime.utcnow()
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        engine   = db.engine

        # 1) Load transactions in window
        txns = pd.read_sql(
            text("""
                SELECT product_id, transaction_type, quantity, unit_price, transaction_date
                FROM inventory_transaction
                WHERE transaction_date BETWEEN :start_date AND :end_date
            """),
            engine,
            params={"start_date": start_date, "end_date": end_date}
        )

        # 2) Load product + category + supplier
        products = pd.read_sql(
            text("""
                SELECT p.id              AS product_id,
                       p.name            AS product_name,
                       c.name            AS category_name,
                       s.name            AS supplier_name,
                       p.quantity_in_stock,
                       p.reorder_level,
                       p.reorder_quantity
                FROM product p
                LEFT JOIN category c ON p.category_id = c.id
                LEFT JOIN supplier s ON p.supplier_id = s.id
            """),
            engine
        )

        # 3) Feature engineering
        if products.empty:
            return []

        # Stock movements are recorded as 'purchase'/'sale' (forms) and 'IN'/'OUT' (quick stock updates)
        txns["transaction_type"] = txns["transaction_type"].str.lower()
        in_types  = {"purchase", "in"}
        out_types = {"sale", "out"}
        stock_in  = txns[txns.transaction_type.isin(in_types)].groupby("product_id")["quantity"].sum().abs()
        stock_out = txns[txns.transaction_type.isin(out_types)].groupby("product_id")["quantity"].sum().abs()
        avg_price = txns[txns.transaction_type.isin(out_types)].groupby("product_id")["unit_price"].mean()

        feat = products.copy()
        feat["category_name"] = feat["category_name"].fillna("Uncategorized")
        feat["supplier_name"] = feat["supplier_name"].fillna("No supplier")
        feat["stock_in"]       = feat["product_id"].map(stock_in).fillna(0)
        feat["stock_out"]      = feat["product_id"].map(stock_out).fillna(0)
        feat["avg_unit_price"] = feat["product_id"].map(avg_price).fillna(0)
        feat["reorder_level"]    = feat["reorder_level"].fillna(0)
        feat["reorder_quantity"] = feat["reorder_quantity"].fillna(0)
        feat["total_moved"]    = feat["stock_in"] + feat["stock_out"]
        feat["current_stock"]  = feat["quantity_in_stock"].fillna(0)

        # Days of stock left above the reorder level at the recent sales rate.
        # No sales in the window -> no demand signal, so cap at a year.
        daily_sale = feat["stock_out"] / days
        headroom   = (feat["current_stock"] - feat["reorder_level"]).clip(lower=0)
        feat["predicted_days_until_reorder"] = (
            (headroom / daily_sale.where(daily_sale > 0)).fillna(365).clip(upper=365).round(1)
        )
        # at or below the reorder level means "restock now"
        feat.loc[feat["current_stock"] <= feat["reorder_level"], "predicted_days_until_reorder"] = 0.0

        # 4) Popularity index (1 = slow, 3 = fast) via K-Means on scaled sales activity.
        # Cluster ids are arbitrary, so rank clusters by mean units sold.
        n_clusters = min(3, len(feat))
        if n_clusters >= 2 and feat["stock_out"].nunique() > 1:
            from sklearn.preprocessing import StandardScaler
            X = StandardScaler().fit_transform(
                feat[["stock_out", "total_moved", "avg_unit_price"]]
            )
            n_clusters = min(n_clusters, len(np.unique(X, axis=0)))
            labels = KMeans(n_clusters=n_clusters, random_state=42, n_init=10).fit_predict(X)
            feat["_cluster"] = labels
            order = feat.groupby("_cluster")["stock_out"].mean().sort_values().index.tolist()
            rank = {c: i + 1 for i, c in enumerate(order)}
            feat["popularity_index"] = feat["_cluster"].map(rank)
            # spread ranks onto 1..3 when fewer clusters were found
            if n_clusters == 2:
                feat["popularity_index"] = feat["popularity_index"].map({1: 1, 2: 3})
        else:
            feat["popularity_index"] = 1

        # 6) Generate AI summaries
        def _make_summary(r):
            prompt = (
                f"You are an inventory analytics assistant. Use ONLY these facts:\n"
                f"• Product: {r.product_name} (ID {r.product_id})\n"
                f"• Category: {r.category_name}\n"
                f"• Supplier: {r.supplier_name}\n"
                f"• Popularity Index (1→3): {r.popularity_index}\n"
                f"• Current Stock: {r.current_stock}\n"
                f"• Reorder Level: {r.reorder_level}\n"
                f"• Stock In (last {days}d): {r.stock_in}\n"
                f"• Stock Out (last {days}d): {r.stock_out}\n"
                f"• Predicted Days Until Reorder: {r.predicted_days_until_reorder:.1f}\n\n"
                "Write a 2–3 sentence summary. "
                "If Predicted Days Until Reorder is 0, say “This product needs restocking immediately.”"
            )
            if _model is not None:
                try:
                    return _model.generate_content(prompt, request_options={"timeout": 30}).text.strip()
                except Exception as e:
                    logging.getLogger(__name__).warning("Gemini summary failed (%s); using fallback", type(e).__name__)
            if r.predicted_days_until_reorder <= 0:
                return "This product needs restocking immediately."
            return (
                f"{r.product_name} has {int(r.current_stock)} in stock "
                f"(reorder level {int(r.reorder_level)}). Over the last {days} days "
                f"{int(r.stock_in)} units came in and {int(r.stock_out)} went out. "
                f"Predicted days until reorder: {r.predicted_days_until_reorder:.1f}."
            )

        # Summaries are independent network calls, so run them in parallel
        rows = [r for _, r in feat.iterrows()]
        with ThreadPoolExecutor(max_workers=5) as pool:
            feat["ai_summary"] = list(pool.map(_make_summary, rows))

        # 7) Prepare ORM objects & bulk-save
        results = []
        for row in feat.itertuples(index=False):
            results.append(MLResult(
                run_id                      = run_id,
                run_date                    = run_date,
                product_id                  = int(row.product_id),
                product_name                = row.product_name,
                category_name               = row.category_name,
                supplier_name               = row.supplier_name,
                popularity_index            = int(row.popularity_index),
                predicted_days_until_reorder= float(row.predicted_days_until_reorder),
                ai_summary                  = row.ai_summary,
            ))

        db.session.bulk_save_objects(results)
        db.session.commit()

        return results

    @staticmethod
    def get_latest_results():
        """
        Fetch all MLResult rows from the most recent run_date.
        """
        latest_date = db.session.query(func.max(MLResult.run_date)).scalar()
        if not latest_date:
            return []
        return (
            MLResult.query
                    .filter(MLResult.run_date == latest_date)
                    .order_by(MLResult.product_name)
                    .all()
        )
