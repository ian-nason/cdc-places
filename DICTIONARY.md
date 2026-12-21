# CDC PLACES December 2025 Data Dictionary

## estimate_types

AgeAdjPrv = age-adjusted prevalence, CrdPrv = crude prevalence

Rows: 2

| Column | Type | Nulls | Example | Join |
|--------|------|-------|---------|------|
| estimate_type_id | VARCHAR | 0.0% | AgeAdjPrv | estimate_types.estimate_type_id |
| label | VARCHAR | 0.0% | Age-adjusted prevalence |  |

## estimates

One row per geography x measure x estimate type: model-based prevalence (percent of the eligible population), 95% CI bounds, footnoted suppressions, and the population denominators supplied with the release; county rows carry age-adjusted and crude prevalence, tract rows crude only, geography_type 'us' is the national summary rows of the county export

Rows: 3,276,582

| Column | Type | Nulls | Example | Join |
|--------|------|-------|---------|------|
| release_id | VARCHAR | 0.0% | december-2025 |  |
| geography_type | VARCHAR | 0.0% | county |  |
| location_id | VARCHAR | 0.0% | 01001 |  |
| measure_id | VARCHAR | 0.0% | ACCESS2 | measures.measure_id |
| estimate_type_id | VARCHAR | 0.0% | AgeAdjPrv | estimate_types.estimate_type_id |
| observation_year | SMALLINT | 0.0% | 2022 |  |
| value_percent | DECIMAL(5,2) | 0.0% | 0.30 |  |
| lower_ci_percent | DECIMAL(5,2) | 0.0% | 0.20 |  |
| upper_ci_percent | DECIMAL(5,2) | 0.0% | 0.30 |  |
| value_status | VARCHAR | 100.0% | # |  |
| footnote | VARCHAR | 100.0% | Estimates suppressed for population less than 50 |  |
| population_total | BIGINT | 0.0% | 1000 |  |
| population_adult | BIGINT | 0.0% | 100 |  |
| source_file_id | VARCHAR | 0.0% | county-csv | source_files.source_file_id |

## geographies

Counties (incl. Connecticut planning regions), the national summary row, and 2020-vintage census tracts, with state, county link for tracts, and the point coordinates supplied by the source (WKT verbatim plus parsed lon/lat)

Rows: 86,667

| Column | Type | Nulls | Example | Join |
|--------|------|-------|---------|------|
| geography_type | VARCHAR | 0.0% | county |  |
| location_id | VARCHAR | 0.0% | 01001 |  |
| name | VARCHAR | 0.0% | 01001020100 |  |
| state_abbr | VARCHAR | 0.0% | AK |  |
| state_name | VARCHAR | 0.0% | Alabama |  |
| county_fips | VARCHAR | 3.6% | 01001 |  |
| county_name | VARCHAR | 3.6% | Abbeville |  |
| geolocation_wkt | VARCHAR | 0.0% | POINT (-100.0021074 45.7855747) |  |
| longitude | DOUBLE | 0.0% | -100.0021074 |  |
| latitude | DOUBLE | 0.0% | 19.0183547 |  |

## measures

The 40 PLACES measures of the December 2025 release: category, display label, CDC definition, eligible population, measure type, case-definition period, BRFSS observation year and comparability notes (5 measures carried from 2022 BRFSS)

Rows: 40

| Column | Type | Nulls | Example | Join |
|--------|------|-------|---------|------|
| measure_id | VARCHAR | 0.0% | ACCESS2 | measures.measure_id |
| measure | VARCHAR | 0.0% | All teeth lost among adults aged >=65 years |  |
| display_label | VARCHAR | 0.0% | All Teeth Lost |  |
| category_id | VARCHAR | 0.0% | DISABLT |  |
| category | VARCHAR | 0.0% | Disability |  |
| units | VARCHAR | 0.0% | % |  |
| data_source | VARCHAR | 0.0% | BRFSS |  |
| observation_year | SMALLINT | 0.0% | 2022 |  |
| carried_from_2022_brfss | BOOLEAN | 0.0% | false |  |
| eligible_population | VARCHAR | 0.0% | Adults aged 18–64 years |  |
| definition | VARCHAR | 0.0% | A multi-level regression and post-stratification approach was applied to BRFS... |  |
| measure_type | VARCHAR | 0.0% | Prevalence (crude and age-adjusted) |  |
| case_definition_period | VARCHAR | 0.0% |  |  |
| comparability_note | VARCHAR | 0.0% | Based on 2023 BRFSS data; estimates for Kentucky and Pennsylvania were not av... |  |
| definition_url | VARCHAR | 0.0% | https://www.cdc.gov/places/measure-definitions/disability.html |  |

## release_coverage

Explicit coverage record: per-measure states not available (incl. the KY/PA 2023-BRFSS omission), excluded products/columns, geography and population vintages

Rows: 45

| Column | Type | Nulls | Example | Join |
|--------|------|-------|---------|------|
| release_id | VARCHAR | 0.0% | december-2025 |  |
| scope | VARCHAR | 0.0% | geography |  |
| measure_id | VARCHAR | 22.2% | ACCESS2 | measures.measure_id |
| geography_type | VARCHAR | 91.1% | county |  |
| item | VARCHAR | 0.0% | brfss_years |  |
| detail | VARCHAR | 0.0% | 2020 Census tract boundaries |  |
| source_url | VARCHAR | 0.0% | https://data.cdc.gov/api/views/swc5-untb.json |  |

## source_files

Provenance: the two metadata-pinned bulk CSV exports plus the CDC release-notes and measure-definition pages, with URL, SHA-256, bytes, Socrata rowsUpdatedAt, row counts and retrieval UTC

Rows: 10

| Column | Type | Nulls | Example | Join |
|--------|------|-------|---------|------|
| source_file_id | VARCHAR | 0.0% | county-csv | source_files.source_file_id |
| role | VARCHAR | 0.0% | control |  |
| name | VARCHAR | 0.0% | PLACES: Local Data for Better Health, Census Tract Data, 2025 release |  |
| url | VARCHAR | 0.0% | https://data.cdc.gov/api/v3/views/cwsq-ngmh/export.csv |  |
| socrata_id | VARCHAR | 80.0% | cwsq-ngmh |  |
| sha256 | VARCHAR | 0.0% | 1b7c32d9ec2b3cb043c3387a13531ca2838f4624065d8762d9822e87d2a1612f |  |
| bytes | BIGINT | 0.0% | 110144 |  |
| gz_sha256 | VARCHAR | 80.0% | 754723cdfcad8413b93a9ba3394b4b6edc5721cc60ead1570b1294f341aac593 |  |
| gz_bytes | BIGINT | 80.0% | 10537678 |  |
| rows_updated_at_utc | VARCHAR | 80.0% | 2025-12-04T10:35:06Z |  |
| row_count | BIGINT | 80.0% | 229298 |  |
| retrieved_utc | VARCHAR | 0.0% | 2026-12-21T03:07:33Z |  |
| license | VARCHAR | 0.0% | Public domain (recorded in the data.cdc.gov dataset metadata for both views) |  |
| attribution | VARCHAR | 0.0% | Centers for Disease Control and Prevention, National Center for Chronic Disea... |  |
