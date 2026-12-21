#!/usr/bin/env python3
"""Publish the built cdc_places.duckdb to Nason/cdc-places-database as a
verified exact-identity release (datapond-build >= 0.1.6).

The construction receipt is captured by the build (evidence/build-receipt.json);
publication never manufactures build provenance. Sources and coverage come from
the evidence written by build_database.py.
"""
import json
from pathlib import Path

from datapond_build.publish import load_card_spec, publish_release

HERE = Path(__file__).resolve().parent


def main() -> int:
    spec = load_card_spec(HERE / "card.yaml")
    sources = json.loads((HERE / "evidence/source-manifest.json").read_text(encoding="utf-8"))
    validation = json.loads((HERE / "evidence/validation.json").read_text(encoding="utf-8"))
    build_receipt = json.loads((HERE / "evidence/build-receipt.json").read_text(encoding="utf-8"))
    coverage = {
        "data_date_range": "BRFSS 2022-2023 (December 2025 release)",
        "release_label": "December 2025",
        "geographies": validation["validation"]["states_counties"],
        "ky_pa_split": validation["validation"]["ky_pa_split"],
    }
    result = publish_release(
        HERE / "data/cdc_places.duckdb", spec,
        dictionary_path=HERE / "DICTIONARY.md",
        dataset_id="cdc-places",
        sources=sources,
        coverage=coverage,
        build=build_receipt,
        changelog_path=HERE / "CHANGELOG.md",
        manifest_out=HERE / "evidence/release-manifest.json",
    )
    print(json.dumps({"revision": result.revision,
                      "data_revision": result.data_revision,
                      "urls": result.urls}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
