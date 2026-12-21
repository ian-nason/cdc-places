"""Unit tests for the pure helpers of the PLACES build (no data download)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_database as b  # noqa: E402
import parse_measure_definitions as pmd  # noqa: E402


def test_norm_measure_unicode_folding():
    assert (b.norm_measure("All teeth lost among adults aged \u226565 years")
            == "all teeth lost among adults aged >=65 years")
    assert (b.norm_measure("Mammography use among women aged 50\u201374 years")
            == b.norm_measure("Mammography use among women aged 50-74 years"))
    assert b.norm_measure("  Stroke   among adults. ") == "stroke among adults"


def test_parse_point():
    assert b.parse_point("POINT (-91.7196579038053 33.5894113647675)") == \
        (-91.7196579038053, 33.5894113647675)
    assert b.parse_point("") == (None, None)
    with pytest.raises(b.BuildError):
        b.parse_point("POLYGON ((1 2))")


def test_carried_measures_are_the_release_notes_five():
    assert b.CARRIED_2022_MEASURES == {"COLON_SCREEN", "MAMMOUSE", "SLEEP",
                                       "DENTAL", "TEETHLOST"}


def test_definition_aliases_resolve_against_shipped_definitions():
    """Every alias target must exist on the parsed definition pages."""
    defs_path = Path(__file__).resolve().parents[1] / "evidence/measure-definitions.json"
    defs = json.loads(defs_path.read_text(encoding="utf-8"))
    norms = {b.norm_measure(d["measure_name"]) for d in defs}
    for mid, heading in b.DEFINITION_ALIASES.items():
        assert b.norm_measure(heading) in norms, (mid, heading)


def test_field_label_matching_is_case_insensitive():
    assert pmd.FIELD_LABELS["model-based measure"] == "Model-based measure"
    assert "Model-Based Measure".casefold() in pmd.FIELD_LABELS


def test_parse_page_extracts_fields(tmp_path):
    page = tmp_path / "md-prevention.html"
    page.write_text("""
    <h2>What to know</h2><p>intro</p>
    <h2>Cholesterol screening among adults</h2>
    <p>Population</p><p>All Adults</p>
    <p>Model-Based Measure</p><p>A multilevel model. Detailed methods are available
    <a href="#">here</a>.</p>
    <p>Measure Type</p><p>Prevalence (crude and age-adjusted)</p>
    <p>Time Period of Case Definition</p><p>Previous 5 years</p>
    <p>Notes</p><p>Self-reported.</p>
    """, encoding="utf-8")
    out = pmd.parse_page(page, "PREVENT")
    assert len(out) == 1
    e = out[0]
    assert e["measure_name"] == "Cholesterol screening among adults"
    assert e["population"] == "All Adults"
    assert e["definition"] == "A multilevel model."
    assert e["measure_type"] == "Prevalence (crude and age-adjusted)"
    assert e["time_period"] == "Previous 5 years"
    assert e["notes"] == "Self-reported."
