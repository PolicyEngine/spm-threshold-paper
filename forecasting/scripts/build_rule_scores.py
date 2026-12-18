"""Score one-year SPM threshold projections against BLS for 2020–2025.

Run python3 -IB forecasting/scripts/build_rule_scores.py --output-root .
from the repository root to refresh the forecasting paper's JSON and tables.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import mean

REPO = Path(__file__).resolve().parents[2]
CURRENT = "data/current/ce_replication_2019_2025.json"
COMPONENTS = "data/inkind/ce_inkind_bls_components_2019_2025.json"
UNCERTAINTY = "data/inkind/ce_replicate_uncertainty_2019_2025.json"
YEARS = range(2019, 2026)
TARGETS = range(2020, 2026)
TENURES = {
    "owner_with_mortgage": "Owners with mortgages",
    "owner_without_mortgage": "Owners without mortgages",
    "renter": "Renters",
}
RULES = {
    "cpi_u": "CPI-U",
    "fcsuti_cpi": "Composite prices",
    "replication_ratio": "Replication growth",
    "blend": "Equal blend",
}
DEFLATORS = {"package": "package composite CPI", "fcsuti": "BLS's published FCSUti index"}
DEFINITIONS = {
    "": "Spending summaries",
    "_bls_definition": "Published definitions",
    "_item_level": "Item-level records",
}
RUNS = {d + suffix: (d, label) for d in DEFLATORS for suffix, label in DEFINITIONS.items()}
REPLICATE_STAGES = {
    "without_in_kind": "Home internet without benefits",
    "with_in_kind": "Home internet with benefits",
}
BASELINE = "without_home_internet"
STAGES = {BASELINE: "Without home internet or benefits", **REPLICATE_STAGES}
MAX_DIFFERENCE_POINTS = 0.01
STANDARD_ERROR_MULTIPLE = 1


def exact(actual, expected, label: str) -> None:
    if len(actual) != len(set(actual)):
        raise ValueError(f"Duplicate entry in {label}")
    missing = set(expected) - set(actual)
    extra = set(actual) - set(expected)
    if missing or extra:
        raise ValueError(f"{label} missing {sorted(missing)}, extra {sorted(extra)}")


def number(value, label: str) -> float:
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number, got {value!r}")
    return value


def close(actual: float, expected: float, label: str, tolerance: float = 1e-9) -> None:
    if abs(number(actual, label) - number(expected, label)) > tolerance:
        raise ValueError(f"{label} differs by more than {tolerance} points ({actual} vs {expected})")


def decode(raw: bytes, name: str) -> dict:
    # The default decoder silently discards repeated keys and accepts NaN,
    # Infinity and overflowing exponents, any of which could hide a bad cell.
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate key {key} in {name}")
            result[key] = value
        return result

    def finite(token):
        return number(float(token), name)

    return json.loads(raw, object_pairs_hook=unique, parse_constant=finite, parse_float=finite)


def read_inputs() -> tuple[dict, dict]:
    docs, inputs = {}, {}
    for directory, receipts in (("data/current", [CURRENT]), ("data/inkind", [COMPONENTS, UNCERTAINTY])):
        manifest = f"{directory}/SHA256SUMS"
        raw = (REPO / manifest).read_bytes()
        inputs[manifest] = {"sha256": hashlib.sha256(raw).hexdigest()}
        hashes = {}
        for line in raw.decode().splitlines():
            fields = line.split()
            if len(fields) != 2:
                raise ValueError(f"Invalid SHA-256 entry in {manifest}")
            digest, name = fields
            if name in hashes or not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError(f"Invalid or duplicate SHA-256 in {manifest} for {name}")
            hashes[name] = digest

        provenance = f"{directory}/provenance.json"
        for name in [provenance, *receipts]:
            raw = (REPO / name).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if hashes.get(name) != digest:
                raise ValueError(f"SHA-256 mismatch for {name} against {manifest}")
            inputs[name] = {"sha256": digest}
            docs[name] = decode(raw, name)

        for name in receipts:
            source = docs[provenance]
            if name != CURRENT:
                source = source["artifacts"][name]
            commit = source["calculator_commit"]
            if not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit):
                raise ValueError(f"Invalid calculator_commit for {name} in {provenance}")
            inputs[name]["calculator_commit"] = commit
    return docs, inputs


def summarize(cells: dict) -> dict:
    errors = [cell["error_percent"] for year in cells.values() for cell in year.values()]
    return {
        "cells": cells,
        "mean_absolute_error_percent": mean(map(abs, errors)),
        "mean_absolute_error_2020_2024_percent": mean(
            abs(cell["error_percent"]) for y in range(2020, 2025) for cell in cells[str(y)].values()
        ),
        "mean_signed_error_percent": mean(errors),
        "largest_absolute_error_percent": max(map(abs, errors)),
        "below_bls": sum(error < 0 for error in errors),
    }


def rule_scores(evaluation: dict) -> dict:
    rows = {}
    for row in evaluation["rows"]:
        key = row["rule"], row["target_year"]
        if key in rows:
            raise ValueError(f"Duplicate projection rule and year {key}")
        rows[key] = row
    exact(rows, [(rule, y) for rule in RULES for y in TARGETS], "Projection rule and year")
    summary = evaluation["summary_2020_2025"]
    exact(summary, RULES, "Projection summary rules")

    scores = {}
    for rule, label in RULES.items():
        cells, annual = {}, {}
        for year in TARGETS:
            row = rows[rule, year]
            projection = row["projection"]
            if projection["target_year"] != year or projection["base_year"] != year - 1:
                raise ValueError(f"Unexpected projection years for {rule} {year}")
            for field in ("thresholds", "growth_factors"):
                exact(projection[field], TENURES, f"{rule} {year} {field} tenures")
            errors = row["errors_percent"]
            exact(errors, TENURES, f"{rule} {year} tenures")
            cells[str(year)] = {
                t: {"error_percent": number(errors[t], f"{rule} {year} {t}")} for t in TENURES
            }
            annual[str(year)] = row["mean_absolute_error_percent"]
            close(mean(map(abs, errors.values())), annual[str(year)], f"{rule} {year} mean")
        score = summarize(cells)
        close(score["mean_absolute_error_percent"], summary[rule], f"{rule} summary")
        score["mean_absolute_error_percent"] = summary[rule]
        scores[rule] = {"label": label, "annual_mean_absolute_error_percent": annual, **score}
    return scores


def check_run(run: str, components: dict, uncertainty: dict) -> None:
    deflator = components.get("deflator")
    recorded = uncertainty.get("deflator")
    if deflator != RUNS[run][0] or recorded != DEFLATORS[deflator]:
        raise ValueError(f"Unexpected deflator for {run} ({deflator!r}, {recorded!r})")
    for name, receipt in (("components", components), ("uncertainty", uncertainty)):
        exact(receipt["years"], list(map(str, YEARS)), f"{run} {name} years")
    for year, entry in components["years"].items():
        label = f"{run} {year} components"
        metadata = {
            "home_internet", "largest_relative_difference_from_receipt",
            "level_gap_percent_of_bls", "shelter_excess_dollars",
        }
        exact(set(entry) - metadata, STAGES, f"{label} stages")
        for stage in STAGES:
            for field in ("gap_percent", "thresholds"):
                exact(entry[stage][field], TENURES, f"{label} {stage} {field} tenures")
        implicates = entry["with_in_kind"]["thresholds_by_implicate"]
        if len(implicates) != 5:
            raise ValueError(f"{label} expected five implicates")
        for draw in implicates:
            exact(draw, TENURES, f"{label} implicate tenures")

        levels = uncertainty["years"][year]
        metadata = {"amounts", "bls", "in_kind_lift_percent", "ratio_to_bls_standard_error", "replicates"}
        exact(set(levels) - metadata, REPLICATE_STAGES, f"{run} {year} uncertainty stages")
        draws = levels["replicates"]
        exact(set(draws) - {"amounts", "imputed_terms"}, REPLICATE_STAGES, f"{run} {year} replicate stages")
        for stage in REPLICATE_STAGES:
            exact(levels[stage], TENURES, f"{run} {year} uncertainty {stage} tenures")
            exact(draws[stage], TENURES, f"{run} {year} replicate {stage} tenures")

    # The receipt also reports a three-year change, which would double count 2022–2025.
    periods = [f"{y-1}-{y}" for y in TARGETS] + ["2022-2025"]
    exact(uncertainty["growth"], periods, f"{run} growth years")
    for period, growth in uncertainty["growth"].items():
        fields = ["bls_growth", "stage_change_points", *REPLICATE_STAGES]
        if period == "2022-2025":
            fields.append("growth_without_imputed_terms")
        exact(growth, fields, f"{run} {period} growth stages")
        for stage in ("bls_growth", "stage_change_points", *REPLICATE_STAGES):
            exact(growth[stage], TENURES, f"{run} {period} {stage} tenures")


def gap_error(years: dict, year: int, stage: str, tenure: str) -> float:
    def ratio(y):
        gap = years[str(y)][stage]["gap_percent"][tenure]
        factor = 1 + number(gap, f"{stage} {y} {tenure} gap") / 100
        if factor <= 0:
            raise ValueError(f"Invalid gap for {stage} {y} {tenure}")
        return factor

    return 100 * (ratio(year) / ratio(year - 1) - 1)


def implicate_growth(years: dict, year: int, tenure: str) -> tuple[float, float]:
    def thresholds(y):
        draws = years[str(y)]["with_in_kind"]["thresholds_by_implicate"]
        values = [number(draw[tenure], f"{y} {tenure} implicate threshold") for draw in draws]
        if min(values) <= 0:
            raise ValueError(f"Nonpositive implicate threshold for {y} {tenure}")
        return values

    old, new = thresholds(year - 1), thresholds(year)
    mean_growth = mean(100 * (end / start - 1) for start, end in zip(old, new))
    growth_of_means = 100 * (mean(new) / mean(old) - 1)
    return mean_growth, growth_of_means


def growth_cell(years: dict, growth: dict, run: str, stage: str, year: int, tenure: str) -> dict:
    label = f"{run} {stage} {year} {tenure}"
    error = gap_error(years, year, stage, tenure)
    bls = number(growth["bls_growth"][tenure], f"{label} BLS growth")
    factor = 1 + bls / 100
    if factor <= 0:
        raise ValueError(f"Invalid BLS growth for {label}")
    if stage == BASELINE:
        # Only the component receipt has this stage. Check the gap-based
        # error against threshold growth, leaving sampling measures null.
        old, new = (
            number(years[str(y)][stage]["thresholds"][tenure], f"{label} threshold {y}")
            for y in (year - 1, year)
        )
        if min(old, new) <= 0:
            raise ValueError(f"Nonpositive threshold for {label}")
        estimate = 100 * (new / old - 1)
        se = None
    else:
        record = growth[stage][tenure]
        estimate = number(record["estimate"], f"{label} growth")
        se = number(record["standard_error"], f"{label} growth standard error")
        if se < 0:
            raise ValueError(f"Invalid standard error for {label}")
    from_growth = (estimate - bls) / factor
    if stage == BASELINE:
        close(error, from_growth, f"{label} growth error")
    else:
        close(error, from_growth, f"{label} growth error", MAX_DIFFERENCE_POINTS)

    # The gaps use a ratio of mean thresholds, while the replicate estimate
    # averages five paired growth ratios. Within the 0.01 point cap, allow
    # only the signed difference implied by those two definitions, plus
    # roundoff. The BLS factor converts growth points to projection errors.
    if stage == "with_in_kind":
        separate, combined = implicate_growth(years, year, tenure)
        close(estimate, separate, f"{label} mean growth")
        close(record["from_mean_thresholds"], combined, f"{label} growth from mean thresholds")
        close(error - from_growth, (combined - separate) / factor, f"{label} implicate difference")

    # BLS growth is fixed. Converting a growth difference to a relative
    # threshold error scales its standard error by the same factor.
    return {
        "error_percent": error,
        "growth_percent": estimate,
        "bls_growth_percent": bls,
        "error_from_growth_percent": from_growth,
        "growth_standard_error_points": se,
        "error_standard_error_percent": None if se is None else se / factor,
        "within_one_standard_error": None if se is None else abs(error) <= STANDARD_ERROR_MULTIPLE * se / factor,
    }


def growth_scores(components: dict, uncertainty: dict, reference: dict) -> dict:
    exact(components["runs"], RUNS, "Component runs")
    exact(uncertainty["runs"], RUNS, "Uncertainty runs")
    exact(uncertainty["targets"], YEARS, "Uncertainty target years")
    runs = {}
    for run, (_, label) in RUNS.items():
        component = components["runs"][run]
        replicate = uncertainty["runs"][run]
        check_run(run, component, replicate)
        years = component["years"]
        if run == "package":
            for y in TARGETS:
                for t in TENURES:
                    close(gap_error(years, y, BASELINE, t), reference[str(y)][t]["error_percent"],
                          f"package {BASELINE} vs replication_ratio {y} {t}")
        stages = {}
        for stage in STAGES:
            cells = {}
            for y in TARGETS:
                growth = replicate["growth"][f"{y-1}-{y}"]
                cells[str(y)] = {t: growth_cell(years, growth, run, stage, y, t) for t in TENURES}
            entries = [cell for row in cells.values() for cell in row.values()]
            standard_errors = [cell["growth_standard_error_points"] for cell in entries]
            stages[stage] = {
                **summarize(cells),
                "growth_standard_error_range_points": (
                    None if stage == BASELINE else [min(standard_errors), max(standard_errors)]
                ),
                "within_one_standard_error": (
                    None if stage == BASELINE else sum(c["within_one_standard_error"] for c in entries)
                ),
                "max_difference_points": max(
                    abs(c["error_percent"] - c["error_from_growth_percent"]) for c in entries
                ),
            }
        runs[run] = {
            "label": label,
            "deflator": component["deflator"],
            "feasible": component["deflator"] == "package",
            "stages": stages,
        }
    return runs


ERROR_HEADERS = ["Mean absolute error", "Mean signed error", "Largest absolute error"]


def error_columns(score: dict) -> list[str]:
    signed = f"{score['mean_signed_error_percent']:+.2f}%"
    return [
        f"{score['mean_absolute_error_percent']:.2f}%",
        "0.00%" if signed in ("-0.00%", "+0.00%") else signed,
        f"{score['largest_absolute_error_percent']:.2f}%",
    ]


def table(headers: list[str], rows: list[list[str]], labels: int) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "---|" * labels + "---:|" * (len(headers) - labels),
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines) + "\n"


def rule_table(rules: dict) -> str:
    rows = []
    for score in rules.values():
        annual = score["annual_mean_absolute_error_percent"]
        rows.append([
            score["label"], *(f"{annual[str(y)]:.2f}%" for y in TARGETS),
            *error_columns(score), str(score["below_bls"]),
        ])
    return table(["Rule", *map(str, TARGETS), *ERROR_HEADERS, "Below BLS (of 18)"], rows, 1)


def growth_table(runs: dict, feasible: bool) -> str:
    rows = []
    for run in runs.values():
        if run["feasible"] != feasible:
            continue
        for stage, score in run["stages"].items():
            se_range = score["growth_standard_error_range_points"]
            within = score["within_one_standard_error"]
            rows.append([
                run["label"], STAGES[stage], *error_columns(score),
                "—" if se_range is None else f"{se_range[0]:.2f}–{se_range[1]:.2f}",
                "—" if within is None else str(within),
            ])
    header = "Run (own CPI weights)" if feasible else "Run (BLS FCSUti index)"
    return table([
        header, "Stage", *ERROR_HEADERS, "Growth SE range (percentage points)", "Within one SE (of 18)",
    ], rows, 2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    docs, inputs = read_inputs()
    rules = rule_scores(docs[CURRENT]["projection_evaluation"])
    runs = growth_scores(docs[COMPONENTS], docs[UNCERTAINTY], rules["replication_ratio"]["cells"])
    scores = {
        "inputs": inputs,
        "tenures": TENURES,
        "rules": rules,
        "growth_check_tolerance_points": MAX_DIFFERENCE_POINTS,
        "standard_error_multiple": STANDARD_ERROR_MULTIPLE,
        "runs": runs,
    }
    for stage in STAGES:
        maximum = max(run["stages"][stage]["max_difference_points"] for run in runs.values())
        print(f"Maximum growth error difference for {stage} is {maximum:.10g} percentage points")

    outputs = {
        "data/rule_scores_2020_2025.json": json.dumps(scores, indent=2, allow_nan=False) + "\n",
        "tables/rule_scores.md": rule_table(rules),
        "tables/growth_rule_runs.md": growth_table(runs, True),
        "tables/growth_rule_after_the_fact.md": growth_table(runs, False),
    }
    for name, content in outputs.items():
        path = args.output_root / "forecasting" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"wrote forecasting/{name}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, ZeroDivisionError) as exc:
        raise SystemExit(f"Cannot build rule scores: {exc}") from exc
