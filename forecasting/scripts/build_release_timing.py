"""Validate BLS release dates and tabulate the revised method for 2020–2025.

Run python3 -I forecasting/scripts/build_release_timing.py --output-root .
from the repository root.
"""

import argparse
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[2]
SOURCE = "forecasting/data/release_dates.json"
TABLE = "forecasting/tables/release_timing.md"
TARGETS = range(2020, 2026)


def check_url(url: str) -> None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not (host == "bls.gov" or host.endswith(".bls.gov")):
        raise ValueError(f"Expected a bls.gov URL, got {url!r}")


def parse_date(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"Expected YYYY-MM-DD, got {value!r}")
    return parsed


def release(entry: dict) -> date:
    check_url(entry["url"])
    return parse_date(entry["date"])


def threshold_date(year: int, entry: dict) -> tuple[str, date | None]:
    verb = entry["verb"]
    if year == 2020:
        # The page gives only a month, already spelled out in the verb.
        check_url(entry["url"])
        month = parse_date(entry["date"] + "-01")
        if verb != month.strftime("published in %B %Y"):
            raise ValueError(f"2020 publication month disagrees with {verb!r}")
        return verb, None
    if verb not in ("published", "released", "finalized"):
        raise ValueError(f"Unexpected threshold verb for {year}: {verb!r}")
    day = release(entry)
    return f"{verb} {day}", day


def build_table(doc: dict) -> str:
    parse_date(doc["retrieved"])
    for note in doc["notes"]:
        for url in re.findall(r"https?://[^\s,)]+", note):
            check_url(url)

    rows = {}
    for method, years, lag in (("current_method", range(2020, 2027), 1),
                               ("earlier_method", range(2018, 2020), 0)):
        entries = doc[method]
        if sorted(row["target_year"] for row in entries) != list(years):
            raise ValueError(f"Missing, duplicate or unexpected target years for {method}")
        for row in entries:
            year = row["target_year"]
            ce_year = row["ce_files_year"]
            if type(year) is not int or type(ce_year) is not int or ce_year != year - lag:
                raise ValueError(f"Invalid CE files year for {method} {year}")
            ce = release(row["ce_release"])
            # The 2026 row records only the CE release. Earlier windows
            # have threshold and CE dates but no December CPI dates.
            if year == 2026 and row["thresholds"] is None and row["december_cpi"] is None:
                continue
            label, day = threshold_date(year, row["thresholds"])
            if method == "earlier_method":
                continue
            cpi = release(row["december_cpi"])
            days = "" if day is None else str((day - cpi).days)
            rows[year] = f"| {year} | {cpi} | {ce_year} | {ce} | {label} | {days} |"

    lines = [
        "| Target | December CPI | CE files | CE release | Thresholds | Days |",
        "|-------:|---------------|---------:|---------------|------------------------|------:|",
        *(rows[year] for year in TARGETS),
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    content = build_table(json.loads((REPO / SOURCE).read_bytes()))
    path = args.output_root / TABLE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"wrote {TABLE}")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"Cannot build release timing from {SOURCE}: {exc}") from exc
