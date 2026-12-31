"""Score aggregate consumption and price projections of SPM thresholds.

Run python3 -IB forecasting/scripts/build_pce_rule.py --output-root .
from the repository root to refresh the forecasting paper's JSON and tables.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from statistics import mean

REPO = Path(__file__).resolve().parents[2]
PCE = Path("forecasting/data/pce")
CPI = "data/bls_cpi_series.json"
EARLIER = "data/threshold_series.json"
CURRENT = "data/current/ce_replication_2019_2025.json"
PERIODS = ((2005, 2019), (2019, 2025))
TARGETS = range(2006, 2026)
VINTAGES = {year: date(year + 1, 2, 15) for year in TARGETS}
TENURES = {
    "owner_with_mortgage": "Owners with mortgages",
    "owner_without_mortgage": "Owners without mortgages",
    "renter": "Renters",
}
ALL_ITEMS = "CUUR0000SA0"
FRED = {
    ALL_ITEMS: "CPIAUCNS",
    "CUUR0000SAF": "CPIFABNS",
    "CUUR0000SAA": "CPIAPPNS",
    "CUUR0000SAH1": "CUUR0000SAH1",
    "CUUR0000SAH2": "CUUR0000SAH2",
    "CUUR0000SEED": "CUUR0000SEED",
}
WEIGHTS = {
    "CUUR0000SAF": 30, "CUUR0000SAA": 5, "CUUR0000SAH1": 45,
    "CUUR0000SAH2": 12, "CUUR0000SEED": 4,
}
CONSUMPTION_WINDOW_YEARS = 5
PROXY_INCREMENT = 0.001
VARIANT = "pce_composite_chosen_after_scoring"
RULES = {
    "cpi_u": ("CPI-U", "Annual CPI-U ratio"),
    "fcsuti_cpi": ("Composite prices", "Weighted mean of five annual CPI component ratios"),
    "pce": (
        "Aggregate consumption (adapted from Corinth)",
        f"Five-year mean of per-capita PCE with CPI-U growth plus {PROXY_INCREMENT} (primary)",
    ),
    VARIANT: (
        "Aggregate consumption with composite prices (chosen after scoring)",
        "Five-year mean of per-capita PCE with composite prices (chosen after scoring)",
    ),
}


def number(value, label: str, *, signed: bool = False) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or (not signed and value <= 0):
        kind = "finite" if signed else "finite and positive"
        raise ValueError(f"{label} must be {kind}, got {value!r}")
    return value


def read_inputs() -> tuple[dict, dict, dict]:
    inputs = {}

    def read(path):
        raw = (REPO / path).read_bytes()
        inputs[str(path)] = {"sha256": hashlib.sha256(raw).hexdigest()}
        return raw

    # Keep the checked bytes so the calculations use exactly the data we hashed.
    files = {}
    for line in read(PCE / "SHA256SUMS").decode().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})\s+((?:vintages/)?[\w.]+\.csv)", line)
        if not match:
            raise ValueError(f"Invalid SHA-256 entry in {PCE}/SHA256SUMS: {line!r}")
        digest, name = match.groups()
        if name in files:
            raise ValueError(f"Duplicate SHA-256 entry for {name}")
        files[name] = read(PCE / name)
        if inputs[str(PCE / name)]["sha256"] != digest:
            raise ValueError(f"SHA-256 mismatch for {PCE / name} against SHA256SUMS")

    required = {f"{series}.csv" for series in FRED.values()}
    required.update(
        f"vintages/{series}_{vintage.year}.csv"
        for series in ("PCECA", "CNP16OV") for vintage in VINTAGES.values()
    )
    present = {str(path.relative_to(REPO / PCE)) for path in (REPO / PCE).rglob("*.csv")}
    missing = (required | present) - files.keys()
    if missing:
        raise ValueError(f"Missing from {PCE}/SHA256SUMS: {sorted(missing)}")
    # The manifest covers the CSVs only. Record the description alongside them.
    read(PCE / "PROVENANCE.md")
    docs = {name: json.loads(read(name)) for name in (CPI, EARLIER, CURRENT)}
    return files, docs, inputs


def observations(files: dict, name: str, column: str) -> dict:
    rows = csv.reader(io.StringIO(files[name].decode()), strict=True)
    if next(rows, None) != ["observation_date", column]:
        raise ValueError(f"Expected observation_date and {column} in {name}")
    years = {}
    for row in rows:
        if len(row) != 2:
            raise ValueError(f"Expected two columns in {name} at line {rows.line_num}")
        stamp, value = row
        try:
            day = date.fromisoformat(stamp)
        except ValueError as exc:
            raise ValueError(f"Invalid date {stamp!r} in {name}") from exc
        months = years.setdefault(day.year, {})
        if day.day != 1 or (column.startswith("PCECA_") and day.month != 1):
            raise ValueError(f"Unexpected observation date {stamp} in {name}")
        if day.month in months:
            raise ValueError(f"Duplicate observation {stamp} in {name}")
        try:
            months[day.month] = float(value) if value else None
        except ValueError as exc:
            raise ValueError(f"Invalid value {value!r} for {name} {stamp}") from exc
        if value:
            number(months[day.month], f"{name} {stamp}")
    return years


def annual_mean(months: dict, label: str) -> float:
    missing = [m for m in range(1, 13) if months.get(m) is None]
    if missing:
        raise ValueError(f"{label} needs twelve months, missing {missing}")
    return mean(months.values())


def price_growth(files: dict, bls: dict) -> tuple[dict, dict, dict]:
    levels, skipped = {}, {}
    # The denominator for the first target reaches back to 2000.
    years = range(TARGETS.start - CONSUMPTION_WINDOW_YEARS - 1, TARGETS.stop)
    for series, fred in FRED.items():
        monthly = observations(files, f"{fred}.csv", fred)
        annual = bls[series]
        levels[series] = {}
        for year in sorted(set(years).union(map(int, annual))):
            months = monthly.get(year, {})
            label = f"{series} ({fred}) {year}"
            if str(year) not in annual:
                levels[series][year] = annual_mean(months, label)
                continue
            value = number(annual[str(year)], f"{CPI} {label}")
            levels[series][year] = value
            if len(months) < 12 or None in months.values():
                skipped.setdefault(series, []).append(year)
                continue
            # Binary subtraction can put an exact 0.06 difference over the limit.
            average = mean(Decimal(str(m)) for m in months.values())
            if abs(average - Decimal(str(value))) > Decimal("0.06"):
                raise ValueError(f"{label} differs by more than 0.06 index points ({average} vs {value})")

    def ratio(series, year):
        return levels[series][year] / levels[series][year - 1]

    cpi_u, composite = {}, {}
    total_weight = sum(WEIGHTS.values())
    for year in years[1:]:
        cpi_u[year] = ratio(ALL_ITEMS, year)
        composite[year] = math.fsum(w * ratio(s, year) for s, w in WEIGHTS.items()) / total_weight
    return cpi_u, composite, skipped


def per_capita(files: dict, target: int) -> dict:
    vintage = VINTAGES[target]
    pce = f"vintages/PCECA_{vintage.year}.csv"
    population = f"vintages/CNP16OV_{vintage.year}.csv"
    annual = observations(files, pce, f"PCECA_{vintage:%Y%m%d}")
    monthly = observations(files, population, f"CNP16OV_{vintage:%Y%m%d}")
    values = {}
    for year in range(target - CONSUMPTION_WINDOW_YEARS - 1, target):
        amount = annual.get(year, {}).get(1)
        if amount is None:
            raise ValueError(f"Missing PCE for {year} in {pce}")
        people = annual_mean(monthly.get(year, {}), f"{population} {year}")
        values[year] = number(amount * 1_000 / people, f"Per-capita PCE {year} in {pce}")
    return values


def consumption_growth(values: dict, prices: dict, target: int) -> float:
    # Both windows must reflect the same revisions to PCE and population.
    def adjusted_mean(end):
        return mean(
            values[y] * math.prod(prices[k] for k in range(y + 1, end + 1))
            for y in range(end - CONSUMPTION_WINDOW_YEARS, end)
        )

    return adjusted_mean(target) / adjusted_mean(target - 1)


def growth_factors(files: dict, bls: dict) -> tuple[dict, dict]:
    cpi_u, composite, skipped = price_growth(files, bls)
    proxy = {year: factor + PROXY_INCREMENT for year, factor in cpi_u.items()}
    factors = {
        "cpi_u": cpi_u, "fcsuti_cpi": composite, "pce": {}, VARIANT: {},
        "pce_without_increment": {},
    }
    for year in TARGETS:
        values = per_capita(files, year)
        factors["pce"][year] = consumption_growth(values, proxy, year)
        factors["pce_without_increment"][year] = consumption_growth(values, cpi_u, year)
        factors[VARIANT][year] = consumption_growth(values, composite, year)
    return factors, skipped


def thresholds(docs: dict, base: int, end: int) -> dict:
    # BLS reports two different 2019 levels, one for each method.
    if base == 2005:
        segments = docs[EARLIER]["series"]["bls-corrected-2026-07-17"]["segments"]
        source = segments["published_2005_2019"]["years"]
    else:
        source = docs[CURRENT]["results"]
    levels = {}
    for year in range(base, end + 1):
        if str(year) not in source:
            raise ValueError(f"Missing BLS thresholds for {year} in {base}–{end}")
        row = source[str(year)]
        levels[year] = {}
        for tenure in TENURES:
            if base == 2005:
                value = row.get(tenure, {}).get("threshold")
            else:
                value = row.get("published", {}).get(tenure)
            levels[year][tenure] = number(value, f"BLS {base}–{end} {year} {tenure}")
    return levels


def score_period(rule: str, factors: dict, levels: dict, targets: range) -> tuple[dict, list]:
    cells, errors = {}, []
    for year in targets:
        factor = number(factors[rule][year], f"{rule} {year} growth factor")
        cells[str(year)] = {}
        for tenure in TENURES:
            projection = levels[year - 1][tenure] * factor
            error = 100 * (projection / levels[year][tenure] - 1)
            number(error, f"{rule} {year} {tenure} error", signed=True)
            cells[str(year)][tenure] = {"growth_factor": factor, "error_percent": error}
            errors.append(error)
    return cells, errors


def score_rules(docs: dict, factors: dict) -> tuple[dict, dict]:
    rules = {
        rule: {
            "label": label, "specification": spec, "cells": {},
            "periods": {}, "cumulative_growth_percent": {},
        }
        for rule, (label, spec) in RULES.items()
    }
    bls_growth = {tenure: {} for tenure in TENURES}
    for base, end in PERIODS:
        levels = thresholds(docs, base, end)
        span = f"{base}–{end}"
        for tenure in TENURES:
            bls_growth[tenure][span] = 100 * (levels[end][tenure] / levels[base][tenure] - 1)

        targets = range(base + 1, end + 1)
        period = f"{base + 1}–{end}"
        for rule, score in rules.items():
            cells, errors = score_period(rule, factors, levels, targets)
            score["cells"].update(cells)
            score["periods"][period] = {
                "mean_absolute_error_percent": mean(map(abs, errors)),
                "mean_signed_error_percent": mean(errors),
                "largest_absolute_error_percent": max(map(abs, errors)),
            }
            chain = math.prod(factors[rule][year] for year in targets)
            score["cumulative_growth_percent"][span] = 100 * (chain - 1)
        _, errors = score_period("pce_without_increment", factors, levels, targets)
        sensitivity = rules["pce"]["periods"][period]
        sensitivity["mean_absolute_error_without_increment_percent"] = mean(map(abs, errors))
    return rules, bls_growth


def check_errors(rules: dict, evaluation: dict) -> None:
    references = {}
    for row in evaluation["rows"]:
        rule = row["rule"]
        if rule not in ("cpi_u", "fcsuti_cpi"):
            continue
        year = row["target_year"]
        if (rule, year) in references:
            raise ValueError(f"Duplicate projection_evaluation row for {rule} {year}")
        references[rule, year] = row["errors_percent"]

    for rule in ("cpi_u", "fcsuti_cpi"):
        for year in range(2020, 2026):
            for tenure in TENURES:
                label = f"projection_evaluation {rule} {year} {tenure}"
                expected = references.get((rule, year), {}).get(tenure)
                if expected is None:
                    raise ValueError(f"Missing {label}")
                actual = rules[rule]["cells"][str(year)][tenure]["error_percent"]
                if abs(actual - number(expected, label, signed=True)) > 1e-9:
                    raise ValueError(
                        f"{label} differs by more than 1e-9 percentage points ({actual} vs {expected})"
                    )


def percent(value: float, signed: bool = False) -> str:
    text = f"{value:+.2f}%" if signed else f"{value:.2f}%"
    return "0.00%" if text in ("-0.00%", "+0.00%") else text


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|---|" + "---:|" * (len(headers) - 1),
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines) + "\n"


def score_table(rules: dict) -> str:
    headers = ["Rule"]
    for base, end in PERIODS:
        for metric in ("Mean absolute error", "Mean signed error", "Largest absolute error"):
            headers.append(f"{metric}, {base + 1}–{end}")
    rows = []
    for rule in rules.values():
        row = [rule["label"]]
        for period in rule["periods"].values():
            row.extend([
                percent(period["mean_absolute_error_percent"]),
                percent(period["mean_signed_error_percent"], signed=True),
                percent(period["largest_absolute_error_percent"]),
            ])
        rows.append(row)
    return table(headers, rows)


def growth_table(rules: dict, bls_growth: dict) -> str:
    rows = [
        [TENURES[tenure], *map(percent, growth.values())]
        for tenure, growth in bls_growth.items()
    ]
    for rule in rules.values():
        rows.append([rule["label"], *map(percent, rule["cumulative_growth_percent"].values())])
    return table(["BLS tenure or rule", "2005–2019 (earlier series)", "2019–2025 (corrected series)"], rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    files, docs, inputs = read_inputs()
    factors, skipped = growth_factors(files, docs[CPI])
    rules, bls_growth = score_rules(docs, factors)
    check_errors(rules, docs[CURRENT]["projection_evaluation"])
    scores = {
        "inputs": inputs,
        "tenures": TENURES,
        "composite_weights": WEIGHTS,
        "consumption_window_years": CONSUMPTION_WINDOW_YEARS,
        "proxy_increment": PROXY_INCREMENT,
        "vintages": {str(year): vintage.isoformat() for year, vintage in VINTAGES.items()},
        "cpi_cross_check_skipped_years": skipped,
        "rules": rules,
        "bls_cumulative_growth_percent": bls_growth,
    }
    for series, years in skipped.items():
        print(f"Skipped CPI cross-check for {series} in {', '.join(map(str, years))} (incomplete FRED year)")
    outputs = {
        "data/pce_rule_scores_2006_2025.json": json.dumps(scores, indent=2, allow_nan=False) + "\n",
        "tables/pce_rule_scores.md": score_table(rules),
        "tables/cumulative_growth.md": growth_table(rules, bls_growth),
    }
    for name, content in outputs.items():
        path = args.output_root / "forecasting" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"wrote forecasting/{name}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, csv.Error, ArithmeticError) as exc:
        raise SystemExit(f"Cannot build PCE rule scores: {exc}") from exc
