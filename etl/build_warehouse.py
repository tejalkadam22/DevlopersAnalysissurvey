"""
DevScope Data Warehouse - ETL pipeline
======================================
Traditional 3-stage warehouse load:

    SOURCE (csv.gz)  ->  STAGING (stg_survey)  ->  TRANSFORM (clean / conform)  ->  DW (star schema)

Run:  python etl/build_warehouse.py
Output: warehouse/devscope_dw.db   (SQLite)
"""
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "survey_cleaned.csv.gz"
DB = ROOT / "warehouse" / "devscope_dw.db"
SCHEMA = ROOT / "sql" / "01_schema.sql"

# ---------------------------------------------------------------- lookups
CONTINENTS = {
    "Africa": ["Algeria", "Angola", "Benin", "Botswana", "Burkina Faso", "Cameroon", "Cape Verde", "Chad",
               "Congo, Republic of the...", "Côte d'Ivoire", "Democratic Republic of the Congo", "Djibouti",
               "Egypt", "Ethiopia", "Gabon", "Gambia", "Ghana", "Guinea", "Kenya", "Lesotho", "Liberia",
               "Libyan Arab Jamahiriya", "Madagascar", "Malawi", "Mali", "Mauritania", "Mauritius", "Morocco",
               "Mozambique", "Namibia", "Niger", "Nigeria", "Rwanda", "Senegal", "Seychelles", "Sierra Leone",
               "Somalia", "South Africa", "Sudan", "Swaziland", "Togo", "Tunisia", "Uganda",
               "United Republic of Tanzania", "Zambia", "Zimbabwe"],
    "Asia": ["Afghanistan", "Armenia", "Azerbaijan", "Bahrain", "Bangladesh", "Bhutan", "Brunei Darussalam",
             "Cambodia", "China", "Georgia", "Hong Kong (S.A.R.)", "India", "Indonesia",
             "Iran, Islamic Republic of...", "Iraq", "Israel", "Japan", "Jordan", "Kazakhstan", "Kuwait",
             "Kyrgyzstan", "Lao People's Democratic Republic", "Lebanon", "Malaysia", "Maldives", "Mongolia",
             "Myanmar", "Nepal", "North Korea", "Oman", "Pakistan", "Palestine", "Philippines", "Qatar",
             "Republic of Korea", "South Korea", "Saudi Arabia", "Singapore", "Sri Lanka",
             "Syrian Arab Republic", "Taiwan", "Tajikistan", "Thailand", "Timor-Leste", "Turkey",
             "Turkmenistan", "United Arab Emirates", "Uzbekistan", "Viet Nam", "Yemen"],
    "Europe": ["Albania", "Andorra", "Austria", "Belarus", "Belgium", "Bosnia and Herzegovina", "Bulgaria",
               "Croatia", "Cyprus", "Czech Republic", "Denmark", "Estonia", "Finland", "France", "Germany",
               "Greece", "Hungary", "Iceland", "Ireland", "Isle of Man", "Italy", "Kosovo", "Latvia",
               "Lithuania", "Luxembourg", "Malta", "Monaco", "Montenegro", "Netherlands", "Norway", "Poland",
               "Portugal", "Republic of Moldova", "Romania", "Russian Federation", "San Marino", "Serbia",
               "Slovakia", "Slovenia", "Spain", "Sweden", "Switzerland",
               "The former Yugoslav Republic of Macedonia", "Ukraine",
               "United Kingdom of Great Britain and Northern Ireland"],
    "North America": ["Antigua and Barbuda", "Bahamas", "Barbados", "Belize", "Canada", "Costa Rica", "Cuba",
                      "Dominican Republic", "El Salvador", "Guatemala", "Haiti", "Honduras", "Jamaica",
                      "Mexico", "Nicaragua", "Panama", "Saint Kitts and Nevis", "Saint Lucia",
                      "Trinidad and Tobago", "United States of America"],
    "South America": ["Argentina", "Bolivia", "Brazil", "Chile", "Colombia", "Ecuador", "Guyana", "Paraguay",
                      "Peru", "Suriname", "Uruguay", "Venezuela, Bolivarian Republic of..."],
    "Oceania": ["Australia", "Fiji", "New Zealand", "Palau", "Papua New Guinea", "Solomon Islands"],
}
COUNTRY_TO_CONTINENT = {c: k for k, v in CONTINENTS.items() for c in v}

TECH_COLUMNS = {   # category -> (have column, want column)
    "Language":      ("LanguageHaveWorkedWith", "LanguageWantToWorkWith"),
    "Database":      ("DatabaseHaveWorkedWith", "DatabaseWantToWorkWith"),
    "Platform":      ("PlatformHaveWorkedWith", "PlatformWantToWorkWith"),
    "Web framework": ("WebframeHaveWorkedWith", "WebframeWantToWorkWith"),
    "Misc tech":     ("MiscTechHaveWorkedWith", "MiscTechWantToWorkWith"),
    "Tools":         ("ToolsTechHaveWorkedWith", "ToolsTechWantToWorkWith"),
}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- transform helpers
def simplify_employment(v):
    if pd.isna(v):
        return "Unknown"
    if "Employed, full-time" in v:
        return "Employed full-time"
    if "Independent contractor" in v:
        return "Freelancer / self-employed"
    if "Employed, part-time" in v:
        return "Employed part-time"
    if "Student" in v:
        return "Student"
    if "looking for work" in v:
        return "Job seeking"
    if "Retired" in v:
        return "Retired"
    if "not looking" in v:
        return "Not employed"
    return "Other"


def education_group(v):
    if pd.isna(v):
        return "Unknown"
    if v.startswith(("Primary", "Secondary")):
        return "School"
    if v.startswith(("Some college", "Associate", "Bachelor")):
        return "Undergraduate"
    if v.startswith(("Master", "Other doctoral", "Professional")):
        return "Postgraduate"
    return "Other"


def org_size_group(v):
    if pd.isna(v) or v.startswith("I don"):
        return "Unknown"
    if v.startswith(("Just me", "2 to 9", "10 to 19")):
        return "Small (<20)"
    if v.startswith(("20 to 99", "100 to 499")):
        return "Medium (20-499)"
    return "Large (500+)"


def gender_simple(v):
    if pd.isna(v):
        return "Unknown"
    if v in ("Man", "Woman", "Prefer not to say"):
        return v
    return "Non-binary / other / multiple"


def parse_years(v):
    """'Less than 1 year' -> 0.5, 'More than 50 years' -> 51, '12' -> 12.0"""
    if pd.isna(v):
        return np.nan
    if str(v).startswith("Less than"):
        return 0.5
    if str(v).startswith("More than"):
        return 51.0
    try:
        return float(v)
    except ValueError:
        return np.nan


def exp_band(y):
    if pd.isna(y):
        return ("Unknown", 99)
    if y <= 2:
        return ("0-2 yrs", 1)
    if y <= 5:
        return ("3-5 yrs", 2)
    if y <= 10:
        return ("6-10 yrs", 3)
    if y <= 20:
        return ("11-20 yrs", 4)
    return ("21+ yrs", 5)


def count_items(series):
    return series.fillna("").map(lambda s: 0 if s == "" else s.count(";") + 1).astype(int)


def explode_multi(df, col):
    s = df[["ResponseId", col]].dropna()
    s = s.assign(item=s[col].str.split(";")).explode("item")
    s["item"] = s["item"].str.strip()
    return s[s["item"] != ""][["ResponseId", "item"]]


# ---------------------------------------------------------------- main
def main():
    t0 = time.time()
    DB.parent.mkdir(exist_ok=True)
    if DB.exists():
        DB.unlink()

    # ---- 1. EXTRACT
    log("EXTRACT  reading source file")
    raw = pd.read_csv(SRC)
    log(f"         {len(raw):,} rows x {raw.shape[1]} columns")

    con = sqlite3.connect(DB)
    # ---- 2. STAGING (raw copy, untouched) - classic staging area
    log("STAGE    loading stg_survey (raw copy of the source)")
    stg_cols = ["ResponseId", "MainBranch", "Employment", "RemoteWork", "EdLevel", "YearsCode", "YearsCodePro",
                "DevType", "OrgSize", "Country", "Age", "Gender", "WorkExp", "ConvertedCompYearly",
                "CompTotal"] + [c for pair in TECH_COLUMNS.values() for c in pair]
    raw[stg_cols].to_sql("stg_survey", con, index=False, if_exists="replace")

    # ---- 3. TRANSFORM
    log("TRANSFORM cleaning and conforming dimensions")
    df = raw.copy()
    df["years_code"] = df["YearsCode"].map(parse_years)
    df["years_pro"] = df["YearsCodePro"].map(parse_years)

    # data-quality rules (logged, not silently applied)
    dq = {}
    dq["duplicate ResponseId"] = int(df["ResponseId"].duplicated().sum())
    dq["salary <= 0"] = int((df["ConvertedCompYearly"] <= 0).sum())
    dq["salary > 1,000,000 USD (suspected outliers, kept but flagged)"] = int((df["ConvertedCompYearly"] > 1_000_000).sum())
    dq["missing country"] = int(df["Country"].isna().sum())
    dq["missing salary"] = int(df["ConvertedCompYearly"].isna().sum())
    df.loc[df["ConvertedCompYearly"] <= 0, "ConvertedCompYearly"] = np.nan
    df = df.drop_duplicates("ResponseId")
    for k, v in dq.items():
        log(f"         DQ  {k}: {v:,}")

    # ---- 4. LOAD  dimensions
    log("LOAD     creating star schema")
    con.executescript(SCHEMA.read_text())

    # dim_country
    d = pd.DataFrame({"country": df["Country"].fillna("Unknown").unique()})
    d["continent"] = d["country"].map(lambda c: "Unknown" if c == "Unknown" else
                                      ("Nomadic / unknown" if c == "Nomadic" else COUNTRY_TO_CONTINENT.get(c, "Other")))
    d = d.sort_values("country").reset_index(drop=True)
    d.insert(0, "country_key", d.index + 1)
    d.to_sql("dim_country", con, index=False, if_exists="append")
    country_map = dict(zip(d.country, d.country_key))
    unmapped = d[d.continent == "Other"].country.tolist()
    if unmapped:
        log(f"         WARNING unmapped countries -> continent 'Other': {unmapped}")

    # dim_education
    e = pd.DataFrame({"education_level": df["EdLevel"].fillna("Unknown").unique()})
    e["education_group"] = e["education_level"].map(lambda v: "Unknown" if v == "Unknown" else education_group(v))
    e = e.sort_values("education_level").reset_index(drop=True)
    e.insert(0, "education_key", e.index + 1)
    e.to_sql("dim_education", con, index=False, if_exists="append")
    edu_map = dict(zip(e.education_level, e.education_key))

    # dim_work (junk/combination dimension)
    df["employment_type"] = df["Employment"].map(simplify_employment)
    df["main_branch"] = df["MainBranch"].fillna("Unknown")
    df["remote_work"] = df["RemoteWork"].fillna("Unknown")
    df["org_size"] = df["OrgSize"].fillna("Unknown")
    df["org_size_group"] = df["OrgSize"].map(org_size_group)
    wcols = ["main_branch", "employment_type", "remote_work", "org_size", "org_size_group"]
    w = df[wcols].drop_duplicates().sort_values(wcols).reset_index(drop=True)
    w.insert(0, "work_key", w.index + 1)
    w.to_sql("dim_work", con, index=False, if_exists="append")
    df = df.merge(w, on=wcols, how="left")

    # dim_experience
    df["pro_years_int"] = np.floor(df["years_pro"]).astype("Float64")
    bands = df["years_pro"].map(exp_band)
    df["pro_years_band"] = bands.map(lambda t: t[0])
    df["exp_sort"] = bands.map(lambda t: t[1])
    x = (df[["pro_years_band", "pro_years_int", "exp_sort"]].drop_duplicates()
         .sort_values(["exp_sort", "pro_years_int"]).reset_index(drop=True))
    x.insert(0, "experience_key", x.index + 1)
    x.rename(columns={"pro_years_int": "pro_years", "exp_sort": "sort_order"}).to_sql(
        "dim_experience", con, index=False, if_exists="append")
    df = df.merge(x[["experience_key", "pro_years_band", "pro_years_int"]],
                  on=["pro_years_band", "pro_years_int"], how="left")

    # dim_demographic
    df["age_group"] = df["Age"].fillna("Unknown")
    df["gender_simple"] = df["Gender"].map(gender_simple)
    dm = df[["age_group", "gender_simple"]].drop_duplicates().sort_values(["age_group", "gender_simple"]).reset_index(drop=True)
    dm.insert(0, "demographic_key", dm.index + 1)
    dm.rename(columns={"gender_simple": "gender"}).to_sql("dim_demographic", con, index=False, if_exists="append")
    df = df.merge(dm, on=["age_group", "gender_simple"], how="left")

    # dim_devtype + bridge
    dev = explode_multi(df, "DevType")
    dt = pd.DataFrame({"devtype": sorted(dev["item"].unique())})
    dt.insert(0, "devtype_key", dt.index + 1)
    dt.to_sql("dim_devtype", con, index=False, if_exists="append")

    # dim_technology + bridge
    tech_parts, bridge_parts = [], []
    for cat, (have, want) in TECH_COLUMNS.items():
        for col, usage in ((have, "HaveWorkedWith"), (want, "WantToWorkWith")):
            ex = explode_multi(df, col)
            ex["category"], ex["usage_type"] = cat, usage
            bridge_parts.append(ex)
    tb = pd.concat(bridge_parts, ignore_index=True)
    tech = tb[["item", "category"]].drop_duplicates().sort_values(["category", "item"]).reset_index(drop=True)
    tech.insert(0, "technology_key", tech.index + 1)
    tech.rename(columns={"item": "technology_name"}).to_sql("dim_technology", con, index=False, if_exists="append")

    # ---- fact table
    df["country_key"] = df["Country"].fillna("Unknown").map(country_map)
    df["education_key"] = df["EdLevel"].fillna("Unknown").map(edu_map)
    df["num_languages_used"] = count_items(df["LanguageHaveWorkedWith"])
    df["num_languages_want"] = count_items(df["LanguageWantToWorkWith"])
    df["num_databases_used"] = count_items(df["DatabaseHaveWorkedWith"])
    df["num_devtypes"] = count_items(df["DevType"])
    fact = pd.DataFrame({
        "response_key": df["ResponseId"],
        "country_key": df["country_key"], "education_key": df["education_key"], "work_key": df["work_key"],
        "experience_key": df["experience_key"], "demographic_key": df["demographic_key"],
        "annual_comp_usd": df["ConvertedCompYearly"], "years_coding": df["years_code"],
        "years_coding_pro": df["years_pro"], "work_exp_years": df["WorkExp"],
        "num_languages_used": df["num_languages_used"], "num_languages_want": df["num_languages_want"],
        "num_databases_used": df["num_databases_used"], "num_devtypes": df["num_devtypes"],
        "response_count": 1,
    })
    assert fact.drop(columns=["annual_comp_usd", "years_coding", "years_coding_pro", "work_exp_years"]).notna().all().all(), \
        "orphan surrogate keys found"
    fact.to_sql("fact_response", con, index=False, if_exists="append", chunksize=20000)
    log(f"         fact_response: {len(fact):,} rows")

    # bridges
    tb = tb.merge(tech.rename(columns={"item": "item"}), on=["item", "category"])
    br = tb[["ResponseId", "technology_key", "usage_type"]].drop_duplicates()
    br.columns = ["response_key", "technology_key", "usage_type"]
    br.to_sql("bridge_response_technology", con, index=False, if_exists="append", chunksize=100000)
    log(f"         bridge_response_technology: {len(br):,} rows")

    bd = dev.merge(dt, left_on="item", right_on="devtype")[["ResponseId", "devtype_key"]].drop_duplicates()
    bd.columns = ["response_key", "devtype_key"]
    bd.to_sql("bridge_response_devtype", con, index=False, if_exists="append", chunksize=100000)
    log(f"         bridge_response_devtype: {len(bd):,} rows")

    # ---- DQ log table + analyse
    pd.DataFrame({"rule": list(dq.keys()), "rows_affected": list(dq.values())}).to_sql(
        "etl_data_quality_log", con, index=False, if_exists="replace")
    con.execute("PRAGMA foreign_keys = ON")
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    log(f"         referential integrity violations: {len(bad)}")
    con.execute("DROP TABLE stg_survey")        # staging is transient in a traditional DW
    con.commit()
    con.execute("ANALYZE")
    con.execute("VACUUM")
    con.close()
    log(f"DONE     warehouse built in {time.time() - t0:.1f}s -> {DB}  ({DB.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
