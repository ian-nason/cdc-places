#!/usr/bin/env python3
"""Parse the CDC PLACES measure-definition pages into measures.json.

Input: the six saved category pages from
https://www.cdc.gov/places/measure-definitions/ (one HTML file per BRFSS
measure category; the ACS-only "non-medical factors" page is out of scope).
Output: a JSON list of {measure_name, category_page, population, definition,
measure_type, time_period, notes} entries keyed by the measure heading text.

The pages are CDC's documented definitions for the December 2025 release;
each measure is an <h2> section whose body carries labelled field headings
(Population, Model-based measure, Measure Type, Time Period of Case
Definition, Summary, Notes, Related Objectives or Recommendations). We keep
Population (eligible population), the Model-based measure text (definition),
Measure Type, Time Period and Notes (comparability caveats); Summary and
Related Objectives are editorial background and are not ingested.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

CATEGORY_PAGES = {
    "disability": "DISABLT",
    "health-outcomes": "HLTHOUT",
    "health-related-social-needs": "SOCLNEED",
    "health-risk-behaviors": "RISKBEH",
    "health-status": "HLTHSTAT",
    "prevention": "PREVENT",
}

SKIP_HEADINGS = {"What to know", "On This Page", "PLACES"}
# labels vary in capitalization across pages ("Model-based measure" vs
# "Model-Based Measure"); matched casefolded
FIELD_LABELS = {
    "population": "Population",
    "model-based measure": "Model-based measure",
    "measure type": "Measure Type",
    "time period of case definition": "Time Period of Case Definition",
    "summary": "Summary",
    "notes": "Notes",
    "related objectives or recommendations": "Related Objectives or Recommendations",
}


def _strip_tags(fragment: str) -> str:
    fragment = re.sub(r"<script.*?</script>", " ", fragment, flags=re.S)
    fragment = re.sub(r"<style.*?</style>", " ", fragment, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", fragment)
    text = html.unescape(text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def parse_page(path: Path, category_id: str) -> list[dict]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    heads = [(m.start(), m.end(), html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip())
             for m in re.finditer(r"<(h2)[^>]*>(.*?)</\1>", raw, flags=re.S)]
    out = []
    for idx, (s, e, title) in enumerate(heads):
        if title in SKIP_HEADINGS:
            continue
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(raw)
        text = _strip_tags(raw[e:end])
        fields: dict[str, str] = {}
        current = None
        buf: list[str] = []
        for ln in text.split("\n"):
            label = FIELD_LABELS.get(ln.casefold())
            if label:
                if current:
                    fields[current] = " ".join(buf).strip()
                current, buf = label, []
            elif current:
                buf.append(ln)
        if current:
            fields[current] = " ".join(buf).strip()
        # the trailing field often swallows the next page chrome; Notes and
        # Related Objectives are last, so cut Notes at known chrome markers
        for k, v in list(fields.items()):
            v = re.split(r"(Sources\s+Print\s+Share|On This Page)", v)[0].strip()
            fields[k] = v
        definition = fields.get("Model-based measure", "")
        # the definition paragraph ends with "Detailed methods are available here ."
        definition = re.sub(r"\s*Detailed methods are available\s*here?\s*\.?\s*$",
                            "", definition).strip()
        out.append({
            "measure_name": title,
            "category_id": category_id,
            "category_page": path.name,
            "population": fields.get("Population", ""),
            "definition": definition,
            "measure_type": fields.get("Measure Type", ""),
            "time_period": fields.get("Time Period of Case Definition", ""),
            "notes": fields.get("Notes", ""),
        })
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pages-dir", type=Path, required=True,
                    help="directory holding md-<category>.html files")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    entries = []
    for page, cat in sorted(CATEGORY_PAGES.items()):
        p = a.pages_dir / f"md-{page}.html"
        if not p.exists():
            print(f"missing page: {p}", file=sys.stderr)
            return 1
        entries.extend(parse_page(p, cat))
    a.out.write_text(json.dumps(entries, indent=1, ensure_ascii=False) + "\n",
                     encoding="utf-8")
    print(f"{len(entries)} measure definitions -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
