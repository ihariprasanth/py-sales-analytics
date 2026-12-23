from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pipeline import compute_analytics, generate_synthetic_orders, load_to_sqlite


class TestSalesAnalytics(unittest.TestCase):
    def test_etl_rfm_and_cohort_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            csv_p = t / "orders.csv"
            db_p = t / "wh.db"
            generate_synthetic_orders(csv_p, n_customers=60, n_orders=300, seed=7)
            conn = load_to_sqlite(csv_p, db_p)
            summary = compute_analytics(conn)
            conn.close()
            self.assertEqual(summary["kpis"]["total_orders"], 300)
            self.assertEqual(sum(summary["rfm_segments"].values()), summary["kpis"]["unique_customers"])
            self.assertAlmostEqual(
                sum(c["revenue"] for c in summary["by_category"]),
                summary["kpis"]["total_revenue"],
                delta=1.0,
            )


if __name__ == "__main__":
    unittest.main()
