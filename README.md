# py-sales-analytics

**Live Demo:** https://py-sales-analytics.vercel.app

A zero-dependency **Data Analytics** ETL & dashboard pipeline in Python + SQLite implementing **monthly revenue tracking**, **category/region mix**, **RFM customer segmentation**, and **cohort retention**, exporting a static **Warm Financial Editorial BI** dashboard.

> **Dataset note:** Uses a reproducible synthetic dataset (`seed=42`, 900 orders, 180 customers).

## Architecture

```mermaid
flowchart LR
    CSV["orders.csv<br/>(seed=42 synthetic)"] --> DB[("SQLite Warehouse")]
    DB --> SQL["KPIs · Monthly · Category · RFM · Cohort"]
    SQL --> Dash["public/index.html<br/>Interactive Static Dashboard"]
```

## Run & Test

```bash
python -m unittest discover -s tests -v
python src/pipeline.py
```

## License

MIT License — see [LICENSE](LICENSE).
