"""Synthetic commerce ETL, SQLite warehouse, RFM segmentation, and monthly cohort analytics.

Zero external runtime dependencies (Python stdlib only). Generates a reproducible
dataset + JSON summary + static interactive HTML/SVG dashboard deployable on Vercel.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import random
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
PUBLIC_DIR = ROOT / "public"


def generate_synthetic_orders(csv_path: Path, n_customers: int = 180, n_orders: int = 900, seed: int = 42) -> None:
    rng = random.Random(seed)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    categories = [
        ("Electronics", 1200, 8500),
        ("Home", 350, 2900),
        ("Books", 190, 950),
        ("Apparel", 450, 2600),
        ("Fitness", 600, 4200),
    ]
    regions = ["South", "West", "North", "East"]
    start_date = dt.date(2026, 1, 1)

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["order_id", "customer_id", "order_date", "category", "region", "quantity", "unit_price", "revenue"])
        for i in range(1, n_orders + 1):
            cid = f"CUST-{rng.randint(1, n_customers):04d}"
            # Mild seasonal skew toward later months
            day_offset = int(rng.triangular(0, 330, 240))
            odate = start_date + dt.timedelta(days=day_offset)
            cat, lo, hi = rng.choice(categories)
            region = rng.choice(regions)
            qty = rng.randint(1, 3)
            unit_price = round(rng.uniform(lo, hi), 2)
            rev = round(qty * unit_price, 2)
            w.writerow([f"ORD-{i:05d}", cid, odate.isoformat(), cat, region, qty, unit_price, rev])


def load_to_sqlite(csv_path: Path, db_path: Path) -> sqlite3.Connection:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE orders (
            order_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            order_date TEXT NOT NULL,
            category TEXT NOT NULL,
            region TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            revenue REAL NOT NULL
        )
        """
    )
    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [
            (r["order_id"], r["customer_id"], r["order_date"], r["category"], r["region"], int(r["quantity"]), float(r["unit_price"]), float(r["revenue"]))
            for r in reader
        ]
    conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    return conn


def compute_analytics(conn: sqlite3.Connection) -> Dict[str, object]:
    kpi_row = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT customer_id), ROUND(SUM(revenue), 2), ROUND(AVG(revenue), 2), MAX(order_date) FROM orders"
    ).fetchone()
    total_orders, unique_customers, total_revenue, aov, max_date_str = kpi_row
    ref_date = dt.date.fromisoformat(max_date_str)

    monthly = [
        {"month": r[0], "orders": r[1], "revenue": r[2]}
        for r in conn.execute(
            "SELECT substr(order_date, 1, 7) AS m, COUNT(*), ROUND(SUM(revenue), 2) FROM orders GROUP BY m ORDER BY m"
        ).fetchall()
    ]
    by_category = [
        {"category": r[0], "orders": r[1], "revenue": r[2]}
        for r in conn.execute(
            "SELECT category, COUNT(*), ROUND(SUM(revenue), 2) FROM orders GROUP BY category ORDER BY 3 DESC"
        ).fetchall()
    ]
    by_region = [
        {"region": r[0], "orders": r[1], "revenue": r[2]}
        for r in conn.execute(
            "SELECT region, COUNT(*), ROUND(SUM(revenue), 2) FROM orders GROUP BY region ORDER BY 3 DESC"
        ).fetchall()
    ]

    # RFM segmentation (Recency days, Frequency orders, Monetary spend)
    rfm_rows = conn.execute(
        "SELECT customer_id, MAX(order_date), COUNT(*), SUM(revenue) FROM orders GROUP BY customer_id"
    ).fetchall()
    segments: Dict[str, int] = defaultdict(int)
    for _cid, last_str, freq, monetary in rfm_rows:
        recency = (ref_date - dt.date.fromisoformat(last_str)).days
        if recency <= 45 and freq >= 5 and monetary >= 20000:
            segments["Champions"] += 1
        elif recency <= 90 and freq >= 3:
            segments["Loyal"] += 1
        elif recency <= 60:
            segments["Active"] += 1
        elif recency <= 150:
            segments["At Risk"] += 1
        else:
            segments["Hibernating"] += 1

    # Cohort retention (first order month vs subsequent active months)
    cohort_first = dict(
        conn.execute("SELECT customer_id, MIN(substr(order_date,1,7)) FROM orders GROUP BY customer_id").fetchall()
    )
    active_by_cohort: Dict[str, Dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for cid, odate in conn.execute("SELECT customer_id, substr(order_date,1,7) FROM orders").fetchall():
        active_by_cohort[cohort_first[cid]][odate].add(cid)

    cohort_m1 = []
    for c_month in sorted(active_by_cohort)[:6]:
        size = len(active_by_cohort[c_month][c_month])
        later = sorted(m for m in active_by_cohort[c_month] if m > c_month)
        m1_ret = round((len(active_by_cohort[c_month][later[0]]) / size) * 100, 1) if later and size else 0.0
        cohort_m1.append({"cohort": c_month, "customers": size, "next_active_pct": m1_ret})

    return {
        "note": "Reproducible synthetic commerce dataset (seed=42); educational analytics demo.",
        "kpis": {
            "total_orders": total_orders,
            "unique_customers": unique_customers,
            "total_revenue": total_revenue,
            "avg_order_value": aov,
        },
        "monthly": monthly,
        "by_category": by_category,
        "by_region": by_region,
        "rfm_segments": dict(sorted(segments.items(), key=lambda kv: -kv[1])),
        "cohorts": cohort_m1,
    }


def render_dashboard_html(summary: Dict[str, object], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data_json = json.dumps(summary)
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PySales Analytics Dashboard</title>
  <style>
    /* Warm Financial Editorial Theme (inspired by Financial Times / Gruvbox Light) */
    body {{ font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; background:#fff6ec; color:#261f1a; margin:0; padding:28px 20px 44px; }}
    .wrap {{ max-width:1060px; margin:0 auto; }}
    header {{ border-top:4px solid #8c2d19; border-bottom:1px solid #d6c7b7; padding:16px 0 14px; margin-bottom:20px; }}
    h1 {{ font-family: Georgia, 'Times New Roman', serif; margin:0; font-size:2rem; color:#261f1a; letter-spacing:-0.02em; }}
    h2 {{ font-family: Georgia, 'Times New Roman', serif; font-size:1.1rem; margin:0 0 12px; color:#8c2d19; border-bottom:1px solid #e6d8c8; padding-bottom:6px; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:14px; margin:16px 0; }}
    .card {{ background:#ffffff; border:1px solid #dfd2c3; border-radius:4px; padding:16px; box-shadow:0 1px 2px rgba(38,31,26,0.04); }}
    .kpi-card {{ border-top:3px solid #8c2d19; }}
    .kpi {{ font-family: Georgia, serif; font-size:1.55rem; font-weight:700; color:#261f1a; margin-top:4px; font-variant-numeric: tabular-nums; }}
    .two {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:16px; margin-top:16px; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.87rem; font-variant-numeric: tabular-nums; }}
    th, td {{ padding:7px 8px; border-bottom:1px solid #efe5d8; text-align:left; }}
    th {{ color:#6b5b4e; font-size:0.78rem; text-transform:uppercase; letter-spacing:0.04em; }}
    .bar-bg {{ background:#f3e8dc; border-radius:2px; height:12px; overflow:hidden; }}
    .bar {{ background:#15803d; height:12px; border-radius:2px; }}
    .note-pill {{ display:inline-block; margin-top:8px; font-size:0.78rem; color:#7c2d12; background:#ffedd5; border:1px solid #fdba74; padding:3px 9px; border-radius:3px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>PySales Analytics</h1>
      <p style="color:#6b5b4e;margin:6px 0 0">SQLite Warehouse · Monthly Revenue · Category/Region Mix · RFM Segments · Cohort Retention</p>
      <span class="note-pill" id="note"></span>
    </header>
    <div class="grid" id="kpis"></div>
    <div class="two">
      <section class="card"><h2>Monthly Revenue</h2><div id="monthly"></div></section>
      <section class="card"><h2>Category Mix</h2><div id="cats"></div></section>
    </div>
    <div class="two">
      <section class="card"><h2>RFM Customer Segments</h2><div id="rfm"></div></section>
      <section class="card"><h2>Cohort Next-Month Retention</h2><div id="cohorts"></div></section>
    </div>
  </div>
  <script>
    const D = {data_json};
    document.getElementById('note').textContent = D.note;
    const fmt = (n) => Number(n).toLocaleString('en-IN');
    document.getElementById('kpis').innerHTML = [
      ['Total Orders', fmt(D.kpis.total_orders)],
      ['Unique Customers', fmt(D.kpis.unique_customers)],
      ['Total Revenue', 'INR ' + fmt(D.kpis.total_revenue)],
      ['Avg Order Value', 'INR ' + fmt(D.kpis.avg_order_value)]
    ].map(([k,v]) => `<div class="card kpi-card"><div style="color:#6b5b4e;font-size:0.8rem;text-transform:uppercase;letter-spacing:0.04em">${{k}}</div><div class="kpi">${{v}}</div></div>`).join('');
    const maxM = Math.max(...D.monthly.map(m => m.revenue));
    document.getElementById('monthly').innerHTML = '<table>' + D.monthly.map(m => `<tr><td>${{m.month}}</td><td style="width:55%"><div class="bar-bg"><div class="bar" style="width:${{(m.revenue/maxM*100).toFixed(1)}}%;background:#8c2d19"></div></div></td><td style="text-align:right">${{fmt(m.revenue)}}</td></tr>`).join('') + '</table>';
    const maxC = Math.max(...D.by_category.map(c => c.revenue));
    document.getElementById('cats').innerHTML = '<table>' + D.by_category.map(c => `<tr><td>${{c.category}}</td><td style="width:55%"><div class="bar-bg"><div class="bar" style="width:${{(c.revenue/maxC*100).toFixed(1)}}%"></div></div></td><td style="text-align:right">${{fmt(c.revenue)}}</td></tr>`).join('') + '</table>';
    const totalRfm = Object.values(D.rfm_segments).reduce((a,b)=>a+b,0);
    document.getElementById('rfm').innerHTML = '<table><tr><th>Segment</th><th>Customers</th><th>Share</th></tr>' + Object.entries(D.rfm_segments).map(([k,v]) => `<tr><td>${{k}}</td><td>${{v}}</td><td>${{(v/totalRfm*100).toFixed(1)}}%</td></tr>`).join('') + '</table>';
    document.getElementById('cohorts').innerHTML = '<table><tr><th>Cohort</th><th>Size</th><th>Next Active</th></tr>' + D.cohorts.map(c => `<tr><td>${{c.cohort}}</td><td>${{c.customers}}</td><td>${{c.next_active_pct}}%</td></tr>`).join('') + '</table>';
  </script>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")


def main() -> None:
    csv_path = DATA_DIR / "orders.csv"
    db_path = DATA_DIR / "warehouse.db"
    generate_synthetic_orders(csv_path)
    conn = load_to_sqlite(csv_path, db_path)
    summary = compute_analytics(conn)
    conn.close()
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    (PUBLIC_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    render_dashboard_html(summary, PUBLIC_DIR / "index.html")
    print(json.dumps(summary["kpis"], indent=2))


if __name__ == "__main__":
    main()
