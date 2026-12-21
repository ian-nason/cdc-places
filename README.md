# CDC PLACES December 2025 Database

The CDC **PLACES December 2025 release** — county and census-tract model-based
health estimates — as a single queryable DuckDB database (`cdc_places.duckdb`).

| Table | Grain | What it holds |
|---|---|---|
| `estimates` | geography × measure × estimate type | prevalence (% of eligible population), 95% CI, footnoted suppressions, population denominators |
| `measures` | measure | the 40 release measures: category, CDC definition, eligible population, measure type, BRFSS observation year, comparability notes |
| `geographies` | location | counties (incl. CT planning regions), the national summary row, 2020-vintage census tracts; state, county link, source point coordinates |
| `estimate_types` | estimate type | `AgeAdjPrv` = age-adjusted prevalence, `CrdPrv` = crude prevalence |
| `release_coverage` | coverage fact | what this release does **not** cover, per measure and overall |
| `source_files` | source | pinned provenance of the two bulk exports and six definition pages + release notes |

## What these numbers are (and are not)

PLACES values are **small-area model-based estimates**: CDC applies multilevel
regression and poststratification (MRP) to BRFSS survey data, ACS and census
population data to predict prevalence for every county and tract. They are
**not** surveys conducted in each county, not counts, and not individual health
information. Always read an estimate together with its `lower_ci_percent` /
`upper_ci_percent` 95% confidence bounds.

- County rows carry **both** age-adjusted and crude prevalence; census-tract
  rows carry **crude prevalence only** (CDC publishes no age-adjusted tract
  estimates, and none are derived here).
- County and tract estimates are **independently modeled**. Tract values need
  not aggregate to the county value and no such reconciliation is imposed.
- Measures differ in eligible population (all adults, adults 18–64, women
  50–74, adults ≥65 …) and in observation year. They are not same-denominator
  prevalences, and summing them into a composite "health score" is
  statistically meaningless; this database ships no such view.

## Coverage (December 2025 release)

- **40 measures**: 35 based on **2023 BRFSS** — with **no estimates for
  Kentucky or Pennsylvania** (those states could not be included in the 2023
  BRFSS aggregate) — and 5 carried over from **2022 BRFSS** (colorectal cancer
  screening, mammography, short sleep duration, dental visits, all teeth
  lost), which **do** include Kentucky and Pennsylvania. The build hard-fails
  unless this exact 35/5 split holds in the data.
- The seven health-related social-needs measures (`SOCLNEED`) cover fewer
  states; `release_coverage` records the exact missing-state list per measure.
- **Cervical cancer screening is not in this release** (the BRFSS questions
  changed).
- Geography: 2020 Census tract boundaries; county equivalents include
  Connecticut's nine planning regions. County-level estimation used Census
  2023 intercensal population estimates and ACS 2019–2023 data.
- The county export includes a national summary row set (`StateAbbr 'US'`,
  `LocationID '59'`), kept verbatim with `geography_type = 'us'`.
- Out of scope: place and ZCTA products, older release panels, and the
  ACS-only "non-medical factors" product. The Socrata `:@computed_region_*`
  UI helper columns exist only on the hosted views; the bulk exports do not
  carry them and they are excluded (recorded in `release_coverage`).

## Sources and provenance

Two metadata-pinned bulk CSV exports from data.cdc.gov (both public domain per
the recorded dataset metadata):

| Export | Socrata id | Rows | Decompressed SHA-256 |
|---|---|---:|---|
| County, 2025 release | `swc5-untb` | 229,298 | `1fdb53e6…efebbb` |
| Census Tract, 2025 release | `cwsq-ngmh` | 3,047,284 | `5d53fa34…fb650` |

`/api/views/{id}.json` metadata (`rowsUpdatedAt`) and SODA row counts were
verified immediately **before and after** each download and did not change
(`evidence/source-manifest.json` holds the full identities, including the
retained gzip copies). The legacy `rows.csv?accessType=DOWNLOAD` endpoint now
returns 410 Gone; `https://data.cdc.gov/api/v3/views/{id}/export.csv` is the
current bulk export and is what this build pins. Measure definitions,
eligible populations and comparability notes were parsed from the CDC
measure-definition pages (hashed as control sources).

Date concepts are kept separate throughout: the **release label** (December
2025), the **BRFSS observation years** (2022/2023, per measure in
`measures.observation_year`), the **source retrieval** time
(`source_files.retrieved_utc`, 2026-12-21), the **build** time (release
manifest), and any later **revision** (CHANGELOG).

## Validation gates

The build hard-fails unless (see `evidence/validation.json` for the receipt):

- **GATE A** — both decompressed exports match their pinned SHA-256/bytes.
- Row counts reconcile exactly to the pinned export vintage (229,298 +
  3,047,284), and lexical checks prove every cast lossless (values like
  `12.3`, populations with thousands separators, 4-digit years).
- Candidate key `(release, geography_type, location_id, measure_id,
  estimate_type_id, observation_year)` is unique over the full data.
- FIPS stay strings with leading zeros: county `location_id` is 5 chars,
  tract 11; tract `CountyFIPS` equals the first 5 chars of the tract FIPS.
- `0 ≤ value ≤ 100`; `lower ≤ estimate ≤ upper` wherever all three exist;
  every missing value carries its source footnote.
- The KY/PA 35-measure/5-measure coverage split holds exactly; tract rows are
  crude-only; county measures carry both estimate types symmetrically.
- Referential integrity from `estimates` to `measures`, `geographies` and
  `source_files`.

## Build

```bash
# with the pinned exports already downloaded (see evidence/source-manifest.json)
python build_database.py \
  --county-gz download/places-county-2025.csv.gz \
  --tract-gz download/places-tract-2025.csv.gz \
  --out data/cdc_places.duckdb --validation-out evidence/validation.json
```

Requires `duckdb` and
[`datapond-build`](https://github.com/datapond-db/datapond-build) ≥ 0.1.6
(for `_metadata`/`_columns`, `DICTIONARY.md` and verified publication).
`parse_measure_definitions.py` regenerates
`evidence/measure-definitions.json` from the saved CDC pages.

## Checking for a new release

No scheduler is attached. Check manually (monthly is plenty; PLACES posts one
release per year):

```bash
python -m datapond_build.freshness --spec sources.json --md
```

This performs only bounded requests (the Socrata metadata endpoints and page
HEADs). A changed `rowsUpdatedAt` or row count means a new or revised release:
re-pin, rebuild, revalidate — never patch the published file in place.

## Example queries

```sql
ATTACH 'cdc_places.duckdb' AS db;

-- Tract-level crude diabetes prevalence inside one county, with CIs.
-- Model-based small-area estimates: CIs are wide for small tracts, and
-- tract values are modeled independently of the county value.
SELECT g.location_id AS tract, e.value_percent,
       e.lower_ci_percent, e.upper_ci_percent
FROM db.estimates e
JOIN db.geographies g USING (geography_type, location_id)
WHERE e.measure_id = 'DIABETES' AND e.geography_type = 'tract'
  AND g.county_fips = '26163'   -- Wayne County, MI
ORDER BY e.value_percent DESC LIMIT 15;

-- Age-adjusted vs crude county prevalence for one measure
-- (age-adjustment removes age-structure differences between counties;
--  the two are different statistics, not a data discrepancy).
SELECT g.name, g.state_abbr,
       max(e.value_percent) FILTER (e.estimate_type_id = 'AgeAdjPrv') AS age_adjusted,
       max(e.value_percent) FILTER (e.estimate_type_id = 'CrdPrv')    AS crude
FROM db.estimates e
JOIN db.geographies g USING (geography_type, location_id)
WHERE e.measure_id = 'CASTHMA' AND e.geography_type = 'county'
GROUP BY 1, 2 ORDER BY age_adjusted DESC LIMIT 10;

-- What a measure actually means before comparing anything:
SELECT measure_id, measure, eligible_population, observation_year,
       comparability_note
FROM db.measures WHERE measure_id IN ('MAMMOUSE', 'OBESITY');
```

## License and citation

CDC PLACES data are a U.S. government work in the public domain (license
recorded in the data.cdc.gov metadata of both source views, retrieved
2026-12-21). Cite: *Centers for Disease Control and Prevention, National
Center for Chronic Disease Prevention and Health Promotion, Division of
Population Health. PLACES: Local Data for Better Health, December 2025
release.* <https://www.cdc.gov/places/>

## Limitations

- Model-based estimates with model assumptions; CDC advises against using
  PLACES to evaluate local interventions or rank geographies on small
  differences — confidence intervals overlap widely.
- 2023-BRFSS measures omit Kentucky and Pennsylvania entirely; social-needs
  measures omit more states (see `release_coverage`).
- Suppressed/missing estimates are preserved as NULL with the source footnote;
  they are not zeros.
- The December 2025 release supersedes earlier panels and will itself be
  superseded; older release panels are deliberately not stacked into this
  database.
