-- =====================================================================
-- DevScope  OLAP queries  (ROLL-UP, DRILL-DOWN, SLICE, DICE, PIVOT, CUBE)
-- Each block starts with "-- name: <id>".  :cap = salary outlier cap (95th percentile (same cap as the DevScope regression page),
-- computed by olap_analysis.py).  Salary measures only use rows with 0 < comp <= :cap.
-- SQLite has no ROLLUP/CUBE keyword, so they are written with UNION ALL.
-- =====================================================================

-- name: q1_rollup_continent_country
-- ROLL-UP : Country  ->  Continent  ->  Grand total   (average salary + respondents)
SELECT continent, country, respondents, ROUND(avg_comp,0) AS avg_comp_usd FROM (
    SELECT c.continent, c.country, COUNT(*) respondents,
           AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END) avg_comp
    FROM fact_response f JOIN dim_country c USING(country_key)
    GROUP BY c.continent, c.country
    UNION ALL
    SELECT c.continent, '** ALL COUNTRIES **', COUNT(*),
           AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END)
    FROM fact_response f JOIN dim_country c USING(country_key)
    GROUP BY c.continent
    UNION ALL
    SELECT '** ALL CONTINENTS **', '** ALL COUNTRIES **', COUNT(*),
           AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END)
    FROM fact_response f
)
WHERE respondents >= 200 OR country LIKE '**%'
ORDER BY continent, (country LIKE '**%') DESC, respondents DESC;

-- name: q2_drilldown_level1_continent
-- DRILL-DOWN step 1 : continent level
SELECT c.continent, COUNT(*) respondents,
       ROUND(AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END),0) avg_comp_usd
FROM fact_response f JOIN dim_country c USING(country_key)
GROUP BY c.continent ORDER BY respondents DESC;

-- name: q2_drilldown_level2_country_in_europe
-- DRILL-DOWN step 2 : continent -> country (Europe)
SELECT c.country, COUNT(*) respondents,
       ROUND(AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END),0) avg_comp_usd
FROM fact_response f JOIN dim_country c USING(country_key)
WHERE c.continent = 'Europe'
GROUP BY c.country HAVING respondents >= 200 ORDER BY respondents DESC;

-- name: q2_drilldown_level3_experience_in_germany
-- DRILL-DOWN step 3 : country -> experience band (Germany)
SELECT x.pro_years_band, COUNT(*) respondents,
       ROUND(AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END),0) avg_comp_usd
FROM fact_response f
JOIN dim_country c USING(country_key) JOIN dim_experience x USING(experience_key)
WHERE c.country = 'Germany'
GROUP BY x.pro_years_band, x.sort_order ORDER BY x.sort_order;

-- name: q3_slice_india_education
-- SLICE : fix ONE dimension member (Country = India) and look at Education
SELECT e.education_group, e.education_level, COUNT(*) respondents,
       ROUND(AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END),0) avg_comp_usd
FROM fact_response f
JOIN dim_country c USING(country_key) JOIN dim_education e USING(education_key)
WHERE c.country = 'India'
GROUP BY e.education_group, e.education_level ORDER BY respondents DESC;

-- name: q4_dice_eu_na_degree_holders
-- DICE : restrict SEVERAL dimensions (continent IN (...) AND education_group IN (...) AND known remote status)
SELECT c.continent, e.education_group, w.remote_work, COUNT(*) respondents,
       ROUND(AVG(CASE WHEN f.annual_comp_usd > 0 AND f.annual_comp_usd <= :cap THEN f.annual_comp_usd END),0) avg_comp_usd
FROM fact_response f
JOIN dim_country c USING(country_key) JOIN dim_education e USING(education_key) JOIN dim_work w USING(work_key)
WHERE c.continent IN ('Europe','North America')
  AND e.education_group IN ('Undergraduate','Postgraduate')
  AND w.remote_work <> 'Unknown'
GROUP BY c.continent, e.education_group, w.remote_work
ORDER BY c.continent, e.education_group, w.remote_work;

-- name: q5_pivot_experience_by_remote
-- PIVOT : rows = experience band, columns = remote-work mode, value = average salary
SELECT x.pro_years_band,
  ROUND(AVG(CASE WHEN w.remote_work='Fully remote'  AND f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0) AS fully_remote,
  ROUND(AVG(CASE WHEN w.remote_work LIKE 'Hybrid%'  AND f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0) AS hybrid,
  ROUND(AVG(CASE WHEN w.remote_work='Full in-person' AND f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0) AS in_person
FROM fact_response f JOIN dim_experience x USING(experience_key) JOIN dim_work w USING(work_key)
WHERE x.pro_years_band <> 'Unknown'
GROUP BY x.pro_years_band, x.sort_order ORDER BY x.sort_order;

-- name: q6_cube_continent_education
-- CUBE : every grouping combination of (continent, education_group)  -> 4 aggregation levels
SELECT * FROM (
  SELECT c.continent, e.education_group, COUNT(*) respondents,
         ROUND(AVG(CASE WHEN f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0) avg_comp_usd
  FROM fact_response f JOIN dim_country c USING(country_key) JOIN dim_education e USING(education_key)
  GROUP BY c.continent, e.education_group
  UNION ALL
  SELECT c.continent, '(all)', COUNT(*),
         ROUND(AVG(CASE WHEN f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0)
  FROM fact_response f JOIN dim_country c USING(country_key) GROUP BY c.continent
  UNION ALL
  SELECT '(all)', e.education_group, COUNT(*),
         ROUND(AVG(CASE WHEN f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0)
  FROM fact_response f JOIN dim_education e USING(education_key) GROUP BY e.education_group
  UNION ALL
  SELECT '(all)', '(all)', COUNT(*),
         ROUND(AVG(CASE WHEN f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0)
  FROM fact_response f
) ORDER BY continent, education_group;

-- name: q7_top_languages_used_vs_wanted
-- Technology cube through the BRIDGE table : usage vs. learning interest
SELECT t.technology_name AS language,
       SUM(b.usage_type='HaveWorkedWith') AS used_by,
       SUM(b.usage_type='WantToWorkWith') AS wanted_by,
       SUM(b.usage_type='WantToWorkWith') - SUM(b.usage_type='HaveWorkedWith') AS interest_gap
FROM bridge_response_technology b JOIN dim_technology t USING(technology_key)
WHERE t.category = 'Language'
GROUP BY t.technology_name ORDER BY used_by DESC LIMIT 15;

-- name: q8_language_by_continent_share
-- Share of respondents in each continent who have used a language (top 6 languages x continent)
WITH resp AS (SELECT c.continent, COUNT(*) n FROM fact_response f JOIN dim_country c USING(country_key) GROUP BY c.continent),
top_lang AS (SELECT t.technology_key, t.technology_name FROM bridge_response_technology b
             JOIN dim_technology t USING(technology_key)
             WHERE t.category='Language' AND b.usage_type='HaveWorkedWith'
             GROUP BY t.technology_key ORDER BY COUNT(*) DESC LIMIT 6)
SELECT c.continent, tl.technology_name AS language,
       ROUND(100.0 * COUNT(*) / resp.n, 1) AS pct_of_continent
FROM bridge_response_technology b
JOIN top_lang tl USING(technology_key)
JOIN fact_response f USING(response_key)
JOIN dim_country c USING(country_key)
JOIN resp ON resp.continent = c.continent
WHERE b.usage_type = 'HaveWorkedWith' AND c.continent NOT IN ('Unknown','Nomadic / unknown','Other')
GROUP BY c.continent, tl.technology_name ORDER BY c.continent, pct_of_continent DESC;

-- name: q9_devtype_by_salary
-- Developer role (via bridge) : average salary and headcount
SELECT d.devtype, COUNT(DISTINCT f.response_key) respondents,
       ROUND(AVG(CASE WHEN f.annual_comp_usd>0 AND f.annual_comp_usd<=:cap THEN f.annual_comp_usd END),0) avg_comp_usd
FROM bridge_response_devtype b JOIN dim_devtype d USING(devtype_key) JOIN fact_response f USING(response_key)
GROUP BY d.devtype HAVING respondents >= 300 ORDER BY avg_comp_usd DESC LIMIT 15;
