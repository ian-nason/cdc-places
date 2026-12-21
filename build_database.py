#!/usr/bin/env python3
"""Build the CDC PLACES December 2025 release database (county + census tract).

Product: small-area MODEL-BASED estimates of 40 health measures from the CDC
PLACES December 2025 release — county estimates (age-adjusted and crude
prevalence) and census-tract estimates (crude prevalence only; CDC does not
publish age-adjusted tract estimates and none are manufactured here). These
are statistical model outputs (multilevel regression and poststratification
over BRFSS + ACS + census population data), NOT surveys of each county and
NOT individual health records.

Scope decisions (recorded, deliberate):
* In: the county (Socrata swc5-untb) and census-tract (cwsq-ngmh) datasets of
  the December 2025 release, every measure/estimate-type/footnote row.
* Out: place and ZCTA products, older release panels, and the ACS-only
  "non-medical factors" product.
* The Socrata ':@computed_region_*' columns are UI helper columns on the
  hosted views; the bulk CSV exports do not carry them and they are excluded
  (recorded in release_coverage).
* The county export includes one national summary row set (StateAbbr 'US',
  LocationID '59'); it is kept verbatim with geography_type = 'us'.

Sources are metadata-pinned: /api/views/{id}.json rowsUpdatedAt and SODA row
counts were verified immediately before and after each bulk download (see
evidence/source-manifest.json). GATE A refuses to build if the decompressed
export bytes do not match the pinned SHA-256 identities.

Usage:
    python build_database.py \
        --county-gz ../download/places-county-2025.csv.gz \
        --tract-gz ../download/places-tract-2025.csv.gz \
        --definitions evidence/measure-definitions.json \
        --out data/cdc_places.duckdb --validation-out evidence/validation.json
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

RELEASE_ID = "december-2025"
RELEASE_LABEL = "December 2025"
RELEASE_NOTES_URL = "https://www.cdc.gov/places/current-release-notes/index.html"
DEFINITIONS_URL = "https://www.cdc.gov/places/measure-definitions/index.html"
LICENSE_TEXT = ("Public domain (per the data.cdc.gov dataset metadata); cite the "
                "Centers for Disease Control and Prevention, PLACES, December 2025 release")

# Pinned identity of the two bulk CSV exports (decompressed bytes), retrieved
# 2026-12-21 from https://data.cdc.gov/api/v3/views/{id}/export.csv after
# verifying /api/views metadata before and after each download.
EXPORTS = {
    "county-csv": {
        "socrata_id": "swc5-untb",
        "dataset_name": "PLACES: Local Data for Better Health, County Data, 2025 release",
        "geography_type": "county",
        "csv_sha256": "1fdb53e64ad99414977e5acfe828bdb7f4fbf7783dec87a9abb38b0a96efebbb",
        "csv_bytes": 63026528,
        "row_count": 229298,
        "rows_updated_at": 1764844506,
    },
    "tract-csv": {
        "socrata_id": "cwsq-ngmh",
        "dataset_name": "PLACES: Local Data for Better Health, Census Tract Data, 2025 release",
        "geography_type": "tract",
        "csv_sha256": "5d53fa3417c6b5c91318621cf60999f12c10ba13eb772e43af4fb24f032fb650",
        "csv_bytes": 867875962,
        "row_count": 3047284,
        "rows_updated_at": 1765560443,
    },
}

# The December 2025 release facts asserted by the coverage gate (from the CDC
# current-release-notes page, retrieved 2026-12-21):
# 35 measures use 2023 BRFSS and omit Kentucky + Pennsylvania; 5 measures are
# carried over from the 2022 BRFSS and retain those states.
CARRIED_2022_MEASURES = {"COLON_SCREEN", "MAMMOUSE", "SLEEP", "DENTAL", "TEETHLOST"}
EXPECTED_MEASURES = 40

# Page headings on the measure-definition pages that differ from the dataset's
# measure text (both normalized); every other measure matches textually.
DEFINITION_ALIASES = {
    "ACCESS2": "lack of health insurance among adults aged 18-64 years",
    "CHECKUP": "routine checkup within the past year among adults",
    "LONELINESS": "feelings of loneliness among adults",
    "FOODSTAMP": "receipt of food stamps in the past 12 months among adults",
    "SHUTUTILITY": "utility services threat in the past 12 months among adults",
}

ESTIMATE_TYPES = {
    "AgeAdjPrv": "Age-adjusted prevalence",
    "CrdPrv": "Crude prevalence",
}


class BuildError(RuntimeError):
    pass


def norm_measure(text: str) -> str:
    """Normalize measure text for page-heading matching."""
    t = text.replace("\u2265", ">=").replace("\u2264", "<=")
    t = t.replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
    t = re.sub(r"\s+", " ", t).strip().rstrip(".")
    return t.casefold()


def parse_point(wkt: str) -> tuple[float | None, float | None]:
    """Parse 'POINT (lon lat)' as supplied; empty -> (None, None)."""
    if not wkt:
        return None, None
    m = re.fullmatch(r"POINT \((-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)\)", wkt.strip())
    if not m:
        raise BuildError(f"unparseable geolocation: {wkt!r}")
    return float(m.group(1)), float(m.group(2))


def sha256_stream(path: Path, *, decompress: bool) -> tuple[str, int]:
    h = hashlib.sha256()
    n = 0
    opener = gzip.open if decompress else open
    with opener(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def gate_a(args, report: dict) -> None:
    """GATE A: decompressed export bytes match the pinned release identity."""
    failures = []
    for sfid, path in (("county-csv", args.county_gz), ("tract-csv", args.tract_gz)):
        pin = EXPORTS[sfid]
        sha, size = sha256_stream(path, decompress=True)
        ok = sha == pin["csv_sha256"] and size == pin["csv_bytes"]
        report.setdefault("gate_a", {})[sfid] = {
            "file": str(path), "expected_sha256": pin["csv_sha256"], "actual_sha256": sha,
            "expected_bytes": pin["csv_bytes"], "actual_bytes": size, "match": ok}
        if not ok:
            failures.append(sfid)
    if failures:
        raise BuildError(f"GATE A failed - exports do not match the pinned December 2025 "
                         f"retrieval: {failures}")


EXPECTED_HEADERS = {
    "county-csv": ["Year", "StateAbbr", "StateDesc", "LocationName", "DataSource",
                   "Category", "Measure", "Data_Value_Unit", "Data_Value_Type",
                   "Data_Value", "Data_Value_Footnote_Symbol", "Data_Value_Footnote",
                   "Low_Confidence_Limit", "High_Confidence_Limit", "TotalPopulation",
                   "TotalPop18plus", "LocationID", "CategoryID", "MeasureId",
                   "DataValueTypeID", "Short_Question_Text", "Geolocation"],
    "tract-csv": None,  # verified at runtime: county set + CountyFIPS + CountyName
}


def check_headers(con, args, report: dict) -> None:
    for sfid, path in (("county-csv", args.county_gz), ("tract-csv", args.tract_gz)):
        con.execute("SELECT * FROM read_csv(?, header=true, all_varchar=true) LIMIT 0",
                    [str(path)])
        cols = [d[0] for d in con.description]
        report.setdefault("headers", {})[sfid] = cols
        if sfid == "county-csv":
            if cols != EXPECTED_HEADERS["county-csv"]:
                raise BuildError(f"county export header changed: {cols}")
        else:
            expected = set(EXPECTED_HEADERS["county-csv"]) | {"CountyFIPS", "CountyName"}
            if set(cols) != expected:
                raise BuildError(f"tract export header changed: {cols}")
        if any(c.startswith(":@computed_region") for c in cols):
            raise BuildError("computed_region helper columns unexpectedly present")


NUM_RE = r"^\d{1,3}(\.\d{1,2})?$"
POP_RE = r"^\d{1,3}(,\d{3})*$"


def load_raw(con, args) -> None:
    """Stage both exports as typed raw tables (streamed from the .csv.gz)."""
    for sfid, path in (("county-csv", args.county_gz), ("tract-csv", args.tract_gz)):
        extra = ('"CountyFIPS" AS countyfips, "CountyName" AS countyname,'
                 if sfid == "tract-csv" else "NULL AS countyfips, NULL AS countyname,")
        con.execute(f"""
            CREATE TABLE raw_{sfid.replace("-csv", "")} AS
            SELECT "Year" AS year, "StateAbbr" AS stateabbr, "StateDesc" AS statedesc,
                   "LocationName" AS locationname, "DataSource" AS datasource,
                   "Category" AS category, "Measure" AS measure,
                   "Data_Value_Unit" AS data_value_unit,
                   "Data_Value_Type" AS data_value_type,
                   "Data_Value" AS data_value,
                   "Data_Value_Footnote_Symbol" AS footnote_symbol,
                   "Data_Value_Footnote" AS footnote,
                   "Low_Confidence_Limit" AS low_ci, "High_Confidence_Limit" AS high_ci,
                   "TotalPopulation" AS totalpopulation, "TotalPop18plus" AS totalpop18plus,
                   "LocationID" AS locationid, "CategoryID" AS categoryid,
                   "MeasureId" AS measureid, "DataValueTypeID" AS datavaluetypeid,
                   "Short_Question_Text" AS short_question_text,
                   "Geolocation" AS geolocation,
                   {extra} '{sfid}' AS source_file_id
            FROM read_csv(?, header=true, all_varchar=true)
        """, [str(path)])


def validate_raw(con, report: dict) -> None:
    """Fail-fast lexical checks so every cast below is provably lossless."""
    checks = {}
    for t in ("raw_county", "raw_tract"):
        bad = con.execute(f"""
            SELECT
              count(*) FILTER (year NOT SIMILAR TO '\\d{{4}}') AS bad_year,
              count(*) FILTER (data_value IS NOT NULL AND data_value NOT SIMILAR TO '{NUM_RE[1:-1]}') AS bad_value,
              count(*) FILTER (low_ci IS NOT NULL AND low_ci NOT SIMILAR TO '{NUM_RE[1:-1]}') AS bad_low,
              count(*) FILTER (high_ci IS NOT NULL AND high_ci NOT SIMILAR TO '{NUM_RE[1:-1]}') AS bad_high,
              count(*) FILTER (totalpopulation IS NOT NULL AND totalpopulation NOT SIMILAR TO '{POP_RE[1:-1]}') AS bad_pop,
              count(*) FILTER (totalpop18plus IS NOT NULL AND totalpop18plus NOT SIMILAR TO '{POP_RE[1:-1]}') AS bad_pop18,
              count(*) FILTER (data_value_unit IS DISTINCT FROM '%') AS bad_unit,
              count(*) FILTER (datasource IS DISTINCT FROM 'BRFSS') AS bad_source,
              count(*) FILTER (datavaluetypeid NOT IN ('AgeAdjPrv','CrdPrv')) AS bad_type
            FROM {t}
        """).fetchone()
        names = ["bad_year", "bad_value", "bad_low", "bad_high", "bad_pop",
                 "bad_pop18", "bad_unit", "bad_source", "bad_type"]
        checks[t] = dict(zip(names, bad))
        if any(bad):
            raise BuildError(f"{t}: lexical validation failed: {checks[t]}")
    report["lexical"] = checks


def build_estimates(con, report: dict) -> None:
    con.execute(f"""
        CREATE TABLE estimates AS
        WITH unioned AS (
            SELECT *, CASE WHEN stateabbr = 'US' THEN 'us' ELSE 'county' END AS geography_type
            FROM raw_county
            UNION ALL
            SELECT *, 'tract' AS geography_type FROM raw_tract
        )
        SELECT '{RELEASE_ID}' AS release_id,
               geography_type,
               locationid AS location_id,
               measureid AS measure_id,
               datavaluetypeid AS estimate_type_id,
               CAST(year AS SMALLINT) AS observation_year,
               CAST(data_value AS DECIMAL(5,2)) AS value_percent,
               CAST(low_ci AS DECIMAL(5,2)) AS lower_ci_percent,
               CAST(high_ci AS DECIMAL(5,2)) AS upper_ci_percent,
               footnote_symbol AS value_status,
               footnote,
               CAST(replace(totalpopulation, ',', '') AS BIGINT) AS population_total,
               CAST(replace(totalpop18plus, ',', '') AS BIGINT) AS population_adult,
               source_file_id
        FROM unioned
    """)


def build_measures(con, definitions_path: Path, report: dict) -> None:
    defs = json.loads(definitions_path.read_text(encoding="utf-8"))
    by_norm = {}
    for d in defs:
        by_norm[norm_measure(d["measure_name"])] = d
    rows = con.execute("""
        SELECT measureid, any_value(measure), any_value(short_question_text),
               any_value(categoryid), any_value(category), any_value(data_value_unit),
               any_value(datasource), any_value(year),
               count(DISTINCT year)
        FROM (SELECT * FROM raw_county UNION ALL SELECT * FROM raw_tract)
        GROUP BY measureid ORDER BY measureid
    """).fetchall()
    if len(rows) != EXPECTED_MEASURES:
        raise BuildError(f"expected {EXPECTED_MEASURES} measures, found {len(rows)}")
    unmatched = []
    out = []
    for (mid, measure, label, catid, cat, unit, src, year, nyears) in rows:
        if nyears != 1:
            raise BuildError(f"measure {mid} spans multiple observation years")
        key = DEFINITION_ALIASES.get(mid) or norm_measure(measure)
        d = by_norm.get(norm_measure(key) if mid in DEFINITION_ALIASES else key)
        if d is None:
            unmatched.append(mid)
            continue
        carried = mid in CARRIED_2022_MEASURES
        comparability = (
            "Carried over from the previous release: based on 2022 BRFSS data; "
            "Kentucky and Pennsylvania estimates are retained." if carried else
            "Based on 2023 BRFSS data; estimates for Kentucky and Pennsylvania "
            "were not available for this release.")
        if d["notes"]:
            comparability += " Source notes: " + d["notes"]
        out.append([mid, measure, label, catid, cat, unit, src, int(year), carried,
                    d["population"], d["definition"], d["measure_type"],
                    d["time_period"], comparability,
                    f"https://www.cdc.gov/places/measure-definitions/{d['category_page'].replace('md-', '').replace('.html', '')}.html"])
    if unmatched:
        raise BuildError(f"no definition-page match for measures: {unmatched}")
    expected_2022 = {r[0] for r in out if r[7] == 2022}
    if expected_2022 != CARRIED_2022_MEASURES:
        raise BuildError(f"2022 BRFSS measures in data {expected_2022} != release notes "
                         f"{CARRIED_2022_MEASURES}")
    con.execute("""
        CREATE TABLE measures (
            measure_id VARCHAR PRIMARY KEY,
            measure VARCHAR NOT NULL,
            display_label VARCHAR NOT NULL,
            category_id VARCHAR NOT NULL,
            category VARCHAR NOT NULL,
            units VARCHAR NOT NULL,
            data_source VARCHAR NOT NULL,
            observation_year SMALLINT NOT NULL,
            carried_from_2022_brfss BOOLEAN NOT NULL,
            eligible_population VARCHAR,
            definition VARCHAR,
            measure_type VARCHAR,
            case_definition_period VARCHAR,
            comparability_note VARCHAR,
            definition_url VARCHAR
        )""")
    con.executemany("INSERT INTO measures VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
    report["measures"] = {"count": len(out),
                          "carried_2022": sorted(expected_2022),
                          "aliases_used": sorted(DEFINITION_ALIASES)}


def build_geographies(con, report: dict) -> None:
    con.execute("""
        CREATE TABLE geographies AS
        WITH unioned AS (
            SELECT *, CASE WHEN stateabbr = 'US' THEN 'us' ELSE 'county' END AS geography_type
            FROM raw_county
            UNION ALL
            SELECT *, 'tract' AS geography_type FROM raw_tract
        )
        SELECT DISTINCT geography_type, locationid AS location_id,
               locationname AS name, stateabbr AS state_abbr, statedesc AS state_name,
               countyfips AS county_fips, countyname AS county_name,
               geolocation AS geolocation_wkt
        FROM unioned
    """)
    dup = con.execute("""
        SELECT count(*) FROM (
            SELECT geography_type, location_id FROM geographies
            GROUP BY 1, 2 HAVING count(*) > 1)
    """).fetchone()[0]
    if dup:
        raise BuildError(f"{dup} locations with conflicting name/state/point attributes")
    pts = con.execute("SELECT location_id, geolocation_wkt FROM geographies "
                      "WHERE geolocation_wkt IS NOT NULL").fetchall()
    lonlat = {loc: parse_point(w) for loc, w in pts}
    con.execute("ALTER TABLE geographies ADD COLUMN longitude DOUBLE")
    con.execute("ALTER TABLE geographies ADD COLUMN latitude DOUBLE")
    con.executemany("UPDATE geographies SET longitude = ?, latitude = ? "
                    "WHERE location_id = ? AND geography_type = ?",
                    [[lon, lat, loc, gt] for (loc, gt, lon, lat) in
                     ((loc, gt, *lonlat[loc]) for loc, gt in
                      con.execute("SELECT location_id, geography_type FROM geographies "
                                  "WHERE geolocation_wkt IS NOT NULL").fetchall())])
    report["geographies"] = dict(con.execute(
        "SELECT geography_type, count(*) FROM geographies GROUP BY 1").fetchall())


def build_lookups(con) -> None:
    con.execute("""CREATE TABLE estimate_types (
        estimate_type_id VARCHAR PRIMARY KEY, label VARCHAR NOT NULL)""")
    con.executemany("INSERT INTO estimate_types VALUES (?, ?)",
                    sorted(ESTIMATE_TYPES.items()))
    labels = dict(con.execute("""
        SELECT datavaluetypeid, any_value(data_value_type)
        FROM (SELECT datavaluetypeid, data_value_type FROM raw_county
              UNION ALL SELECT datavaluetypeid, data_value_type FROM raw_tract)
        GROUP BY 1""").fetchall())
    if labels != ESTIMATE_TYPES:
        raise BuildError(f"estimate-type labels changed: {labels}")


def build_coverage(con, report: dict) -> None:
    """release_coverage: explicit record of what this release does NOT cover."""
    con.execute("""
        CREATE TABLE release_coverage (
            release_id VARCHAR NOT NULL,
            scope VARCHAR NOT NULL,            -- 'measure' | 'geography' | 'release'
            measure_id VARCHAR,
            geography_type VARCHAR,
            item VARCHAR NOT NULL,
            detail VARCHAR NOT NULL,
            source_url VARCHAR NOT NULL
        )""")
    # per-measure omitted states, computed from the full exports
    state_sets = con.execute("""
        WITH unioned AS (
            SELECT measureid, stateabbr FROM raw_county WHERE stateabbr <> 'US'
            UNION SELECT measureid, stateabbr FROM raw_tract
        ), all_states AS (SELECT DISTINCT stateabbr FROM unioned)
        SELECT m.measureid, list_sort(list(DISTINCT s.stateabbr)) AS missing
        FROM (SELECT DISTINCT measureid FROM unioned) m
        CROSS JOIN all_states s
        LEFT JOIN unioned u ON u.measureid = m.measureid AND u.stateabbr = s.stateabbr
        WHERE u.stateabbr IS NULL
        GROUP BY m.measureid ORDER BY m.measureid
    """).fetchall()
    rows = []
    for mid, missing in state_sets:
        rows.append([RELEASE_ID, "measure", mid, None, "states_not_available",
                     ",".join(missing), RELEASE_NOTES_URL])
    fixed = [
        ["release", None, None, "release_label", RELEASE_LABEL, RELEASE_NOTES_URL],
        ["release", None, None, "brfss_years",
         "35 measures from 2023 BRFSS; 5 measures (COLON_SCREEN, MAMMOUSE, SLEEP, "
         "DENTAL, TEETHLOST) carried over from 2022 BRFSS", RELEASE_NOTES_URL],
        ["release", None, None, "measure_not_included",
         "Cervical cancer screening: not in this release because the BRFSS cervical "
         "cancer screening questions changed", RELEASE_NOTES_URL],
        ["release", None, None, "population_vintage",
         "County-level estimation used Census 2023 county population intercensal "
         "estimates; ACS 2019-2023 data were used for all geographic levels",
         RELEASE_NOTES_URL],
        ["geography", None, "tract", "geography_vintage",
         "2020 Census tract boundaries", RELEASE_NOTES_URL],
        ["geography", None, "county", "geography_vintage",
         "County equivalents include Connecticut's nine planning regions "
         "(since the 2024 release)", RELEASE_NOTES_URL],
        ["geography", None, "county", "national_row",
         "The county export includes a national summary row set (StateAbbr 'US', "
         "LocationID '59'), kept with geography_type 'us'", RELEASE_NOTES_URL],
        ["release", None, None, "excluded_products",
         "Place and ZCTA datasets, older release panels, and the ACS-only "
         "non-medical-factors product are out of scope of this database",
         RELEASE_NOTES_URL],
        ["release", None, None, "excluded_columns",
         "Socrata ':@computed_region_*' UI helper columns exist on the hosted views "
         "only; the bulk exports do not carry them and they are excluded here",
         "https://data.cdc.gov/api/views/swc5-untb.json"],
        ["release", None, "tract", "estimate_types",
         "Census-tract estimates are published as crude prevalence only; CDC does "
         "not publish age-adjusted tract estimates and none are derived here",
         DEFINITIONS_URL],
    ]
    for f in fixed:
        rows.append([RELEASE_ID] + f)
    con.executemany("INSERT INTO release_coverage VALUES (?,?,?,?,?,?,?)", rows)
    report["coverage_rows"] = len(rows)
    report["per_measure_missing_states"] = {m: miss for m, miss in state_sets}


def build_sources(con, args, report: dict) -> None:
    manifest = json.loads(args.source_manifest.read_text(encoding="utf-8"))
    con.execute("""
        CREATE TABLE source_files (
            source_file_id VARCHAR PRIMARY KEY,
            role VARCHAR NOT NULL,          -- 'export' | 'control'
            name VARCHAR NOT NULL,
            url VARCHAR NOT NULL,
            socrata_id VARCHAR,
            sha256 VARCHAR NOT NULL,
            bytes BIGINT NOT NULL,
            gz_sha256 VARCHAR,
            gz_bytes BIGINT,
            rows_updated_at_utc VARCHAR,
            row_count BIGINT,
            retrieved_utc VARCHAR NOT NULL,
            license VARCHAR NOT NULL,
            attribution VARCHAR
        )""")
    for f in manifest["files"]:
        con.execute("INSERT INTO source_files VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            f["source_file_id"], f["role"], f["name"], f["url"], f.get("socrata_id"),
            f["sha256"], f["bytes"], f.get("gz_sha256"), f.get("gz_bytes"),
            f.get("rows_updated_at_utc"), f.get("row_count"), f["retrieved_utc"],
            manifest["license"], manifest["attribution"]])
    report["source_files"] = con.execute("SELECT count(*) FROM source_files").fetchone()[0]


def validate(con, report: dict) -> None:
    """Acceptance checks; every failure stops publication."""
    checks: dict = {}

    def q(sql):
        return con.execute(sql).fetchone()[0]

    # full source-count reconciliation to the export vintage
    cn = q("SELECT count(*) FROM raw_county")
    tn = q("SELECT count(*) FROM raw_tract")
    checks["county_rows"] = cn
    checks["tract_rows"] = tn
    if cn != EXPORTS["county-csv"]["row_count"] or tn != EXPORTS["tract-csv"]["row_count"]:
        raise BuildError(f"row counts {cn}/{tn} do not reconcile to the pinned export "
                         f"vintage {EXPORTS['county-csv']['row_count']}/"
                         f"{EXPORTS['tract-csv']['row_count']}")
    if q("SELECT count(*) FROM estimates") != cn + tn:
        raise BuildError("estimates row count != county + tract")

    # candidate key over the full data
    dups = q("""SELECT count(*) FROM (
        SELECT release_id, geography_type, location_id, measure_id,
               estimate_type_id, observation_year
        FROM estimates GROUP BY ALL HAVING count(*) > 1)""")
    checks["candidate_key_duplicates"] = dups
    if dups:
        raise BuildError(f"{dups} duplicate candidate keys")

    # FIPS widths as strings, leading zeros intact
    bad_fips = q("""SELECT count(*) FROM estimates WHERE
        (geography_type = 'county' AND location_id NOT SIMILAR TO '[0-9]{5}')
        OR (geography_type = 'tract' AND location_id NOT SIMILAR TO '[0-9]{11}')""")
    checks["bad_fips_widths"] = bad_fips
    if bad_fips:
        raise BuildError(f"{bad_fips} rows with malformed FIPS")
    us_rows = q("SELECT count(DISTINCT location_id) FROM estimates WHERE geography_type = 'us'")
    checks["us_location_ids"] = us_rows
    if us_rows != 1:
        raise BuildError("expected exactly one national location_id")

    # value ranges and CI ordering
    bad_rng = q("""SELECT count(*) FROM estimates WHERE
        value_percent < 0 OR value_percent > 100
        OR lower_ci_percent < 0 OR lower_ci_percent > 100
        OR upper_ci_percent < 0 OR upper_ci_percent > 100""")
    checks["values_out_of_0_100"] = bad_rng
    if bad_rng:
        raise BuildError(f"{bad_rng} values outside 0-100")
    bad_ci = q("""SELECT count(*) FROM estimates
        WHERE value_percent IS NOT NULL AND lower_ci_percent IS NOT NULL
          AND upper_ci_percent IS NOT NULL
          AND NOT (lower_ci_percent <= value_percent AND value_percent <= upper_ci_percent)""")
    checks["ci_ordering_violations"] = bad_ci
    if bad_ci:
        raise BuildError(f"{bad_ci} rows violate lower <= estimate <= upper")

    # missing values preserved with reasons
    checks["missing_values"] = q("SELECT count(*) FROM estimates WHERE value_percent IS NULL")
    missing_wo_reason = q("""SELECT count(*) FROM estimates
        WHERE value_percent IS NULL AND footnote IS NULL""")
    checks["missing_without_footnote"] = missing_wo_reason
    if missing_wo_reason:
        raise BuildError(f"{missing_wo_reason} missing values carry no footnote")
    checks["footnotes"] = {s or "": [t, n] for s, t, n in con.execute(
        """SELECT value_status, any_value(footnote), count(*) FROM estimates
           WHERE footnote IS NOT NULL GROUP BY value_status""").fetchall()}

    # COVERAGE CHECK (the named trap): 35 measures on 2023 BRFSS omit KY + PA;
    # the 5 carried 2022 measures retain them.
    split = con.execute("""
        SELECT m.observation_year,
               count(DISTINCT m.measure_id) AS n_measures,
               count(DISTINCT m.measure_id)
                 FILTER (ky_pa.measure_id IS NOT NULL) AS with_ky_pa
        FROM measures m
        LEFT JOIN (SELECT DISTINCT e.measure_id FROM estimates e
                   JOIN geographies g USING (geography_type, location_id)
                   WHERE g.state_abbr IN ('KY','PA')) ky_pa
          ON ky_pa.measure_id = m.measure_id
        GROUP BY 1 ORDER BY 1
    """).fetchall()
    checks["ky_pa_split"] = {int(y): {"measures": n, "with_ky_pa": w} for y, n, w in split}
    expected = {2022: {"measures": 5, "with_ky_pa": 5},
                2023: {"measures": 35, "with_ky_pa": 0}}
    if checks["ky_pa_split"] != expected:
        raise BuildError(f"KY/PA coverage split {checks['ky_pa_split']} != {expected}")
    checks["ky_pa_rows"] = dict(con.execute("""
        SELECT g.state_abbr, count(*) FROM estimates e
        JOIN geographies g USING (geography_type, location_id)
        WHERE g.state_abbr IN ('KY','PA') GROUP BY 1""").fetchall())

    # estimate types: tract crude-only; county both, symmetric per measure
    tract_types = [r[0] for r in con.execute(
        "SELECT DISTINCT estimate_type_id FROM estimates WHERE geography_type = 'tract'").fetchall()]
    checks["tract_estimate_types"] = tract_types
    if tract_types != ["CrdPrv"]:
        raise BuildError(f"tract estimate types unexpected: {tract_types}")
    asym = q("""SELECT count(*) FROM (
        SELECT measure_id,
               count(*) FILTER (estimate_type_id = 'AgeAdjPrv') AS a,
               count(*) FILTER (estimate_type_id = 'CrdPrv') AS c
        FROM estimates WHERE geography_type IN ('county', 'us')
        GROUP BY 1 HAVING a <> c OR a = 0)""")
    checks["county_type_asymmetries"] = asym
    if asym:
        raise BuildError(f"{asym} county measures missing an estimate type")

    # tract rows carry a county link consistent with the tract FIPS
    bad_link = q("""SELECT count(*) FROM geographies
        WHERE geography_type = 'tract' AND county_fips <> substr(location_id, 1, 5)""")
    checks["tract_county_link_mismatches"] = bad_link
    if bad_link:
        raise BuildError(f"{bad_link} tracts whose CountyFIPS != substr(tract FIPS, 1, 5)")

    # referential integrity
    for sql, name in [
        ("SELECT count(*) FROM estimates e LEFT JOIN measures m USING (measure_id) "
         "WHERE m.measure_id IS NULL", "estimates_without_measure"),
        ("SELECT count(*) FROM estimates e LEFT JOIN geographies g "
         "USING (geography_type, location_id) WHERE g.location_id IS NULL",
         "estimates_without_geography"),
        ("SELECT count(*) FROM estimates e LEFT JOIN source_files s "
         "USING (source_file_id) WHERE s.source_file_id IS NULL",
         "estimates_without_source_file"),
    ]:
        n = q(sql)
        checks[name] = n
        if n:
            raise BuildError(f"{name}: {n}")

    # population consistency is observational (recorded, not gated): the same
    # location-year should carry one population figure
    checks["population_inconsistencies"] = q("""
        SELECT count(*) FROM (
            SELECT geography_type, location_id, observation_year
            FROM estimates GROUP BY ALL
            HAVING count(DISTINCT population_total) > 1
                OR count(DISTINCT population_adult) > 1)""")

    checks["states_counties"] = dict(con.execute("""
        SELECT geography_type, count(DISTINCT location_id) FROM estimates GROUP BY 1
    """).fetchall())
    report["validation"] = checks


TABLE_DESCRIPTIONS = {
    "estimates": "One row per geography x measure x estimate type: model-based prevalence (percent of the eligible population), 95% CI bounds, footnoted suppressions, and the population denominators supplied with the release; county rows carry age-adjusted and crude prevalence, tract rows crude only, geography_type 'us' is the national summary rows of the county export",
    "measures": "The 40 PLACES measures of the December 2025 release: category, display label, CDC definition, eligible population, measure type, case-definition period, BRFSS observation year and comparability notes (5 measures carried from 2022 BRFSS)",
    "geographies": "Counties (incl. Connecticut planning regions), the national summary row, and 2020-vintage census tracts, with state, county link for tracts, and the point coordinates supplied by the source (WKT verbatim plus parsed lon/lat)",
    "estimate_types": "AgeAdjPrv = age-adjusted prevalence, CrdPrv = crude prevalence",
    "release_coverage": "Explicit coverage record: per-measure states not available (incl. the KY/PA 2023-BRFSS omission), excluded products/columns, geography and population vintages",
    "source_files": "Provenance: the two metadata-pinned bulk CSV exports plus the CDC release-notes and measure-definition pages, with URL, SHA-256, bytes, Socrata rowsUpdatedAt, row counts and retrieval UTC",
}


def finalize(con, out: Path) -> dict:
    from datapond_build.metadata import (build_columns_table, ensure_metadata,
                                         export_dictionary, user_tables)
    con.execute("DROP TABLE raw_county")
    con.execute("DROP TABLE raw_tract")
    tbls = user_tables(con)
    ensure_metadata(con, descriptions=TABLE_DESCRIPTIONS, tables=tbls,
                    source_url="https://www.cdc.gov/places/",
                    license=LICENSE_TEXT, replace=True)
    join_hints = {
        "measure_id": "measures.measure_id",
        "estimate_type_id": "estimate_types.estimate_type_id",
        "source_file_id": "source_files.source_file_id",
    }
    build_columns_table(con, join_hints=join_hints, tables=tbls, quiet=True)
    export_dictionary(con, Path(__file__).resolve().parent / "DICTIONARY.md",
                      title="CDC PLACES December 2025 Data Dictionary",
                      tables=tbls, style="registry")
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tbls}
    con.execute("CHECKPOINT")
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--county-gz", type=Path, required=True)
    ap.add_argument("--tract-gz", type=Path, required=True)
    ap.add_argument("--definitions", type=Path, default=Path("evidence/measure-definitions.json"))
    ap.add_argument("--source-manifest", type=Path, default=Path("evidence/source-manifest.json"))
    ap.add_argument("--out", type=Path, default=Path("data/cdc_places.duckdb"))
    ap.add_argument("--validation-out", type=Path, default=None)
    ap.add_argument("--memory-limit", default="3GB")
    ap.add_argument("--threads", type=int, default=2)
    a = ap.parse_args(argv)

    import duckdb
    report: dict = {"release_id": RELEASE_ID, "release_label": RELEASE_LABEL,
                    "release_notes_url": RELEASE_NOTES_URL}
    tmpdir = tempfile.mkdtemp(prefix="cdc-places-duckdb-", dir=str(a.out.parent.resolve()))
    try:
        gate_a(a, report)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        if a.out.exists():
            a.out.unlink()
        con = duckdb.connect(str(a.out))
        con.execute(f"SET memory_limit='{a.memory_limit}'")
        con.execute(f"SET threads={a.threads}")
        con.execute(f"SET temp_directory='{tmpdir}'")
        con.execute("SET preserve_insertion_order=false")
        check_headers(con, a, report)
        load_raw(con, a)
        validate_raw(con, report)
        build_estimates(con, report)
        build_measures(con, a.definitions, report)
        build_geographies(con, report)
        build_lookups(con)
        build_coverage(con, report)
        build_sources(con, a, report)
        validate(con, report)
        report["table_counts"] = finalize(con, a.out)
        con.close()
        report["output"] = str(a.out)
        report["status"] = "ok"
        # construction receipt for publication (datapond-build >= 0.1.6):
        # captured at build time so publishing never manufactures provenance
        from datapond_build.publish import detect_build_provenance
        receipt_path = Path("evidence/build-receipt.json")
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(
            json.dumps(detect_build_provenance(), indent=1) + "\n", encoding="utf-8")
        rc = 0
    except BuildError as e:
        report["status"] = "failed"
        report["error"] = str(e)
        rc = 1
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
    if a.validation_out:
        a.validation_out.parent.mkdir(parents=True, exist_ok=True)
        a.validation_out.write_text(json.dumps(report, indent=1, default=str) + "\n",
                                    encoding="utf-8")
    slim = {k: v for k, v in report.items()
            if k not in ("per_measure_missing_states", "headers")}
    print(json.dumps(slim, indent=1, default=str)[:6000])
    print("BUILD OK ->" if rc == 0 else "BUILD FAILED",
          a.out if rc == 0 else report.get("error", ""))
    return rc


if __name__ == "__main__":
    sys.exit(main())
