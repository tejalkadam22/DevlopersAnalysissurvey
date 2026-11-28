"""
DevScope OLAP analysis on the warehouse
=======================================
1. Executes every named query in sql/02_olap_queries.sql  -> outputs/olap_*.csv
2. Builds pandas cubes (median salary - SQLite has no MEDIAN) -> Excel workbook + charts
Run:  python olap/olap_analysis.py      (after etl/build_warehouse.py)
"""
import re
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "warehouse" / "devscope_dw.db"
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
con = sqlite3.connect(DB)

# ------------------------------------------------ flat star-join view for pandas cubes
flat = pd.read_sql("""
    SELECT f.response_key, f.annual_comp_usd, f.years_coding_pro, f.num_languages_used,
           c.continent, c.country, e.education_group, e.education_level,
           w.main_branch, w.employment_type, w.remote_work, w.org_size_group,
           x.pro_years_band, x.sort_order, d.age_group, d.gender
    FROM fact_response f
    JOIN dim_country c USING(country_key) JOIN dim_education e USING(education_key)
    JOIN dim_work w USING(work_key) JOIN dim_experience x USING(experience_key)
    JOIN dim_demographic d USING(demographic_key)""", con)

cap = float(flat.loc[flat.annual_comp_usd > 0, "annual_comp_usd"].quantile(0.95))
print(f"Salary outlier cap (95th percentile) = {cap:,.0f} USD")

# ------------------------------------------------ 1. run the SQL OLAP queries
sql_text = (ROOT / "sql" / "02_olap_queries.sql").read_text()
blocks = re.split(r"^-- name: (\w+)\s*$", sql_text, flags=re.M)[1:]
results = {}
for name, body in zip(blocks[0::2], blocks[1::2]):
    q = "\n".join(l for l in body.splitlines() if not l.strip().startswith("--"))
    df = pd.read_sql(q, con, params={"cap": cap})
    results[name] = df
    df.to_csv(OUT / f"olap_{name}.csv", index=False)
    print(f"  {name:<48} {len(df):>4} rows")

# ------------------------------------------------ 2. pandas cubes with MEDIAN
sal = flat[(flat.annual_comp_usd > 0) & (flat.annual_comp_usd <= cap)]

cube_dims = ["continent", "education_group", "pro_years_band", "remote_work"]
def pivot_median(rows, cols, df=sal, min_n=30):
    g = df.groupby([rows, cols]).annual_comp_usd.agg(["median", "count"]).reset_index()
    g = g[g["count"] >= min_n]
    return g.pivot(index=rows, columns=cols, values="median")

p_exp_remote = pivot_median("pro_years_band", "remote_work")
p_cont_edu = pivot_median("continent", "education_group")
order = ["0-2 yrs", "3-5 yrs", "6-10 yrs", "11-20 yrs", "21+ yrs"]
p_exp_remote = p_exp_remote.reindex([o for o in order if o in p_exp_remote.index])

# full 3-D cube (continent x education x experience) as tidy table
cube3 = (sal.groupby(["continent", "education_group", "pro_years_band"]).annual_comp_usd
            .agg(respondents="count", median_comp="median", mean_comp="mean").round(0).reset_index())

# Roll-up chain via pandas  (experience -> all)
rollup_exp = sal.groupby("pro_years_band").annual_comp_usd.agg(["count", "median"]).reindex(order)

with pd.ExcelWriter(OUT / "olap_cube_results.xlsx") as xw:
    for n, df in results.items():
        df.to_excel(xw, sheet_name=n[:31], index=False)
    p_exp_remote.round(0).to_excel(xw, sheet_name="pivot_median_exp_remote")
    p_cont_edu.round(0).to_excel(xw, sheet_name="pivot_median_cont_edu")
    cube3.to_excel(xw, sheet_name="cube3d_cont_edu_exp", index=False)
p_exp_remote.round(0).to_csv(OUT / "olap_pivot_median_exp_remote.csv")
cube3.to_csv(OUT / "olap_cube3d_continent_education_experience.csv", index=False)

# ------------------------------------------------ 3. charts
plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False,
                     "font.size": 9})
C = ["#4f7cff", "#35c2a3", "#f5a623", "#e5566d", "#8e6bff", "#7f8ea3"]

# a) roll-up bar : continent
r2 = results["q2_drilldown_level1_continent"]
r2 = r2[~r2.continent.isin(["Unknown", "Nomadic / unknown"])]
fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
ax[0].barh(r2.continent[::-1], r2.respondents[::-1], color=C[0]); ax[0].set_title("Roll-up: respondents by continent")
ax[1].barh(r2.continent[::-1], r2.avg_comp_usd[::-1], color=C[1]); ax[1].set_title("Roll-up: average salary (USD) by continent")
plt.tight_layout(); plt.savefig(OUT / "chart_rollup_continent.png"); plt.close()

# b) drill-down trio
fig, ax = plt.subplots(1, 3, figsize=(14, 3.8))
d1 = results["q2_drilldown_level1_continent"]; ax[0].bar(d1.continent, d1.avg_comp_usd, color=C[0])
ax[0].set_title("Level 1: continent"); ax[0].tick_params(axis="x", rotation=60)
d2 = results["q2_drilldown_level2_country_in_europe"].head(10); ax[1].bar(d2.country.str[:14], d2.avg_comp_usd, color=C[1])
ax[1].set_title("Level 2: Europe -> country"); ax[1].tick_params(axis="x", rotation=60)
d3 = results["q2_drilldown_level3_experience_in_germany"]; ax[2].bar(d3.pro_years_band, d3.avg_comp_usd, color=C[2])
ax[2].set_title("Level 3: Germany -> experience"); ax[2].tick_params(axis="x", rotation=60)
for a in ax: a.set_ylabel("avg salary USD")
plt.tight_layout(); plt.savefig(OUT / "chart_drilldown.png"); plt.close()

# c) pivot heatmap (median salary)
fig, ax = plt.subplots(figsize=(6.5, 4))
im = ax.imshow(p_exp_remote.values, cmap="Blues", aspect="auto")
ax.set_xticks(range(p_exp_remote.shape[1])); ax.set_xticklabels(p_exp_remote.columns, rotation=20)
ax.set_yticks(range(p_exp_remote.shape[0])); ax.set_yticklabels(p_exp_remote.index)
for i in range(p_exp_remote.shape[0]):
    for j in range(p_exp_remote.shape[1]):
        v = p_exp_remote.values[i, j]
        if not np.isnan(v): ax.text(j, i, f"{v/1000:.0f}k", ha="center", va="center",
                                    color="white" if v > np.nanmax(p_exp_remote.values) * .6 else "black")
ax.set_title("Pivot: median salary - experience x remote work"); plt.colorbar(im, label="USD")
plt.tight_layout(); plt.savefig(OUT / "chart_pivot_heatmap.png"); plt.close()

# d) language used vs wanted
l = results["q7_top_languages_used_vs_wanted"].head(12)
x = np.arange(len(l)); fig, ax = plt.subplots(figsize=(10, 4))
ax.bar(x - .2, l.used_by, .4, label="Have worked with", color=C[0]); ax.bar(x + .2, l.wanted_by, .4, label="Want to work with", color=C[1])
ax.set_xticks(x); ax.set_xticklabels(l.language, rotation=40, ha="right"); ax.legend(); ax.set_title("Technology cube: used vs wanted (languages)")
plt.tight_layout(); plt.savefig(OUT / "chart_languages_used_vs_wanted.png"); plt.close()

print("\nExample outputs")
print(results["q5_pivot_experience_by_remote"].to_string(index=False))
print(results["q6_cube_continent_education"].head(12).to_string(index=False))
print("OLAP analysis complete ->", OUT)
