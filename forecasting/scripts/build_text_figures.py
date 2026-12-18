"""Build the threshold and rental assistance figures quoted in the forecast.

Run python3 -I -B forecasting/scripts/build_text_figures.py --output-root .
from the repository root. Sources use repository paths with JSON Pointers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

REPO = Path(__file__).resolve().parents[2]
MANIFEST = "data/inkind/SHA256SUMS"
COMPONENTS = "data/inkind/ce_inkind_bls_components_2019_2025.json"
REPLICATION = "data/inkind/ce_inkind_replication_2019_2025.json"
OUTPUT = "forecasting/data/text_figures.json"
TENURES = ("owner_with_mortgage", "owner_without_mortgage", "renter")
RECENT = ("2024", "2025")
SPAN = ("2022", "2025")
RUNS = ("package", "package_item_level")
SHARED = ("nslp", "wic", "broadband")
BY_TENURE = ("liheap", "rental_assistance")
ANCHOR = 0.82
OTHER = 0.2


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key {key}")
        result[key] = value
    return result


def read_inputs() -> tuple[dict, dict, dict]:
    inputs = {}

    def read(path):
        raw = (REPO / path).read_bytes()
        inputs[path] = {"sha256": hashlib.sha256(raw).hexdigest()}
        return raw

    lines = read(MANIFEST).decode().splitlines()
    hashes = unique((name, digest) for digest, name in map(str.split, lines))

    def receipt(path):
        raw = read(path)
        if hashes.get(path) != inputs[path]["sha256"]:
            raise ValueError(f"SHA-256 mismatch for {path} against {MANIFEST}")
        return json.loads(raw, object_pairs_hook=unique)

    components, replication = receipt(COMPONENTS), receipt(REPLICATION)
    if components["inputs"]["replication_receipt"]["sha256"] != inputs[REPLICATION]["sha256"]:
        raise ValueError("Components and replication receipt hashes disagree")
    return components, replication, inputs


def amount(value, label: str) -> float:
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError(f"Expected finite nonnegative {label}, got {value!r}")
    return value


def check(actual: float, recorded: float, label: str, tolerance: float = 1e-9) -> None:
    if not math.isclose(actual, amount(recorded, label), abs_tol=tolerance, rel_tol=0):
        raise ValueError(f"{label} disagrees with receipt ({actual} vs {recorded})")


def growth(start: float, end: float) -> float:
    if start <= 0 or end <= 0:
        raise ValueError("Nonpositive growth input")
    return 100 * (end / start - 1)


def renter_terms(entry: dict, year: str) -> tuple[float, float]:
    """Hold band membership fixed and allocate each benefit its part of Other."""
    band = entry["band"]
    pooled, renter = band["pooled"], band["by_tenure"]["renter"]
    for key in BY_TENURE:
        weighted = sum(
            amount(band["tenure_mix"][t], t) * amount(band["by_tenure"][t][key], key)
            for t in TENURES
        )
        check(weighted, pooled[key], f"{year} pooled {key}")
    total = sum(amount(pooled[k], k) for k in SHARED + BY_TENURE)
    check(total, entry["imputed_total"], f"{year} pooled benefits")

    # Under other_spread, broadband is shared, and each component carries
    # its own part of the 0.2 multiplier on the pooled band mean.
    shared = sum(pooled[k] for k in SHARED)
    rental = ANCHOR * (renter["rental_assistance"] + OTHER * pooled["rental_assistance"])
    benefits = rental + ANCHOR * (shared + renter["liheap"] + OTHER * (shared + pooled["liheap"]))

    # The shares also reconstruct the full threshold in 2024, when the
    # receipt has no separate total for the benefits' threshold terms.
    shared_spending = sum(pooled[k] for k in ("food", "clothing", "telephone", "internet"))
    spending = shared_spending + renter["shelter"] + renter["utilities"]
    pooled_spending = shared_spending + pooled["shelter"] + pooled["utilities"]
    rebuilt = benefits + ANCHOR * (spending + OTHER * pooled_spending)
    check(rebuilt, entry["published_thresholds"]["renter"], f"{year} renter threshold", 1e-5)
    return benefits, rental


def rental_assistance(components: dict) -> dict:
    years = components["bls"]["years"]
    values = {"bls": {
        y: years[y]["band"]["by_tenure"]["renter"]["rental_assistance"] for y in RECENT
    }}
    for run in RUNS:
        data = components["runs"][run]
        item_level = run == "package_item_level"
        if (data["deflator"] != "package" or data.get("item_level", False) is not item_level
                or data.get("bls_written_definitions", False) is not False):
            raise ValueError(f"Unexpected replication definition or deflator for {run}")
        values[run] = {}
        for year in RECENT:
            stage = data["years"][year]["with_in_kind"]
            draws = stage["rental_assistance_per_renter_by_implicate"]
            if not isinstance(draws, list) or len(draws) != 5:
                raise ValueError(f"Expected five implicates for {run} {year}")
            estimate = mean(amount(value, "rental assistance") for value in draws)
            recorded = stage["band"]["by_tenure"]["renter"]["rental_assistance"]
            check(estimate, recorded, f"{run} {year} mean rental assistance")
            values[run][year] = estimate
    return values


def figures(components: dict, replication: dict) -> dict:
    years = components["bls"]["years"]
    thresholds, benefits, rental = {}, {}, {}
    for year in ("2022", *RECENT):
        thresholds[year] = years[year]["published_thresholds"]
        if set(thresholds[year]) != set(TENURES):
            raise ValueError(f"Unexpected BLS tenures for {year}")
        for tenure in TENURES:
            published = replication["results"][year]["published"][tenure]
            check(thresholds[year][tenure], published, f"BLS threshold {year} {tenure}")
        benefits[year], rental[year] = renter_terms(years[year], year)

    # The receipt gives all five terms together at the two endpoints of
    # 2022–2025. It gives no separate rental term or 2024 aggregate term.
    spread = components["bls"]["growth_2022_2025"]["by_tenure"]["renter"]["other_spread"]
    for year in SPAN:
        check(benefits[year], spread["imputed_term_dollars"][year], f"{year} other_spread terms")

    def renter_growth(exclude):
        return growth(*(thresholds[y]["renter"] - exclude.get(y, 0) for y in RECENT))

    published = renter_growth({})
    without_benefits = renter_growth(benefits)
    without_rental = renter_growth(rental)
    levels = replication["bls_fcsuti_index"]["levels_2013_100"]
    price = amount(levels["2025"], "FCSUti") / amount(levels["2022"], "FCSUti")
    check(price, replication["decompositions"]["2022-2025"]["bls_price_factor"], "FCSUti factor")
    cpi = amount(components["inputs"]["cpi"]["cpi_u_ratio_2022_2025"], "CPI-U ratio")
    share = 100 * (benefits["2025"] - cpi * benefits["2022"]) / (
        thresholds["2025"]["renter"] - cpi * thresholds["2022"]["renter"]
    )
    # The shares reconstruct the published thresholds to within $0.00001.
    check(share, spread["imputed_share_of_growth_beyond_cpi_u_percent"], "share beyond CPI-U", 1e-6)
    # The price rule indexes the full starting threshold, including benefits.
    start, end = SPAN
    captured = {
        t: 100 * (price - cpi) / (thresholds[end][t] / thresholds[start][t] - cpi)
        for t in TENURES
    }
    return {
        "renter_growth_2024_2025": {
            "published_percent": published,
            "without_benefits_percent": without_benefits,
            "without_rental_assistance_percent": without_rental,
            "benefits_points": published - without_benefits,
            "rental_assistance_points": published - without_rental,
        },
        "rental_assistance_per_renter": rental_assistance(components),
        "growth_2022_2025": {
            "cpi_u_percent": growth(1, cpi),
            "fcsuti_percent": growth(1, price),
            "thresholds_percent": {t: growth(*(thresholds[y][t] for y in SPAN)) for t in TENURES},
            "whole_threshold_captured_percent": captured,
            "whole_threshold_left_percent": {t: 100 - captured[t] for t in TENURES},
        },
    }


def sources() -> dict:
    bls = f"{COMPONENTS}#/bls/years"
    published = [f"{bls}/{y}/published_thresholds/renter" for y in RECENT]
    benefits = published + [f"{bls}/{y}/band" for y in RECENT]
    rental = published + [
        f"{bls}/{y}/band/{group}/rental_assistance"
        for y in RECENT for group in ("by_tenure/renter", "pooled")
    ]
    cpi = [f"{COMPONENTS}#/inputs/cpi/cpi_u_ratio_2022_2025"]
    price = [f"{REPLICATION}#/bls_fcsuti_index/levels_2013_100/{y}" for y in SPAN]
    thresholds = {t: [f"{bls}/{y}/published_thresholds/{t}" for y in SPAN] for t in TENURES}
    whole_threshold = {t: cpi + price + thresholds[t] for t in TENURES}
    return {
        "renter_growth_2024_2025": {
            "published_percent": published,
            "without_benefits_percent": benefits,
            "without_rental_assistance_percent": rental,
            "benefits_points": benefits,
            "rental_assistance_points": rental,
        },
        "rental_assistance_per_renter": {
            "bls": {y: [f"{bls}/{y}/band/by_tenure/renter/rental_assistance"] for y in RECENT},
            **{run: {
                y: [f"{COMPONENTS}#/runs/{run}/years/{y}/with_in_kind/rental_assistance_per_renter_by_implicate"]
                for y in RECENT
            } for run in RUNS},
        },
        "growth_2022_2025": {
            "cpi_u_percent": cpi,
            "fcsuti_percent": price,
            "thresholds_percent": thresholds,
            "whole_threshold_captured_percent": whole_threshold,
            "whole_threshold_left_percent": whole_threshold,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    components, replication, inputs = read_inputs()
    result = {
        "inputs": inputs,
        "accounting": {
            "anchor_share": ANCHOR,
            "other_multiplier": OTHER,
            "shared_benefits": SHARED,
            "tenure_benefits": BY_TENURE,
            "rental_assistance_term": f"{ANCHOR} × (renter band mean + {OTHER} × pooled band mean)",
            "definition": f"{COMPONENTS}#/accountings/other_spread",
            "combined_terms_check": (
                f"{COMPONENTS}#/bls/growth_2022_2025/by_tenure/renter/other_spread/imputed_term_dollars"
            ),
        },
        **figures(components, replication),
        "sources": sources(),
    }
    content = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    path = args.output_root / OUTPUT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise SystemExit(f"Cannot build text figures: {exc}") from exc
