-- =====================================================================
-- DevScope Data Warehouse : STAR SCHEMA (Kimball dimensional model)
-- Source : Stack Overflow Developer Survey 2022 (survey_cleaned.csv.gz)
-- GRAIN  : one row in fact_response = one survey respondent
-- =====================================================================
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS bridge_response_devtype;
DROP TABLE IF EXISTS bridge_response_technology;
DROP TABLE IF EXISTS fact_response;
DROP TABLE IF EXISTS dim_country;
DROP TABLE IF EXISTS dim_education;
DROP TABLE IF EXISTS dim_work;
DROP TABLE IF EXISTS dim_experience;
DROP TABLE IF EXISTS dim_demographic;
DROP TABLE IF EXISTS dim_devtype;
DROP TABLE IF EXISTS dim_technology;

-- ---------------- DIMENSIONS ----------------
CREATE TABLE dim_country (
    country_key   INTEGER PRIMARY KEY,
    country       TEXT NOT NULL,            -- level 2
    continent     TEXT NOT NULL             -- level 1  (hierarchy: Continent > Country)
);

CREATE TABLE dim_education (
    education_key   INTEGER PRIMARY KEY,
    education_level TEXT NOT NULL,          -- level 2
    education_group TEXT NOT NULL           -- level 1  (School / Undergraduate / Postgraduate / Other)
);

CREATE TABLE dim_work (
    work_key        INTEGER PRIMARY KEY,
    main_branch     TEXT NOT NULL,
    employment_type TEXT NOT NULL,          -- simplified primary employment status
    remote_work     TEXT NOT NULL,
    org_size        TEXT NOT NULL,
    org_size_group  TEXT NOT NULL           -- Small / Medium / Large / Unknown
);

CREATE TABLE dim_experience (
    experience_key  INTEGER PRIMARY KEY,
    pro_years_band  TEXT NOT NULL,          -- level 1 (0-2, 3-5, 6-10, 11-20, 20+)
    pro_years       INTEGER,                -- level 2 (exact whole years, NULL = unknown)
    sort_order      INTEGER NOT NULL
);

CREATE TABLE dim_demographic (
    demographic_key INTEGER PRIMARY KEY,
    age_group       TEXT NOT NULL,
    gender          TEXT NOT NULL
);

CREATE TABLE dim_devtype (
    devtype_key   INTEGER PRIMARY KEY,
    devtype       TEXT NOT NULL
);

CREATE TABLE dim_technology (
    technology_key  INTEGER PRIMARY KEY,
    technology_name TEXT NOT NULL,
    category        TEXT NOT NULL,          -- Language / Database / Platform / Web framework / Misc / Tools
    UNIQUE (technology_name, category)
);

-- ---------------- FACT ----------------
CREATE TABLE fact_response (
    response_key        INTEGER PRIMARY KEY,   -- = ResponseId (degenerate dimension)
    country_key         INTEGER NOT NULL REFERENCES dim_country(country_key),
    education_key       INTEGER NOT NULL REFERENCES dim_education(education_key),
    work_key            INTEGER NOT NULL REFERENCES dim_work(work_key),
    experience_key      INTEGER NOT NULL REFERENCES dim_experience(experience_key),
    demographic_key     INTEGER NOT NULL REFERENCES dim_demographic(demographic_key),
    -- measures
    annual_comp_usd     REAL,                  -- ConvertedCompYearly (NULL if not reported)
    years_coding        REAL,
    years_coding_pro    REAL,
    work_exp_years      REAL,
    num_languages_used  INTEGER NOT NULL,
    num_languages_want  INTEGER NOT NULL,
    num_databases_used  INTEGER NOT NULL,
    num_devtypes        INTEGER NOT NULL,
    response_count      INTEGER NOT NULL DEFAULT 1   -- additive counter
);

-- ---------------- BRIDGES (many-to-many) ----------------
CREATE TABLE bridge_response_technology (
    response_key   INTEGER NOT NULL REFERENCES fact_response(response_key),
    technology_key INTEGER NOT NULL REFERENCES dim_technology(technology_key),
    usage_type     TEXT NOT NULL CHECK (usage_type IN ('HaveWorkedWith','WantToWorkWith')),
    PRIMARY KEY (response_key, technology_key, usage_type)
) WITHOUT ROWID;

CREATE TABLE bridge_response_devtype (
    response_key  INTEGER NOT NULL REFERENCES fact_response(response_key),
    devtype_key   INTEGER NOT NULL REFERENCES dim_devtype(devtype_key),
    PRIMARY KEY (response_key, devtype_key)
) WITHOUT ROWID;

-- ---------------- INDEXES ----------------
CREATE INDEX ix_fact_country    ON fact_response(country_key);
CREATE INDEX ix_fact_education  ON fact_response(education_key);
CREATE INDEX ix_fact_work       ON fact_response(work_key);
CREATE INDEX ix_fact_experience ON fact_response(experience_key);
CREATE INDEX ix_fact_demo       ON fact_response(demographic_key);
CREATE INDEX ix_btech_tech      ON bridge_response_technology(technology_key, usage_type);
CREATE INDEX ix_bdev_dev        ON bridge_response_devtype(devtype_key);
