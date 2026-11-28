# DevScope Data Warehouse — Project Report

**Dataset:** Stack Overflow Developer Survey 2022 · 73,268 responses · 77 columns (`data/survey_cleaned.csv.gz`)
**Tools:** Python (pandas, scikit-learn, matplotlib), SQLite

---
## 1. Traditional Data Warehouse

A traditional (Inmon/Kimball-style) warehouse is **subject-oriented, integrated, non-volatile and time-variant**,
loaded through an ETL pipeline into a separate analytical store. Here:

```
survey_cleaned.csv.gz ──► STAGING (stg_survey: raw copy) ──► TRANSFORM (clean, conform) ──► WAREHOUSE (star schema)
```

| ETL step | What happens (`etl/build_warehouse.py`) |
|---|---|
| Extract | Read the CSV into a DataFrame |
| Stage | Raw copy loaded to `stg_survey`; dropped after load (transient staging) |
| Transform | `YearsCodePro` text (`Less than 1 year`, `More than 50 years`) → numbers; multi-select employment → one primary status; countries → continents; education → groups; org size → Small/Medium/Large; gender/age conformed; missing values → `Unknown` in dimensions, kept `NULL` for numeric measures (never fabricated) |
| Data quality | Duplicate IDs (0), non-positive salaries (0, would be nulled), salaries > 1M USD (865, kept but handled by the outlier cap), missing country (1,497) and missing salary (35,197) are counted into table `etl_data_quality_log` |
| Load | Dimensions first (surrogate keys), then fact, then bridges; `PRAGMA foreign_key_check` = 0 violations |

**Loaded volumes:** fact 73,268 · dim_country 181 · dim_education 10 · dim_work 292 · dim_experience 53 ·
dim_demographic 45 · dim_devtype 29 · dim_technology 134 · bridge_technology 1,960,463 · bridge_devtype 164,790.

## 2. Dimensional Modelling (star schema)

![star schema](star_schema.png)

* **Business process:** the developer survey response.
* **Grain:** one row per respondent (`fact_response`). Declared first, then dimensions and measures are chosen to match it.
* **Measures:** `annual_comp_usd` (non-additive across people → use AVG/MEDIAN), `years_coding`, `years_coding_pro`,
  `work_exp_years`, counts of languages/databases/roles, and `response_count` (fully additive).
* **Dimensions and hierarchies:**
  Country (Continent → Country) · Education (Group → Level) · Experience (Band → Years) · Work (junk/combination
  dimension of branch, employment, remote, org size) · Demographic (age, gender).
* **Bridge tables:** one respondent uses many technologies and has many roles (many-to-many). The multi-select answers
  are exploded into `bridge_response_technology` (with `usage_type` = *HaveWorkedWith / WantToWorkWith*) and
  `bridge_response_devtype`, which keeps the fact grain clean.
* **Surrogate keys** on all dimensions; `response_key` is a degenerate dimension.
* **Design decision — no date dimension:** the survey is a single snapshot (2022), so a time dimension would hold one
  member. It would be added if more survey years were loaded (then the model becomes a multi-year star).
* **Why star and not snowflake:** hierarchies are flattened inside each dimension → fewer joins, faster OLAP.

## 3. OLAP Analysis

Queries are in `sql/02_olap_queries.sql`; results in `outputs/olap_*.csv` and `outputs/olap_cube_results.xlsx`.
Salary measures use salaries between 0 and the 95th percentile (383,916 USD) to limit the effect of extreme values.

| OLAP operation | Query | Example finding |
|---|---|---|
| **Roll-up** | Country → Continent → Grand total (q1) | Avg salary: North America 134k, Oceania 95k, Europe 68k, Asia 41k, South America 38k, Africa 31k |
| **Drill-down** | Continent → Country (Europe) → Experience (Germany) (q2) | Same cube, finer level each step |
| **Slice** | Country = India → education (q3) | Bachelor's: 4,121 respondents, avg 31k USD |
| **Dice** | Continent ∈ {Europe, N. America} ∧ Education ∈ {Undergrad, Postgrad} ∧ remote known (q4) | Sub-cube of several dimensions |
| **Pivot** | Experience band × remote mode (q5, plus median pivot) | Median salary rises with experience; fully remote and hybrid pay more than in-person in every band |
| **CUBE** | All grouping combinations of continent × education (q6) | 4 aggregation levels in one result |
| **Bridge cube** | Languages used vs wanted (q7), language × continent (q8), role × salary (q9) | Rust (+10.5k), Go (+7.6k) and TypeScript (+1.3k) have positive interest gap; JavaScript (−14.9k) and HTML/CSS (−13.7k) the most negative |

Charts: `outputs/chart_rollup_continent.png`, `chart_drilldown.png`, `chart_pivot_heatmap.png`,
`chart_languages_used_vs_wanted.png`. SQLite has no `ROLLUP`/`CUBE` keyword, so they are written with `UNION ALL`
(equivalent to `GROUP BY ROLLUP/CUBE` in Oracle/SQL Server/PostgreSQL).

## 4. Decision Tree Algorithm

**Problem:** classify a developer as earning **above or below the median salary** (63,986 USD) from experience,
country/continent, education, employment, remote status, organisation size, age and technology-count features,
read from the warehouse (36,184 usable rows, 45 features, 75/25 stratified split).

**Algorithm (CART):**
1. At a node, try every feature and every threshold.
2. Score a split by Gini impurity: `Gini = 1 − Σ pᵢ²`; choose the split with the biggest drop
   `Gini(parent) − (nL/n)·Gini(left) − (nR/n)·Gini(right)`.
3. Recurse on both children until `max_depth`, `min_samples_leaf` or a pure node stops growth (pre-pruning).
4. A leaf predicts the majority class; its class share is the probability.

Two implementations: (A) written from scratch with NumPy (`DecisionTreeScratch`), (B) scikit-learn tuned with 5-fold
GridSearchCV over depth, leaf size and criterion (gini/entropy).

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|---|---|---|---|
| Majority baseline | 0.503 | – | – | – | – |
| (A) From-scratch CART (depth 5) | 0.775 | 0.791 | 0.742 | 0.766 | 0.850 |
| (B) scikit-learn (entropy, depth 10, leaf 100) | 0.788 | 0.780 | 0.797 | 0.789 | 0.874 |

Cross-validated accuracy of (B): 0.791, close to test accuracy, so no major overfitting. The depth curve is in
`outputs/dt_depth_curve.png`.

**Findings:** the strongest splits are *country = United States* (importance ≈ 0.48) and *years of professional
experience* (≈ 0.22), followed by Canada, Oceania, Europe and the UK. In the from-scratch rules, US full-time
employees who are not fully in-person are almost all above the median (p ≈ 0.91–0.98 depending on experience and company size), while non-US developers with up to
5 years of experience outside Canada/Oceania are rarely above it (p ≈ 0.08–0.21).

Files: `outputs/decision_tree_report.txt` (metrics + full rules), `dt_tree.png`, `dt_feature_importance.png`,
`dt_confusion_matrix.png`, `dt_depth_curve.png`, `dt_metrics.json`.

## 5. Limitations
* Survey answers are self-reported and optional; about half of the respondents did not report a salary.
* Salaries are converted to USD by the survey, without purchasing-power adjustment, so country dominates salary.
* The model shows association, not causation. A single 2022 snapshot cannot show trends over time.
* Country-to-continent mapping was done by hand; Cyprus and Georgia/Turkey-type cases are assigned to one continent.

## 6. Likely viva questions
* **OLTP vs OLAP / DW?** DW is read-optimised, historical, integrated; OLTP handles day-to-day transactions.
* **Star vs snowflake?** Star keeps denormalised dimensions (fast); snowflake normalises them (less redundancy, more joins).
* **What is the grain?** One respondent per row of `fact_response`.
* **Why bridge tables?** Multi-valued attributes (technologies, roles) are many-to-many with the fact.
* **Why Gini?** It measures node impurity; lower is purer. Entropy/information gain is the alternative.
* **How to avoid overfitting?** Limit depth, minimum leaf size, cross-validation, cost-complexity pruning.
