# DevScope Data Warehouse Project

Data warehouse built on the **Stack Overflow Developer Survey 2022** (73,268 respondents) — the same data used by the
DevScope Streamlit dashboard. It covers the four required components:

| # | Component | Where |
|---|-----------|-------|
| 1 | **Traditional Data Warehouse** (Source → Staging → Transform → Warehouse, SQLite) | `etl/build_warehouse.py`, `warehouse/devscope_dw.db` |
| 2 | **Dimensional Modelling** (Kimball star schema, hierarchies, bridge tables) | `sql/01_schema.sql`, `docs/star_schema.png` |
| 3 | **OLAP Analysis** (roll-up, drill-down, slice, dice, pivot, cube) | `sql/02_olap_queries.sql`, `olap/olap_analysis.py` |
| 4 | **Decision Tree algorithm** (CART from scratch + scikit-learn) | `ml/decision_tree.py` |

Full explanation, results and viva notes: **`docs/REPORT.md`**.

## Folder structure
```
DevScope_DataWarehouse/
├── README.md
├── requirements.txt
├── run_all.py                  # runs everything
├── data/survey_cleaned.csv.gz  # source
├── etl/build_warehouse.py      # extract, stage, transform, load
├── sql/01_schema.sql           # DDL for the star schema
├── sql/02_olap_queries.sql     # named OLAP queries
├── olap/olap_analysis.py       # runs queries, pandas cubes, charts, Excel
├── ml/decision_tree.py         # decision tree (scratch + sklearn)
├── docs/REPORT.md  docs/star_schema.png  docs/draw_star_schema.py
├── warehouse/devscope_dw.db    # built warehouse (rebuild any time)
└── outputs/                    # CSVs, Excel cube, charts, decision tree report
```

## Run
```bash
pip install -r requirements.txt
python run_all.py          # ~1 minute; or run the scripts one by one in the order ETL -> OLAP -> ML
```
Open `warehouse/devscope_dw.db` with DB Browser for SQLite (or `sqlite3`) to run your own SQL.
