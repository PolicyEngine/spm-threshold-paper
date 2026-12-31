"""Validated inputs and derived figures for the in-kind benefit section.

``data/inkind/`` holds three receipts from PolicyEngine/spm-calculator, their
provenance record and a checksum manifest:

- ``ce_inkind_replication_2019_2025.json`` replicates 2019-2025 thresholds
  in three stages, under the replication's composite CPI and under BLS's
  FCSUti index: ``without_home_internet``, the out-of-pocket replication in
  ``data/current``; ``without_in_kind``, which adds home internet from the
  CE's MTBI file; and ``with_in_kind``, which adds the calculator's in-kind
  benefit stage to that run. Its schema 2 introduced the first key; before
  it, ``without_in_kind`` named the run without home internet.
- ``ce_inkind_bls_components_2019_2025.json`` recovers BLS's in-band
  component means from its published threshold shares and compares them with
  the replication's, under the CE summary definitions and under the shelter,
  utilities and food restrictions in Garner and Munoz (2021). It records
  each threshold's imputed terms in two accountings of the 0.2 F term BLS
  publishes as its Other share: ``other_spread`` gives each component its
  part of that term, and ``other_separate`` keeps it apart, as BLS's shares
  workbook does. Its schema 3 adds the three stages and, under each
  accounting, our home internet term beside BLS's. Schema 5 also records
  two item-level runs, the one-rule alternatives and a cumulative path.
- ``ce_replicate_uncertainty_2019_2025.json`` reruns all six specifications,
  with home internet, with and without the stage, under each of the CE's 44
  replicate weights and stores every replicate's thresholds, for each
  implicate. It holds no run without home internet.

``load_inkind`` checks the bytes, the provenance, and the receipts' agreement
with each other and with the out-of-pocket replication in ``data/current``.
``inkind_figures`` recomputes every growth rate, gap, share and dollar change
the in-kind tables and prose report from the receipts' thresholds and band
means, and ``uncertainty_figures`` recomputes every standard error the prose
reports from the stored replicate thresholds. Each checks its results against
the values the receipts record and raises ``ValueError`` on any
inconsistency.

Those checks test consistency. A receipt someone edits and reseals, updating
every hash that records it, can keep every relationship they test: reflecting
a year's replicate thresholds around the full-sample estimate leaves each
squared deviation, and so each standard error, unchanged. ``check_receipt_pins``
therefore compares each receipt with the SHA-256 and calculator commit that
``RECEIPT_PINS`` records here, outside ``data/inkind``. Replacing a receipt
takes an edit to ``RECEIPT_PINS``. The module uses the standard library only.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from statistics import mean, stdev, variance

import replication_text

TENURES = ("owner_with_mortgage", "owner_without_mortgage", "renter")
YEARS = tuple(str(year) for year in range(2019, 2026))
REPLICATION = "ce_inkind_replication_2019_2025.json"
COMPONENTS = "ce_inkind_bls_components_2019_2025.json"
UNCERTAINTY = "ce_replicate_uncertainty_2019_2025.json"
PROVENANCE = "provenance.json"
INKIND_FILES = (COMPONENTS, REPLICATION, UNCERTAINTY, PROVENANCE)
CLASSIFICATION = "current_retrospective_research"
# Run name -> (price index, written definitions flag, item-level flag).
# Schema 5 marks the two item-level runs separately.
MAIN_RUN = "fcsuti_item_level"
DEFINITION_RUN = "fcsuti_bls_definition"
RUNS = {
    "package": ("package", False, False),
    "fcsuti": ("fcsuti", False, False),
    "package_bls_definition": ("package", True, False),
    DEFINITION_RUN: ("fcsuti", True, False),
    MAIN_RUN: ("fcsuti", None, True),
    "package_item_level": ("package", None, True),
}
AMOUNTS = ("imputed_total", "rental_assistance_per_renter", "school_lunch")
# Each receipt's schema. Replication schema 2, component schema 3 and
# replicate schema 2 add home internet: ``without_home_internet`` names the
# out-of-pocket run, and ``without_in_kind`` and ``with_in_kind`` both carry
# home internet. Earlier schemas used ``without_in_kind`` for the run without
# it, so an earlier receipt must fail here rather than pass with that meaning.
# Schema 5 adds item-level thresholds and replicate weights for both indexes.
REPLICATION_SCHEMA = 2
COMPONENTS_SCHEMA = 5
UNCERTAINTY_SCHEMA = 5
STAGES = ("without_home_internet", "without_in_kind", "with_in_kind")
# The component receipt's two accountings of the Other share.
ACCOUNTINGS = ("other_spread", "other_separate")
# Home internet as the receipts record it: each unit's spending on CE UCC
# 690114 from the MTBI file, added to FCSUti alone and priced with CPI-U
# series CUUR0000SEEE03.
INTERNET_UCC = 690114
INTERNET_CPI_SERIES = "CUUR0000SEEE03"
# read_internet_costs and expenditures_with_internet at ca4d551 sum MTBI
# costs, annualize the quarter by four and add them to FCSUti alone.
INTERNET_SOURCE = (
    "spm_calculator/ce_internet.py",
    "c0a1a928b708a418cacef585f07c53a5da84b551d6540733251d9c5ca0fc0f73",
)
# bls_band_components, separate_share_errors and apply_bls_paper_definition
# at ca4d551 implement the internet row and vacation-home rules below.
BLS_SHARES_SOURCE = (
    "spm_calculator/ce_bls_shares.py",
    "39727bf2cdd4b9f7690db5901a06c455aa6dbb98abfbd1ec0c8940e25fecc535",
)
# VACATION_FUELS at ca4d551 matches the two UCCs absent from UTILOWN_UCCS
# and UTILRNT_UCCS at the ITEM_RULES fingerprint.
COMPARISON_SOURCE = (
    "scripts/compare_ce_inkind_bls_shares.py",
    "7503345845fafe0eece49fae208af40b81ecd4f28c850444c54abb431fb14603",
)
VACATION_FUELS = ("250913", "250914")
EQUIVALENCE_SOURCE = (
    "spm_calculator/equivalence_scale.py",
    "95c797adca4811b0a2c4202e8471f6cd46fcd259bf46b34da74588ab08b41326",
)
# BLS's threshold for tenure h is s * (C + SU_h + 0.2 F), with F = C + sum_h
# P_h SU_h. School lunch, WIC and broadband enter the shared term C; LIHEAP
# and rental assistance enter SU_h. ``_imputed_terms`` gives each benefit its
# part of 0.2 F, the component receipt's ``other_spread`` accounting, and
# checks the split against that accounting's imputed-term dollars.
ANCHOR_SHARE = 0.82
SHARED_IMPUTED = ("nslp", "wic", "broadband")
SHELTER_UTILITY_IMPUTED = ("liheap", "rental_assistance")
# The paper states this bound for BLS's share identities, in dollars.
BLS_IDENTITY_TOLERANCE_DOLLARS = 1e-5
# Our runs' imputed terms against a rebuild from their band means: the
# receipt averages each implicate's terms, so the two differ by cents, while
# home internet counted among the terms would add more than $100.
OUR_TERMS_TOLERANCE_DOLLARS = 1.0
# The CE's balanced repeated replication: 44 replicate weights, standard BRR
# (Fay's coefficient 0) through 2024 CE data, and the 43 strata as the
# complete-data degrees of freedom. The windows for 2019-2025 end in 2025Q1,
# so every file they read carries standard BRR weights.
REPLICATES = 44
STANDARD_BRR = 0.0
COMPLETE_DATA_DF = 43
UNCERTAINTY_RUNS = tuple(RUNS)
# BLS's published threshold standard errors, as the paper records them.
BLS_SERIES = "bls-corrected-2026-07-17"
BLS_REVISED_SEGMENT = "revised_2019_2024"
# Each receipt's SHA-256 and the spm-calculator commit that holds the same
# bytes. We checked each digest against ``git show <commit>:<calculator
# path>`` in PolicyEngine/spm-calculator when we copied the receipt here.
RECEIPT_PINS = {
    REPLICATION: (
        "ea463f56f96ae5425d31ef5e58ed58d20be8759a5a07f91e811b6fa233c1c7d3",
        "83afa0c97c170026fe42b00ec703298a4447eaa8",
    ),
    COMPONENTS: (
        "e9bd3d30a93612c098dfea926dbf4f0a844378b940c780e2a7f4b072b2e9ec08",
        "ca4d551834fe1ae594a972118cfd5829d5b97c26",
    ),
    UNCERTAINTY: (
        "e51aa7f3a876904ec189057b574dfdfa70f23800a358e6b19539ab29e3fa3457",
        "ca4d551834fe1ae594a972118cfd5829d5b97c26",
    ),
}
# The growth window whose standard errors the section reports.
GROWTH_WINDOW = ("2022", "2025")


def _require(condition: bool, label: str) -> None:
    if not condition:
        raise ValueError(f"inconsistent in-kind artifact: {label}")


def _close(actual: float, expected: float, label: str) -> None:
    # The component receipt rebuilds BLS's thresholds from its share identities,
    # which reproduce the published values within $0.00001, so its growth rates
    # and shares differ from ones computed on the published values by about
    # 1e-8 percentage points. Dollar amounts must agree to 1e-9 relative;
    # percentages and points, which the tables print to 0.01, to 1e-6.
    _require(
        math.isfinite(actual)
        and math.isfinite(expected)
        and math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-6),
        f"{label} ({actual!r} != {expected!r})",
    )


def _growth(start: float, end: float) -> float:
    return 100 * (end / start - 1)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_inkind(data_dir: Path, current_dir: Path) -> dict:
    """Check ``data/inkind`` and return its parsed receipts."""
    manifest: dict[str, str] = {}
    lines = (data_dir / "SHA256SUMS").read_text().splitlines()
    for number, line in enumerate(lines, 1):
        fields = line.split()
        _require(
            len(fields) == 2 and re.fullmatch(r"[0-9a-f]{64}", fields[0]) is not None,
            f"malformed manifest line {number}",
        )
        digest, name = fields
        _require(name not in manifest, f"duplicate manifest entry {name}")
        manifest[name] = digest
    expected = {f"data/inkind/{name}" for name in INKIND_FILES}
    present = {f"data/inkind/{path.name}" for path in data_dir.glob("*.json")}
    _require(
        set(manifest) == expected == present,
        f"manifest coverage: listed {sorted(manifest)}, present {sorted(present)}",
    )
    for name, digest in manifest.items():
        _require(_sha256(data_dir / Path(name).name) == digest, f"hash of {name}")

    replication = json.loads((data_dir / REPLICATION).read_text())
    components = json.loads((data_dir / COMPONENTS).read_text())
    uncertainty = json.loads((data_dir / UNCERTAINTY).read_text())
    provenance = json.loads((data_dir / PROVENANCE).read_text())
    current_bytes = (current_dir / "ce_replication_2019_2025.json").read_bytes()
    current = json.loads(current_bytes)

    _require(
        provenance["classification"]
        == replication["classification"]
        == components["classification"]
        == uncertainty["classification"]
        == CLASSIFICATION,
        "receipts must be retrospective research",
    )
    _require(
        provenance["covered_by_original_timestamp"] is False
        and provenance["frozen_commitments_modified"] is False,
        "in-kind inputs stay outside the frozen forecast commitment",
    )
    _require(
        set(provenance["artifacts"]) == expected - {f"data/inkind/{PROVENANCE}"},
        "provenance covers exactly the three receipts",
    )
    receipts = {REPLICATION: replication, COMPONENTS: components, UNCERTAINTY: uncertainty}
    fingerprints: dict[str, str] = {}
    for name, receipt in receipts.items():
        record = provenance["artifacts"][f"data/inkind/{name}"]
        _require(record["sha256"] == manifest[f"data/inkind/{name}"], f"provenance hash {name}")
        _require(record["code_sha256"] == receipt["code_sha256"], f"code fingerprints {name}")
        _require(record["generated_at_git_head"] == receipt["git_head"], f"git head {name}")
        _require(re.fullmatch(r"[0-9a-f]{40}", record["calculator_commit"]) is not None, f"commit {name}")
        # A source file two receipts both fingerprint must carry one hash, so
        # the receipts come from the same imputation and threshold code.
        for path, digest in receipt["code_sha256"].items():
            _require(fingerprints.setdefault(path, digest) == digest, f"{path} differs across receipts")
    _require(
        components["inputs"]["replication_receipt"]["sha256"]
        == manifest[f"data/inkind/{REPLICATION}"],
        "component receipt derives from the recorded replication receipt",
    )
    archived = replication["archived_receipt_check"]
    _require(
        archived["sha256"] == hashlib.sha256(current_bytes).hexdigest()
        and archived["out_of_pocket_thresholds_identical"] is True
        and archived["zero_in_kind_thresholds_identical"] is True,
        "out-of-pocket run reproduces data/current's replication artifact",
    )
    _require(
        replication.get("schema_version") == REPLICATION_SCHEMA
        and all(set(STAGES) <= set(replication["results"][year]) for year in YEARS),
        f"replication receipt schema {REPLICATION_SCHEMA} with its three stages",
    )
    # Every receipt prices home internet with the same pinned CPI input,
    # and every replication year reads it from UCC 690114 into FCSUti.
    internet = replication["home_internet"]
    internet_cpi = {
        "path": internet["cpi_input"]["path"],
        "series_id": internet["cpi_series"],
        "sha256": internet["cpi_input"]["sha256"],
    }
    _require(
        internet["ucc"] == INTERNET_UCC
        and internet["cpi_series"] == INTERNET_CPI_SERIES
        and components["inputs"]["internet_cpi"] == internet_cpi
        and all(
            replication["results"][year]["home_internet"]["ucc"] == INTERNET_UCC
            and replication["results"][year]["home_internet"]["cpi_series"] == INTERNET_CPI_SERIES
            and replication["results"][year]["home_internet"]["enters"] == "fcsuti"
            for year in YEARS
        ),
        f"home internet from UCC {INTERNET_UCC}, priced with {INTERNET_CPI_SERIES}, in FCSUti",
    )
    _require(
        components.get("schema_version") == COMPONENTS_SCHEMA
        and tuple(sorted(components.get("accountings", ()))) == tuple(sorted(ACCOUNTINGS)),
        f"component receipt schema {COMPONENTS_SCHEMA} with both accountings of the Other share",
    )
    growth_rows = [components["bls"]["growth_2022_2025"]["by_tenure"]] + [
        components["runs"][run]["growth_2022_2025"]["by_tenure"] for run in RUNS
    ]
    level_rows = [
        components["runs"][run]["years"][year]["level_gap_percent_of_bls"]
        for run in RUNS
        for year in YEARS
    ]
    _require(
        all(set(ACCOUNTINGS) <= set(rows.get(tenure, ())) for rows in growth_rows for tenure in TENURES)
        and all(set(ACCOUNTINGS) <= set(gaps) for gaps in level_rows)
        and all(set(TENURES) <= set(gaps[accounting]) for gaps in level_rows for accounting in ACCOUNTINGS)
        and all(
            set(STAGES) <= set(components["runs"][run]["years"][year])
            and set(ACCOUNTINGS) <= set(components["runs"][run]["years"][year].get("home_internet", ()))
            for run in RUNS
            for year in YEARS
        ),
        f"component receipt schema {COMPONENTS_SCHEMA} with both accountings of the Other share",
    )
    for run, (deflator, written, item_level) in RUNS.items():
        entry = components["runs"][run]
        _require(
            entry["deflator"] == deflator
            and entry.get("bls_written_definitions") is written
            and entry.get("item_level", False) is item_level,
            f"run settings {run}",
        )

    implicates = replication["in_kind_methodology"]["implicates"]
    for year in YEARS:
        checks = components["bls"]["years"][year]["checks"]
        _require(
            abs(checks["fcsuti_error_dollars"]) < BLS_IDENTITY_TOLERANCE_DOLLARS
            and all(
                abs(error) < BLS_IDENTITY_TOLERANCE_DOLLARS
                for error in checks["threshold_error_dollars"].values()
            ),
            f"BLS's shares reproduce its thresholds and FCSUti within "
            f"${BLS_IDENTITY_TOLERANCE_DOLLARS:.5f} in {year}",
        )
        # The largest gap, across tenures, between each published share and
        # the receipt's Other-separate term over the threshold, in dollars of
        # band mean: the share gap times the threshold, over s.
        largest = max(components["bls"]["years"][year]["published_thresholds"].values())
        _require(
            all(
                abs(error) * largest / ANCHOR_SHARE < BLS_IDENTITY_TOLERANCE_DOLLARS
                for error in checks["other_separate_share_error"].values()
            ),
            f"the Other-separate terms reproduce each share BLS publishes within "
            f"${BLS_IDENTITY_TOLERANCE_DOLLARS:.5f} in {year}",
        )
    for year in YEARS:
        record = replication["results"][year]
        baseline = current["results"][year]["variants"]["exclude_unresolved"]
        published = components["bls"]["years"][year]["published_thresholds"]
        _require(len(record["with_in_kind_by_implicate"]) == implicates, f"implicates {year}")
        for tenure in TENURES:
            label = f"{year} {tenure}"
            # The run without home internet or benefits is the out-of-pocket
            # replication, to the bit.
            _require(
                record["without_home_internet"][tenure] == baseline["thresholds"][tenure],
                f"out-of-pocket threshold {label}",
            )
            _close(record["published"][tenure], current["results"][year]["published"][tenure], f"published {label}")
            _close(published[tenure], record["published"][tenure], f"BLS receipt published {label}")
            _close(
                mean(draw[tenure] for draw in record["with_in_kind_by_implicate"]),
                record["with_in_kind"][tenure],
                f"implicate mean {label}",
            )
            # Each stage's effect, as the receipt records it, follows from
            # the thresholds on either side of it.
            effects = record["stage_effects"]
            _close(
                record["without_in_kind"][tenure] - record["without_home_internet"][tenure],
                effects["home_internet_dollars"][tenure],
                f"home internet stage {label}",
            )
            _close(
                _growth(record["without_home_internet"][tenure], record["without_in_kind"][tenure]),
                effects["home_internet_percent"][tenure],
                f"home internet lift {label}",
            )
            _close(
                record["with_in_kind"][tenure] - record["without_in_kind"][tenure],
                effects["in_kind_dollars"][tenure],
                f"in-kind stage {label}",
            )
            _close(
                _growth(record["without_in_kind"][tenure], record["with_in_kind"][tenure]),
                record["in_kind_lift_percent"][tenure],
                f"in-kind lift {label}",
            )
            _close(effects["in_kind_percent"][tenure], record["in_kind_lift_percent"][tenure], f"in-kind stage lift {label}")
            _close(
                _growth(published[tenure], record["without_home_internet"][tenure]),
                record["gap_percent_without_home_internet"][tenure],
                f"out-of-pocket gap {label}",
            )
            package = components["runs"]["package"]["years"][year]
            _close(package["with_in_kind"]["thresholds"][tenure], record["with_in_kind"][tenure], f"package run with {label}")
            _close(package["without_in_kind"]["thresholds"][tenure], record["without_in_kind"][tenure], f"package run without {label}")
            _close(
                package["without_home_internet"]["thresholds"][tenure],
                record["without_home_internet"][tenure],
                f"package run without home internet {label}",
            )
            fcsuti = components["runs"]["fcsuti"]["years"][year]
            deflated = record["fcsuti_deflated"]
            _close(fcsuti["with_in_kind"]["gap_percent"][tenure], deflated["gap_percent_with"][tenure], f"FCSUti run with {label}")
            _close(fcsuti["without_in_kind"]["gap_percent"][tenure], deflated["gap_percent_without"][tenure], f"FCSUti run without {label}")
            _close(
                fcsuti["without_home_internet"]["thresholds"][tenure],
                deflated["without_home_internet"][tenure],
                f"FCSUti run without home internet {label}",
            )
            _close(
                _growth(deflated["without_home_internet"][tenure], deflated["without_in_kind"][tenure]),
                deflated["home_internet_percent"][tenure],
                f"FCSUti home internet lift {label}",
            )
            for run in RUNS:
                entry = components["runs"][run]["years"][year]
                for stage in STAGES:
                    _close(
                        _growth(published[tenure], entry[stage]["thresholds"][tenure]),
                        entry[stage]["gap_percent"][tenure],
                        f"{run} {stage} gap {label}",
                    )
    _check_uncertainty_receipt(uncertainty, replication, components, manifest)
    _check_item_level(components, replication, uncertainty)
    return {
        "replication": replication,
        "components": components,
        "uncertainty": uncertainty,
        "provenance": provenance,
    }


# ItemSteps, home_class, tag_records and build_detailed_items at ca4d551.
# These are the author's Table 1 rule and treatment pairs. Recheck the
# corresponding defaults and filters before updating either fingerprint.
ITEM_RULES = (
    "spm_calculator/ce_detailed_items.py",
    "9b03f40f5232541dbb248a157d4f94071a478a7dc12d856271727a16b5fef2f9",
    {
        "Clothing": "FMLI's apparel summary",
        "Renters' utilities": "Current residence only",
        "Owners' rent and renter utilities; renters' owned-home items": "Excluded unless coded as the current home",
        "Food prepared on trips (UCC 190904)": "In food at home, at full value from 2024Q2",
        "Rent-free units' utilities coded as a rented vacation property (code 42)": "The unit's own home",
        "Rent-free units' records for a property neither owned nor rented": "The unit's own home",
        "Insurance covering several properties": (
            "First property it names, in the order current home, former home, vacation home, land or business property"
        ),
        "Records whose property reference names no property": "Included",
        "Four housing items with no property code, from 2024Q2 (UCCs 230143, 230144, 270906, 270907)": (
            "Included for every tenure"
        ),
        "Records with more than one reason for exclusion": "Each removed once",
    },
)
# ItemSamplePolicy, load_member_roles and build_item_sample at ca4d551.
SAMPLE_RULES = (
    "spm_calculator/ce_item_sample.py",
    "afeca36564bfe1afc9d23b92000de1fb6c26516c08eef46ffb93ca67fa950358",
    {
        "Adults and children": "Reference persons, spouses and partners as adults; other members under 18 as children",
        "Rent-free units (tenure code 5)": "Included, with owners without mortgages",
        "Student housing (tenure code 6) and owners with no mortgage status (code 3)": "Excluded",
    },
)
# LEAVE_ONE_OUT in scripts/compare_ce_inkind_bls_shares.py at ca4d551.
# Each name promises one specific change to the main run.
SWITCHES = {
    "apparel_groupings": ("item_steps", "apparel", "groupings"),
    "apparel_ten_codes": ("item_steps", "apparel", "ten_codes"),
    "cross_tenure_kept": ("item_steps", "cross_tenure", False),
    "current_residence_off": ("item_steps", "current_residence", False),
    "food_all_quarters": ("item_steps", "food_at_home", "all_quarters"),
    "food_fmli": ("item_steps", "food_at_home", "fmli"),
    "food_no_190904": ("item_steps", "food_at_home", "grocery_only_from_2023q2"),
    "former_home_kept": ("item_steps", "former_home", False),
    "home_equity_kept": ("item_steps", "home_equity", False),
    "insurance_least_current": ("item_steps", "insurance_precedence", "least_current"),
    "no_property_code_cross_tenure": ("item_steps", "no_property_code", "cross_tenure"),
    "other_lodging_kept": ("item_steps", "other_lodging", False),
    "other_property_kept": ("item_steps", "other_property", False),
    "pay_kept": ("item_steps", "pay", False),
    "rent_free_unowned_code_dropped": ("item_steps", "rent_free_unowned", "other_property"),
    "rent_free_vacation_code_dropped": ("item_steps", "rent_free_vacation", "vacation"),
    "renter_utilities_garner2021": ("item_steps", "renter_utilities", "garner2021"),
    "tenure5_excluded": ("sample_policy", "tenure5", "exclude"),
    "tenure5_pooled_only": ("sample_policy", "tenure5", "pooled_only"),
    "tenure5_renter": ("sample_policy", "tenure5", "renter"),
    "unit_rule_fmli": ("sample_policy", "unit_rule", "fmli"),
    "unresolved_property_dropped": ("item_steps", "unresolved_property", "drop"),
    "vacation_kept": ("item_steps", "vacation", False),
}
CUMULATIVE = (
    "broad", "written_definition", "home_equity", "cross_tenure", "current_residence", "sample", "food_at_home",
)


def _same(actual: float, expected: float, label: str) -> None:
    """Absolute precision for comparisons on unrounded receipt values."""
    _require(math.isclose(actual, expected, abs_tol=1e-9, rel_tol=0), f"{label}: {actual} != {expected}")


def _check_draws(draws, thresholds, label):
    _require(len(draws) == 5, f"five implicates {label}")
    for tenure in TENURES:
        _same(mean(draw[tenure] for draw in draws), thresholds[tenure], f"implicate mean {label} {tenure}")


def _check_alternative_coverage(item):
    keys = [row["key"] for row in replication_text.ALTERNATIVES]
    named = [key for row in replication_text.TABLE1_ROWS for key in row["alternatives"]]
    _require(len(keys) == len(named) == len(set(keys)) and set(keys) == set(named), "Table 1 alternative coverage")
    expected = {("leave_one_out", name) for name in item["leave_one_out"]}
    expected.update(("definition_run_apparel", name) for name in item["definition_run_apparel"]["variants"])
    expected.add(("run", "package_item_level"))
    _require(set(keys) == expected, "Table 1 alternative coverage against receipt")


def _setting_changes(main, variant, name):
    changes = []
    for group in ("item_steps", "sample_policy"):
        _require(variant[group].keys() == main[group].keys(), f"switch fields {name} {group}")
        for field, value in variant[group].items():
            original = main[group][field]
            _require(type(value) is type(original), f"switch type {name} {group}.{field}")
            if value != original:
                changes.append((group, field, value))
    return changes


def _check_switches(item, runs):
    switches = item["leave_one_out"]
    _require(switches.keys() == SWITCHES.keys(), "leave_one_out inventory")
    apparel = item["definition_run_apparel"]
    _require(
        apparel["run"] == DEFINITION_RUN and set(apparel["variants"]) == {"apparel_groupings", "apparel_ten_codes"},
        "definition_run_apparel variants",
    )
    _check_alternative_coverage(item)
    for name, variant in apparel["variants"].items():
        _require(variant["apparel"] == SWITCHES[name][2], f"definition_run_apparel setting {name}")
    _require(not _setting_changes(runs[MAIN_RUN], runs["package_item_level"], "package_item_level"),
             "deflator comparison holds item and sample settings fixed")
    for name, variant in switches.items():
        _require(_setting_changes(item, variant, name) == [SWITCHES[name]], f"one expected changed field in {name}")

    for variants, base, effect in (
        (switches, MAIN_RUN, "main_effect_percent"),
        (apparel["variants"], DEFINITION_RUN, "run_effect_percent"),
    ):
        for name, variant in variants.items():
            _require(set(variant["years"]) == set(YEARS), f"switch years {name}")
            for year, row in variant["years"].items():
                label = f"{name} {year}"
                _check_draws(row["with_in_kind_by_implicate"], row["with_in_kind"], label)
                unmoved = name == "no_property_code_cross_tenure"
                if unmoved:
                    _require(row["records_tagged_unlike_main"] == 0, f"no records retagged {label}")
                for stage in STAGES:
                    for tenure in TENURES:
                        original = runs[base]["years"][year][stage]["thresholds"][tenure]
                        changed = row[stage][tenure]
                        if unmoved:
                            _same(changed, original, f"unchanged threshold {label} {stage} {tenure}")
                        # The receipt measures the inverse change on the variant's base.
                        _same(_growth(changed, original), row[effect][stage][tenure], f"{effect} {label} {stage} {tenure}")

    def size(name):
        return mean(
            abs(row["main_effect_percent"]["with_in_kind"][t])
            for row in switches[name]["years"].values() for t in TENURES
        )

    _require(item["leave_one_out_ranking"] == sorted(switches, key=size, reverse=True), "leave_one_out ranking")


def _check_path(item, runs):
    path = item["cumulative"]
    _require(tuple(path["order"]) == CUMULATIVE and set(path["years"]) == set(YEARS), "cumulative order and years")
    stages = path["stages"]
    # The broad anchor is a summary run reference, with no item_steps.
    _require(set(stages) == set(CUMULATIVE) and stages["broad"] == "the fcsuti run", "cumulative stage settings")
    for name in CUMULATIVE[1:]:
        steps = stages[name]["item_steps"]
        _require(
            steps["food_at_home"] == ("from_2024q2" if name == "food_at_home" else "fmli"),
            f"cumulative food at home {name}",
        )
        before_residence = name in ("written_definition", "home_equity", "cross_tenure")
        _require(
            steps["renter_utilities"] == ("garner2021" if before_residence else "current_only")
            and steps["current_residence"] is (not before_residence),
            f"cumulative renters' utilities {name}",
        )
        # The calculator drops former homes and other property only under these flags.
        _require(steps["former_home"] is steps["other_property"] is (not before_residence),
                 f"cumulative current residence {name}")
        # The joint comparison starts after home equity. First remove
        # cross-tenure items, then restrict residence, then change the sample.
        _require(steps["cross_tenure"] is (name not in ("written_definition", "home_equity")),
                 f"cumulative cross-tenure rule {name}")
        sample = stages[name]["sample_policy"]
        if name in ("sample", "food_at_home"):
            _require(sample == item["sample_policy"], f"cumulative member-file sample {name}")
        else:
            _require(sample["unit_rule"] == "fmli" and sample["tenure5"] == "exclude",
                     f"cumulative FMLI sample {name}")
    _require(
        all(stages["food_at_home"][field] == item[field] for field in ("item_steps", "sample_policy")),
        "final cumulative settings match main run",
    )
    anchors = {"broad": "fcsuti", "home_equity": DEFINITION_RUN, "food_at_home": MAIN_RUN}
    for year, rows in path["years"].items():
        _require(set(rows) == set(CUMULATIVE), f"cumulative stages {year}")
        previous = None
        for name in CUMULATIVE:
            row = rows[name]
            _check_draws(row["with_in_kind_by_implicate"], row["with_in_kind"], f"{year} {name}")
            for stage in STAGES:
                for tenure in TENURES:
                    value = row[stage][tenure]
                    label = f"cumulative {name} {year} {stage} {tenure}"
                    if name in anchors:
                        reference = runs[anchors[name]]["years"][year][stage]["thresholds"][tenure]
                        difference = _growth(reference, value)
                        _same(difference, 0, label)
                        if name == "home_equity":
                            stored = item["home_equity_stage_less_fcsuti_bls_definition_percent"]
                            _same(difference, stored[year][stage][tenure], label)
                    if previous is not None:
                        _same(_growth(previous[stage][tenure], value), row["effect_percent"][stage][tenure], label)
            previous = row


def _check_utility_counts(counts):
    groups = {"owners_and_renters", "rent_free", "student_housing"}
    for key in ("unit_quarters", "unit_quarters_with_utility_records",
                "unit_quarters_with_a_utility_record_coded_42", "utility_records_coded_42"):
        split = counts[key]
        _require(
            split.keys() == groups | {"all"} and all(type(v) is int and v >= 0 for v in split.values())
            and sum(split[group] for group in groups) == split["all"], f"code 42 {key}",
        )
    # A unit with both codes is in each marginal count.
    split = counts["rent_free_unit_quarters_with_a_utility_record_coded_42"]
    both = split["utilities_coded_43_and_40"]
    a, b = split["a_utility_coded_43"], split["a_utility_coded_40"]
    _require(
        all(type(v) is int and v >= 0 for v in split.values())
        and both <= min(a, b) and a + b - both + split["no_utility_coded_43_or_40"]
        == counts["unit_quarters_with_a_utility_record_coded_42"]["rent_free"],
        "code 42 rent-free split",
    )


def _check_diagnostics(item, uncertainty):
    off = item["all_rules_off_check"]
    gaps = off["largest_relative_difference_from_fcsuti"]
    _require(set(gaps) == set(YEARS) and all(0 <= g <= off["tolerance"] for g in gaps.values()), "all rules off")
    grocery = item["grocery_allocation_check"]
    _require(0 <= grocery["largest_unit_gap_dollars"] <= grocery["tolerance_dollars"], "grocery allocation")
    for year in YEARS:
        written = item["written_stage_check"][year]
        parts = {"food", "clothing", "shelter", "utilities", "telephone", "internet"}
        _require(
            written["tolerance_dollars"] == 1e-6 and written["reproduction_tolerance_dollars"] == 0.005
            and all(set(written[field]) == parts for field in (
                "largest_unit_error_dollars", "largest_unit_residual_dollars", "largest_unit_excess_over_bound_dollars",
            )), f"written stage coverage and bounds {year}",
        )
        # The calculator scales each unit's residual by its own price and
        # equivalence factors. Only a zero maximum leaves a common bound.
        for part, error in written["largest_unit_error_dollars"].items():
            residual = written["largest_unit_residual_dollars"][part]
            _require(
                written["largest_unit_excess_over_bound_dollars"][part] <= 0
                and 0 <= residual <= written["reproduction_tolerance_dollars"]
                and math.isfinite(error) and error >= 0
                and (residual > 0 or error <= written["tolerance_dollars"]),
                f"written stage {part} {year}",
            )
    for group in ("bls_definition", "item_level"):
        check = uncertainty["checks"][group + "_runs"]
        expected = sorted(name for name in UNCERTAINTY_RUNS if name.endswith(group))
        _require(sorted(check["runs"]) == expected and check["with_home_internet_matches_components_receipt"] is True,
                 f"uncertainty {group} runs")
        for metric in ("amounts", "with_in_kind", "threshold_identity"):
            _require(0 <= check[metric + "_largest_relative_gap"] <= check[metric + "_tolerance"],
                     f"uncertainty {group} {metric}")
        if group == "item_level":
            _require(0 <= check["all_rules_off_largest_relative_gap_from_fcsuti"] <= check["all_rules_off_tolerance"],
                     "uncertainty all rules off")


def component_limitation(components, prefix):
    matches = [line for line in components["limitations"] if line.startswith(prefix)]
    _require(len(matches) == 1, f"one component limitation starting with {prefix!r}")
    return matches[0]


def _summary_food(components):
    """Read the summary rule and check it against ItemSteps and the grocery allocation."""
    food = component_limitation(components, "BLS's SPM methods page says")
    summary = re.search(
        r"the four summary runs hold (\d+) in FMLI's summary through 2024Q1 and at (\d+) percent, "
        r"inside GROCER, from (\d{4}Q[1-4])$", food,
    )
    _require(
        summary and summary.groups() == ("190904", "80", "2024Q2")
        and "food and nonfood groceries combined since April 2023 and, for its 2024 and 2025 thresholds, "
            "derives food at home as 80 percent of UCC 790210" in food
        and "the main run's food at home is 80 percent of 790210 plus 190904 on every file from 2023Q2" in food,
        "summary and item-level food at home",
    )
    return summary.groups()


def _check_definitions(components, replication, uncertainty):
    """Check the internet and published-definition rules behind the text."""
    for (path, digest), receipts in (
        (INTERNET_SOURCE, (replication, components, uncertainty)),
        (BLS_SHARES_SOURCE, (components, uncertainty)),
        (COMPARISON_SOURCE, (components, uncertainty)),
        (EQUIVALENCE_SOURCE, (replication, components, uncertainty)),
    ):
        _require(all(receipt["code_sha256"].get(path) == digest for receipt in receipts), f"source {path}")
    internet = replication["home_internet"]
    _require(
        internet["annualization"] == "three-month cost times four, with FMLI spending"
        and internet["mtbi"] == "the MTBI file beside each FMLI file, same bundle and quarter",
        "home internet MTBI source and annualization",
    )
    definition = component_limitation(components, "The definition runs depart from ")
    owned, rented = VACATION_FUELS
    _require(
        [line for line in components["limitations"] if "vacation" in line and "fuel" in line] == [definition]
        and set(re.findall(r"\b\d{6}\b", definition)) == set(VACATION_FUELS)
        and "they keep whatever shelter those summaries hold on former homes, other rented units and land or "
            "business property, and whatever utilities owners report for such property, under the renters' UCCs "
            f"(suffix 1) or as vacation-home coal, wood and other fuels (UCCs {owned} and {rented}, which FMLI's "
            f"vacation-home utility summaries leave out; {rented} stays for renters too)" in definition,
        "published-definition retained vacation-home fuels",
    )
    # tag_records shields a coded current home. Its cross-tenure mask
    # includes owners and renters only, and excludes the four new UCCs.
    steps = components["item_level"]["item_steps"]
    housing = component_limitation(components, "The four shelter and utility UCCs")
    _require(
        steps["cross_tenure"] is True and steps["current_residence"] is True
        and steps["no_property_code"] == "keep" and steps["rent_free_unowned"] == "current"
        and "new in the 2024Q2 housing section (230143, 230144, 270906 and 270907), "
            "which carry no property code, stay for every tenure" in housing,
        "cross-tenure rule and current-home exception",
    )
    _summary_food(components)
    definitions = components["definition_check"]
    _require(set(definitions) == set(YEARS), "published-definition years")
    for year in YEARS:
        row = definitions[year]
        removed = row["units_with_amount_removed"]
        negative = row["units_with_negative_amount"]
        _require(
            {"vacation_utilities", "vacation_home_principal"} <= removed.keys() == negative.keys()
            and all(type(count) is int and 0 < count <= row["units"] for count in removed.values())
            and all(count == 0 for count in negative.values())
            and row["units_with_utilities_below_zero"]["after"] == 0,
            f"published-definition vacation-home removals {year}",
        )
        checks = components["bls"]["years"][year]["checks"]
        _require(
            checks["internet_row"] == ("internet_total_row" if year == YEARS[-1] else "internet_oop_row")
            and 0 <= checks["shared_component_spread_dollars"]["internet"] <= BLS_IDENTITY_TOLERANCE_DOLLARS,
            f"BLS shared internet row {year}",
        )


def _check_item_level(components, replication, uncertainty):
    """Check item-level rules, switches, cumulative runs and independent diagnostics."""
    try:
        item, runs = components["item_level"], components["runs"]
        _require(item["main_run"] == MAIN_RUN and all(
            runs[MAIN_RUN][field] == item[field] for field in ("item_steps", "sample_policy")
        ), "main run and settings")
        _require(components["inputs"]["ce_bundles"] == replication["ce_bundles"], "component CE bundles")
        _check_definitions(components, replication, uncertainty)
        documented = {row["rule"]: row["main"] for row in replication_text.TABLE1_ROWS}
        for path, digest, pairs in (ITEM_RULES, SAMPLE_RULES):
            _require(
                all(receipt["code_sha256"][path] == digest for receipt in (components, uncertainty))
                and pairs.items() <= documented.items(), f"item rules at {path}",
            )
        for year in YEARS:
            stage = runs[MAIN_RUN]["years"][year]["with_in_kind"]
            _check_draws(stage["thresholds_by_implicate"], stage["thresholds"], f"{MAIN_RUN} {year}")
        _check_switches(item, runs)
        _check_path(item, runs)
        _check_utility_counts(item["utility_code_42_counts"])
        _check_diagnostics(item, uncertainty)
    except (KeyError, TypeError, AttributeError, ZeroDivisionError) as error:
        raise ValueError(f"invalid item-level receipt: {error}") from error


def _check_uncertainty_receipt(uncertainty: dict, replication: dict, components: dict, manifest: dict) -> None:
    """Check that the replicate receipt names the other two receipts' hashes,
    reads the replication's raw CE, CPS ASEC and CPI files with its seed, and
    starts from both receipts' full-sample thresholds. These checks test
    consistency, not authenticity: ``check_receipt_pins`` covers a receipt
    resealed with altered replicates. Runs after every other check, so an
    edit to the replication or component receipt fails where those checks
    catch it. Every replicate run carries home internet: its
    ``without_in_kind`` is the replication's run with home internet and no
    benefits."""
    _require(
        uncertainty.get("schema_version") == UNCERTAINTY_SCHEMA,
        f"replicate receipt schema {UNCERTAINTY_SCHEMA} with home internet",
    )
    for name, key in ((REPLICATION, "replication_receipt"), (COMPONENTS, "components_receipt")):
        _require(
            uncertainty["inputs"][key]["sha256"] == manifest[f"data/inkind/{name}"],
            f"uncertainty receipt derives from the recorded {key.replace('_', ' ')}",
        )
    inputs = uncertainty["inputs"]
    _require(
        inputs["ce_bundles"] == replication["ce_bundles"]
        and inputs["cps_asec_files"] == replication["cps_asec_files"]
        and inputs["cpi"] == replication["cpi_input"]
        and {key: components["inputs"]["cpi"][key] for key in ("path", "sha256")} == replication["cpi_input"]
        and inputs["internet_cpi"] == components["inputs"]["internet_cpi"]
        and inputs["imputation_seed"] == replication["in_kind_methodology"]["seed"],
        "uncertainty receipt reads the replication receipt's raw inputs and seed",
    )
    method = uncertainty["method"]
    implicates = replication["in_kind_methodology"]["implicates"]
    _require(
        uncertainty["complete"] is True
        and uncertainty["replicates_run"] == method["replicates"] == REPLICATES
        and method["fay_coefficient"] == STANDARD_BRR
        and method["complete_data_df"] == COMPLETE_DATA_DF
        and uncertainty["inputs"]["implicates"] == implicates,
        "uncertainty receipt runs standard BRR over every replicate and implicate",
    )
    for run in UNCERTAINTY_RUNS:
        _require(set(uncertainty["runs"][run]["years"]) == set(YEARS), f"uncertainty years {run}")
        for year in YEARS:
            entry = uncertainty["runs"][run]["years"][year]
            replicates = entry["replicates"]
            full_sample = components["runs"][run]["years"][year]
            by_implicate = full_sample["with_in_kind"]["thresholds_by_implicate"]
            without = full_sample["without_in_kind"]["thresholds"]
            published = components["bls"]["years"][year]["published_thresholds"]
            for tenure in TENURES:
                label = f"{run} {year} {tenure}"
                draws = replicates["with_in_kind"][tenure]
                _require(
                    len(draws) == implicates
                    and all(len(draw) == 1 + REPLICATES for draw in draws)
                    and len(replicates["without_in_kind"][tenure]) == 1 + REPLICATES,
                    f"replicate counts {label}",
                )
                for index, (draw, full) in enumerate(zip(draws, by_implicate, strict=True)):
                    _close(draw[0], full[tenure], f"full-sample threshold with benefits, implicate {index}, {label}")
                    if run == "package":
                        imputed = replication["results"][year]["with_in_kind_by_implicate"][index]
                        _close(draw[0], imputed[tenure], f"imputation receipt implicate {index}, {label}")
                _close(replicates["without_in_kind"][tenure][0], without[tenure], f"full-sample threshold without benefits {label}")
                _close(entry["bls"]["thresholds"][tenure], published[tenure], f"BLS threshold in the uncertainty receipt {label}")


def _imputed_terms(band: dict, components: tuple[str, ...]) -> dict[str, float]:
    """Dollars the named imputed components add to each tenure's threshold,
    each with its part of 0.2 F (the ``other_spread`` accounting)."""
    mix, pooled = band["tenure_mix"], band["pooled"]
    shared = sum(pooled[name] for name in SHARED_IMPUTED if name in components)

    def shelter_utility(tenure: str) -> float:
        return sum(
            band["by_tenure"][tenure][name]
            for name in SHELTER_UTILITY_IMPUTED
            if name in components
        )

    pooled_total = shared + sum(mix[tenure] * shelter_utility(tenure) for tenure in TENURES)
    return {
        tenure: ANCHOR_SHARE * (shared + shelter_utility(tenure) + 0.2 * pooled_total)
        for tenure in TENURES
    }


def _amount(block: dict, label: str) -> tuple[float, float, float]:
    _close(block["2025"] - block["2022"], block["rise"], f"rise {label}")
    return block["2022"], block["2025"], block["rise"]


def inkind_figures(inputs: dict) -> dict:
    """Recompute the figures the in-kind tables and prose report."""
    replication, components = inputs["replication"], inputs["components"]
    span = replication["decompositions"]["2022-2025"]
    cpi_ratio = components["inputs"]["cpi"]["cpi_u_ratio_2022_2025"]
    price = span["bls_price_factor"]
    levels = replication["bls_fcsuti_index"]["levels_2013_100"]
    _close(levels["2025"] / levels["2022"], price, "FCSUti index ratio 2022-2025")
    bls_years = components["bls"]["years"]
    bls_span = components["bls"]["growth_2022_2025"]

    figures: dict = {
        "cpi_u_growth": 100 * (cpi_ratio - 1),
        "fcsuti_price_growth": 100 * (price - 1),
        "bls": {},
        "runs": {},
        "amounts": {"bls": {}},
    }

    def share_beyond_cpi(c22: float, c25: float, t22: float, t25: float) -> float:
        return 100 * (c25 - cpi_ratio * c22) / (t25 - cpi_ratio * t22)

    for tenure in TENURES:
        t22 = bls_years["2022"]["published_thresholds"][tenure]
        t25 = bls_years["2025"]["published_thresholds"][tenure]
        growth = _growth(t22, t25)
        row = bls_span["by_tenure"][tenure]
        spread = row["other_spread"]
        c22, c25 = spread["imputed_term_dollars"]["2022"], spread["imputed_term_dollars"]["2025"]
        for year, recorded in (("2022", c22), ("2025", c25)):
            rebuilt = _imputed_terms(bls_years[year]["band"], SHARED_IMPUTED + SHELTER_UTILITY_IMPUTED)
            _close(rebuilt[tenure], recorded, f"BLS imputed terms {year} {tenure}")
        _close(growth, span["published_growth_percent"][tenure], f"BLS growth {tenure}")
        _close(growth, row["growth"], f"BLS receipt growth {tenure}")
        without = _growth(t22 - c22, t25 - c25)
        _close(without, spread["growth_without_imputed_terms"], f"BLS growth without imputed terms {tenure}")
        _close(growth - without, spread["band_fixed_effect_points"], f"BLS imputed points {tenure}")
        share = share_beyond_cpi(c22, c25, t22, t25)
        _close(share, spread["imputed_share_of_growth_beyond_cpi_u_percent"], f"BLS imputed share {tenure}")
        figures["bls"][tenure] = {
            "growth": growth,
            "growth_deflated_by_fcsuti": _growth(price, 1 + growth / 100),
            "growth_without_imputed_terms": without,
            "imputed_points": growth - without,
            "imputed_share_beyond_cpi_u": share,
        }

    # The replication receipt's own 2022-2025 growth without home internet or
    # benefits, for the two runs it deflates: the component receipt records
    # no growth for that stage, so we recompute it from each run's thresholds.
    no_internet_growth = {
        "package": span["growth_percent_without_home_internet"],
        "fcsuti": span["fcsuti_deflated"]["growth_percent_without_home_internet"],
    }
    for run in RUNS:
        entry = components["runs"][run]
        years = entry["years"]
        out = {}
        for tenure in TENURES:
            row = entry["growth_2022_2025"]["by_tenure"][tenure]
            label = f"{run} {tenure}"
            with22 = years["2022"]["with_in_kind"]["thresholds"][tenure]
            with25 = years["2025"]["with_in_kind"]["thresholds"][tenure]
            without = _growth(
                years["2022"]["without_in_kind"]["thresholds"][tenure],
                years["2025"]["without_in_kind"]["thresholds"][tenure],
            )
            no_internet = _growth(
                years["2022"]["without_home_internet"]["thresholds"][tenure],
                years["2025"]["without_home_internet"]["thresholds"][tenure],
            )
            if run in no_internet_growth:
                _close(no_internet, no_internet_growth[run][tenure], f"growth without home internet {label}")
            with_stage = _growth(with22, with25)
            _close(with_stage, row["growth_with_stage"], f"growth with stage {label}")
            _close(without, row["growth_without_stage"], f"growth without stage {label}")
            _close(with_stage - without, row["stage_change_points"], f"stage change {label}")
            draws = [
                _growth(first[tenure], last[tenure]) - without
                for first, last in zip(
                    years["2022"]["with_in_kind"]["thresholds_by_implicate"],
                    years["2025"]["with_in_kind"]["thresholds_by_implicate"],
                    strict=True,
                )
            ]
            for index, (draw, recorded) in enumerate(zip(draws, row["stage_change_by_implicate"], strict=True)):
                _close(draw, recorded, f"stage change implicate {index} {label}")
            _close(stdev(draws), row["stage_change_between_implicate_sd"], f"stage change SD {label}")
            spread, separate = row["other_spread"], row["other_separate"]
            c22, c25 = spread["imputed_term_dollars"]["2022"], spread["imputed_term_dollars"]["2025"]
            # Our terms, like BLS's, sum only the benefits, so home internet
            # stays with out-of-pocket spending.
            for year, recorded in (("2022", c22), ("2025", c25)):
                rebuilt = _imputed_terms(years[year]["with_in_kind"]["band"], SHARED_IMPUTED + SHELTER_UTILITY_IMPUTED)
                _require(
                    abs(rebuilt[tenure] - recorded) < OUR_TERMS_TOLERANCE_DOLLARS,
                    f"our imputed terms rebuild from the band means {year} {label}",
                )
            share = share_beyond_cpi(c22, c25, with22, with25)
            _close(share, spread["imputed_share_of_growth_beyond_cpi_u_percent"], f"imputed share {label}")
            for year in ("2022", "2025"):
                _close(
                    _benefit_rows(years[year]["with_in_kind"]["band"])[tenure],
                    separate["imputed_term_dollars"][year],
                    f"benefit rows {year} {label}",
                )
            share_separate = separate["imputed_share_of_growth_beyond_cpi_u_percent"]
            _close(
                share_beyond_cpi(
                    separate["imputed_term_dollars"]["2022"], separate["imputed_term_dollars"]["2025"], with22, with25
                ),
                share_separate,
                f"imputed share, Other separate {label}",
            )
            without_terms = _growth(with22 - c22, with25 - c25)
            _close(without_terms, spread["growth_without_imputed_terms"], f"growth without imputed terms {label}")
            bls_row = figures["bls"][tenure]
            _close(with_stage - bls_row["growth"], row["growth_less_bls_points"], f"growth less BLS {label}")
            _close(
                without_terms - bls_row["growth_without_imputed_terms"],
                spread["growth_without_imputed_terms_less_bls_points"],
                f"growth without imputed terms less BLS {label}",
            )
            out[tenure] = {
                "growth_without_home_internet": no_internet,
                "growth_without_stage": without,
                "growth_with_stage": with_stage,
                "internet_change": without - no_internet,
                "stage_change": with_stage - without,
                "stage_change_sd": stdev(draws),
                "imputed_share_beyond_cpi_u": share,
                "imputed_share_beyond_cpi_u_other_separate": share_separate,
                "less_bls": with_stage - bls_row["growth"],
                "less_bls_without_imputed_terms": without_terms - bls_row["growth_without_imputed_terms"],
            }
        gaps = {stage: {year: dict(years[year][stage]["gap_percent"]) for year in YEARS} for stage in STAGES}
        cells = {stage: [gaps[stage][y][t] for y in YEARS for t in TENURES] for stage in gaps}
        figures["runs"][run] = {
            "growth": out,
            "gaps": gaps,
            "mean_absolute_gap": {stage: mean(abs(v) for v in values) for stage, values in cells.items()},
            "gap_range": {stage: (min(values), max(values)) for stage, values in cells.items()},
            "cells_above_bls_with_stage": sum(v > 0 for v in cells["with_in_kind"]),
            "shelter_excess_range": (
                min(years[y]["shelter_excess_dollars"][t] for y in YEARS for t in TENURES),
                max(years[y]["shelter_excess_dollars"][t] for y in YEARS for t in TENURES),
            ),
        }
        figures["amounts"][run] = {
            name: _amount(entry["growth_2022_2025"][name], f"{run} {name}") for name in AMOUNTS
        }
        figures["amounts"][run]["imputed_total_rise_by_implicate"] = list(
            entry["growth_2022_2025"]["imputed_total"]["rise_by_implicate"]
        )

    for name in AMOUNTS:
        figures["amounts"]["bls"][name] = _amount(bls_span[name], f"BLS {name}")
    for year in ("2022", "2025"):
        _close(bls_years[year]["imputed_total"], bls_span["imputed_total"][year], f"BLS imputed total {year}")
        _close(
            bls_years[year]["band"]["by_tenure"]["renter"]["rental_assistance"],
            bls_span["rental_assistance_per_renter"][year],
            f"BLS rental assistance per renter {year}",
        )

    figures["deflator_points"] = {
        tenure: figures["runs"]["fcsuti"]["growth"][tenure]["growth_without_stage"]
        - figures["runs"]["package"]["growth"][tenure]["growth_without_stage"]
        for tenure in TENURES
    }
    figures["rental_assistance_per_renter_growth"] = {
        series: _growth(*figures["amounts"][series]["rental_assistance_per_renter"][:2])
        for series in ("bls", "package", "fcsuti")
    }
    lifts = [replication["results"][y]["in_kind_lift_percent"][t] for y in YEARS for t in TENURES]
    figures["in_kind_lift_range"] = (min(lifts), max(lifts))
    # Home internet's lift to each threshold over the out-of-pocket run, by
    # tenure across the seven years, as the replication receipt records it.
    internet_lifts = {
        tenure: [replication["results"][y]["stage_effects"]["home_internet_percent"][tenure] for y in YEARS]
        for tenure in TENURES
    }
    figures["home_internet_lift_range"] = {tenure: (min(v), max(v)) for tenure, v in internet_lifts.items()}
    internet = [bls_years[y]["band"]["pooled"]["internet"] for y in YEARS]
    figures["bls_internet_range"] = (min(internet), max(internet))
    rises = [
        rise
        for run in ("package", "fcsuti")
        for rise in figures["amounts"][run]["imputed_total_rise_by_implicate"]
    ]
    figures["imputed_total_rise_implicate_range"] = (min(rises), max(rises))

    # Which components drive the gap between BLS's rise in imputed benefits
    # and the replication's: band means over all units, 2022 to 2025.
    pooled_rise = {}
    for series, bands in (
        ("bls", {year: bls_years[year]["band"] for year in ("2022", "2025")}),
        *(
            (run, {year: components["runs"][run]["years"][year]["with_in_kind"]["band"] for year in ("2022", "2025")})
            for run in ("package", "fcsuti")
        ),
    ):
        rises = {
            name: bands["2025"]["pooled"][name] - bands["2022"]["pooled"][name]
            for name in SHARED_IMPUTED + SHELTER_UTILITY_IMPUTED
        }
        _close(sum(rises.values()), figures["amounts"][series]["imputed_total"][2], f"pooled rises sum {series}")
        pooled_rise[series] = rises
    figures["pooled_rise"] = pooled_rise

    # 2024 to 2025: BLS's split and the replication's growth.
    recent = replication["decompositions"]["2024-2025"]
    results = replication["results"]
    bls_recent = {}
    for tenure in TENURES:
        t24 = bls_years["2024"]["published_thresholds"][tenure]
        t25 = bls_years["2025"]["published_thresholds"][tenure]
        growth = _growth(t24, t25)
        _close(growth, recent["published_growth_percent"][tenure], f"BLS growth 2024-2025 {tenure}")
        _close(
            _growth(results["2024"]["published"][tenure], results["2025"]["published"][tenure]),
            growth,
            f"published growth 2024-2025 {tenure}",
        )
        for stage, key in (
            ("without_home_internet", "growth_percent_without_home_internet"),
            ("without_in_kind", "growth_percent_without"),
            ("with_in_kind", "growth_percent_with"),
        ):
            _close(
                _growth(results["2024"][stage][tenure], results["2025"][stage][tenure]),
                recent[key][tenure],
                f"replication growth 2024-2025 {stage} {tenure}",
            )
        everything = SHARED_IMPUTED + SHELTER_UTILITY_IMPUTED
        all24 = _imputed_terms(bls_years["2024"]["band"], everything)[tenure]
        all25 = _imputed_terms(bls_years["2025"]["band"], everything)[tenure]
        _close(
            all25,
            bls_span["by_tenure"][tenure]["other_spread"]["imputed_term_dollars"]["2025"],
            f"BLS imputed terms 2025 {tenure}",
        )
        rent24 = _imputed_terms(bls_years["2024"]["band"], ("rental_assistance",))[tenure]
        rent25 = _imputed_terms(bls_years["2025"]["band"], ("rental_assistance",))[tenure]
        without = _growth(t24 - all24, t25 - all25)
        bls_recent[tenure] = {
            "growth": growth,
            "growth_without_imputed_terms": without,
            "imputed_points": growth - without,
            "rental_assistance_points": growth - _growth(t24 - rent24, t25 - rent25),
            "replication_without_home_internet": recent["growth_percent_without_home_internet"][tenure],
            "replication_without_stage": recent["growth_percent_without"][tenure],
            "replication_with_stage": recent["growth_percent_with"][tenure],
        }
    figures["bls_2024_2025"] = bls_recent
    figures["bls_rental_assistance_per_renter_2024_2025"] = (
        bls_years["2024"]["band"]["by_tenure"]["renter"]["rental_assistance"],
        bls_years["2025"]["band"]["by_tenure"]["renter"]["rental_assistance"],
    )
    package_years = components["runs"]["package"]["years"]
    figures["rental_assistance_per_renter_2024_2025"] = tuple(
        mean(package_years[year]["with_in_kind"]["rental_assistance_per_renter_by_implicate"])
        for year in ("2024", "2025")
    )
    figures["accounting"] = _growth_accounting(figures, components, cpi_ratio, price)
    figures["accounting_other_separate"] = _growth_accounting_other_separate(components, cpi_ratio, price)
    figures["rank_shift"] = _rank_shift(components)
    figures.update(_internet_and_levels(components))
    figures["year_table"] = _year_table(components, figures)
    figures["cpi_u_growth_bls_vintage"] = _growth(1, cpi_ratio * BLS_2025_CPI_U_INTERPOLATED / OFFICIAL_2025_CPI_U)
    return figures


# BLS's 2025 thresholds page (last modified September 24, 2026; read in a
# browser on 2026-11-11) gives 2025 CPI-U as a twelve-month average with
# October 2025 interpolated, 138.289 (2013 = 100), against the official
# eleven-month average of 138.198, and 2024-2025 growth of 2.699 percent
# against 2.631. ``check_cpi_vintage`` ties the two index values to those
# growth rates and the first rate to the paper's record of the page.
BLS_2025_CPI_U_INTERPOLATED = 138.289
OFFICIAL_2025_CPI_U = 138.198
BLS_2025_CPI_U_GROWTH = (2.699, 2.631)


def check_cpi_vintage(recorded_growth: float) -> None:
    interpolated, official = BLS_2025_CPI_U_GROWTH
    _require(
        abs(BLS_2025_CPI_U_INTERPOLATED / OFFICIAL_2025_CPI_U - (1 + interpolated / 100) / (1 + official / 100))
        < 1e-5,
        "BLS's interpolated and official 2025 CPI-U agree with its two growth rates",
    )
    _require(abs(recorded_growth - interpolated) < 1e-9, "BLS's page growth for 2025 CPI-U")


def _three_parts(b22: float, b25: float, i22: float, i25: float, cpi_ratio: float, price: float, label: str) -> dict:
    """Split one BLS threshold's 2022-2025 growth beyond CPI-U into three
    parts, in points of its 2022 level, with phi the FCSUti factor, pi
    CPI-U's, and I the dollars the imputed benefits put in the threshold:
    the index's growth beyond CPI-U on the rest of the threshold,
    (phi - pi)(B22 - I22) / B22; the benefits' growth beyond CPI-U,
    (I25 - pi I22) / B22; and growth in the rest beyond the index,
    ((B25 - I25) - phi (B22 - I22)) / B22. The parts sum to
    (B25 - pi B22) / B22 exactly. The same split with the index's lead on
    the whole threshold moves (phi - pi) I22 / B22 from the benefits'
    part to the prices' part and leaves the third part unchanged."""
    parts = {
        "prices": 100 * (price - cpi_ratio) * (b22 - i22) / b22,
        "benefits": 100 * (i25 - cpi_ratio * i22) / b22,
        "out_of_pocket": 100 * ((b25 - i25) - price * (b22 - i22)) / b22,
    }
    excess = 100 * (b25 - cpi_ratio * b22) / b22
    _close(sum(parts.values()), excess, f"growth accounting sums to growth beyond CPI-U {label}")
    _require(all(value > 0 for value in parts.values()), f"accounting parts positive {label}")
    index_on_benefits = {
        "prices": 100 * (price - cpi_ratio),
        "benefits": 100 * (i25 - price * i22) / b22,
        "out_of_pocket": parts["out_of_pocket"],
    }
    _close(
        sum(index_on_benefits.values()),
        excess,
        f"growth accounting with the index on the benefits sums to growth beyond CPI-U {label}",
    )
    return {
        "excess": excess,
        **parts,
        "shares": {name: 100 * value / excess for name, value in parts.items()},
        "index_on_benefits_shares": {name: 100 * value / excess for name, value in index_on_benefits.items()},
    }


def _growth_accounting(figures: dict, components: dict, cpi_ratio: float, price: float) -> dict:
    """The three-part split of each BLS threshold's 2022-2025 growth beyond
    CPI-U, with I the imputed benefits' terms the component receipt records
    under ``other_spread``: each benefit's band mean times s, with its part
    of the Other share, 0.2 F. The benefits' part over the growth beyond
    CPI-U must equal the share the receipt records for that accounting."""
    bls_years = components["bls"]["years"]
    out = {}
    for tenure in TENURES:
        b22 = bls_years["2022"]["published_thresholds"][tenure]
        b25 = bls_years["2025"]["published_thresholds"][tenure]
        spread = components["bls"]["growth_2022_2025"]["by_tenure"][tenure]["other_spread"]
        terms = spread["imputed_term_dollars"]
        split = _three_parts(b22, b25, terms["2022"], terms["2025"], cpi_ratio, price, tenure)
        _close(
            split["shares"]["benefits"],
            figures["bls"][tenure]["imputed_share_beyond_cpi_u"],
            f"accounting's benefit share {tenure}",
        )
        _close(
            split["shares"]["benefits"],
            spread["imputed_share_of_growth_beyond_cpi_u_percent"],
            f"accounting's benefit share matches the receipt's, Other spread {tenure}",
        )
        out[tenure] = split
    return out


# BLS's shares workbook reports each threshold's 0.2 F term as its own row,
# "Other Share", and five rows for the benefits. A row's share times the
# threshold gives s times the benefit's band mean: school lunch and WIC at
# equal dollars in every tenure, and LIHEAP, rental assistance and the
# broadband subsidy at tenure h's own means, which BLS reports by tenure.
BENEFIT_ROWS_SHARED = ("nslp", "wic")
BENEFIT_ROWS_BY_TENURE = ("broadband", "liheap", "rental_assistance")


def _benefit_rows(band: dict) -> dict[str, float]:
    """Dollars BLS's five benefit rows put in each tenure's threshold."""
    shared = sum(band["pooled"][name] for name in BENEFIT_ROWS_SHARED)
    return {
        tenure: ANCHOR_SHARE * (shared + sum(band["by_tenure"][tenure][name] for name in BENEFIT_ROWS_BY_TENURE))
        for tenure in TENURES
    }


def _growth_accounting_other_separate(components: dict, cpi_ratio: float, price: float) -> dict:
    """The same split with the Other share kept separate, as BLS's shares
    workbook reports it: I counts only the benefits' five rows, and the
    Other share, the benefits' 0.2 included, joins the rest of the
    threshold. I is the dollars the component receipt records under
    ``other_separate``, which must equal the five rows rebuilt from the
    band, and the benefits' part of the growth must equal the share it
    records there. A tenure's rows fall short of its ``other_spread`` terms
    by s (0.2 A + b - b_h), with A the band's mean imputed benefits, b its
    mean broadband subsidy and b_h tenure h's. Each tenure-specific row's
    band mean must also pool to the band's mean under BLS's tenure mix."""
    bls_years = components["bls"]["years"]
    for year in ("2022", "2025"):
        band = bls_years[year]["band"]
        for name in BENEFIT_ROWS_BY_TENURE:
            _close(
                band["pooled"][name],
                sum(band["tenure_mix"][tenure] * band["by_tenure"][tenure][name] for tenure in TENURES),
                f"band mean of {name} pools the tenures' means {year}",
            )
    rebuilt = {year: _benefit_rows(bls_years[year]["band"]) for year in ("2022", "2025")}
    out = {}
    for tenure in TENURES:
        row = components["bls"]["growth_2022_2025"]["by_tenure"][tenure]
        terms = row["other_spread"]["imputed_term_dollars"]
        rows = row["other_separate"]["imputed_term_dollars"]
        for year in ("2022", "2025"):
            band = bls_years[year]["band"]
            _close(rebuilt[year][tenure], rows[year], f"benefit rows match the receipt's {year} {tenure}")
            _close(
                terms[year] - rows[year],
                ANCHOR_SHARE
                * (
                    0.2 * bls_years[year]["imputed_total"]
                    + band["pooled"]["broadband"]
                    - band["by_tenure"][tenure]["broadband"]
                ),
                f"benefit rows fall short of the benefits' terms by their Other share {year} {tenure}",
            )
        split = _three_parts(
            bls_years["2022"]["published_thresholds"][tenure],
            bls_years["2025"]["published_thresholds"][tenure],
            rows["2022"],
            rows["2025"],
            cpi_ratio,
            price,
            f"{tenure}, Other separate",
        )
        _close(
            split["shares"]["benefits"],
            row["other_separate"]["imputed_share_of_growth_beyond_cpi_u_percent"],
            f"accounting's benefit share matches the receipt's, Other separate {tenure}",
        )
        out[tenure] = split
    return out


def _rank_shift(components: dict) -> dict[str, float]:
    """How much the benefits move our 2022-2025 growth by changing which
    units fall in the band: the full with-and-without change less the
    change with each year's band held as it stands."""
    out = {}
    for tenure in TENURES:
        row = components["runs"]["package"]["growth_2022_2025"]["by_tenure"][tenure]
        spread = row["other_spread"]
        _close(
            row["growth_with_stage"] - spread["growth_without_imputed_terms"],
            spread["band_fixed_effect_points"],
            f"band-fixed effect {tenure}",
        )
        _close(
            row["stage_change_points"] - spread["band_fixed_effect_points"],
            spread["rank_shift_points"],
            f"rank shift {tenure}",
        )
        out[tenure] = spread["rank_shift_points"]
    return out


def _internet_and_levels(components: dict) -> dict:
    """Home internet's term in each threshold, ours beside BLS's, as the
    component receipt's ``home_internet`` record gives it under both
    accountings, each checked against the band means. With the Other share
    spread, each side's term is s * 1.2 times its band's mean home internet;
    with it kept separate, as BLS's workbook publishes it, s times that mean
    plus the band's mean broadband subsidy less the tenure's own, which
    leaves internet's part of 0.2 F in the Other share. Our term is a percent
    of our threshold with home internet and benefits, BLS's of its published
    threshold, and each run's level gap for internet is our term less BLS's
    over BLS's threshold. The figures come from the package run, whose band
    the section reports. Also the Garner–Munoz runs' owner rent."""
    bls_years = components["bls"]["years"]

    def terms(band: dict, tenure: str) -> dict[str, float]:
        pooled = band["pooled"]
        return {
            "other_spread": ANCHOR_SHARE * 1.2 * pooled["internet"],
            "other_separate": ANCHOR_SHARE
            * (pooled["internet"] + pooled["broadband"] - band["by_tenure"][tenure]["broadband"]),
        }

    shares = {(side, accounting): [] for side in ("ours", "bls") for accounting in ACCOUNTINGS}
    for year in YEARS:
        bls_band = bls_years[year]["band"]
        for run in RUNS:
            entry = components["runs"][run]["years"][year]
            ours_band = entry["with_in_kind"]["band"]
            for tenure in TENURES:
                label = f"{run} {year} {tenure}"
                published = bls_years[year]["published_thresholds"][tenure]
                ours_terms, bls_terms = terms(ours_band, tenure), terms(bls_band, tenure)
                for accounting in ACCOUNTINGS:
                    record = entry["home_internet"][accounting][tenure]
                    _close(record["ours_dollars"], ours_terms[accounting], f"our internet term, {accounting} {label}")
                    _close(record["bls_dollars"], bls_terms[accounting], f"BLS internet term, {accounting} {label}")
                    _close(
                        record["ours_percent_of_threshold"],
                        100 * record["ours_dollars"] / entry["with_in_kind"]["thresholds"][tenure],
                        f"our internet share, {accounting} {label}",
                    )
                    _close(
                        record["bls_percent_of_threshold"],
                        100 * record["bls_dollars"] / published,
                        f"BLS internet share, {accounting} {label}",
                    )
                    gaps = entry["level_gap_percent_of_bls"][accounting][tenure]
                    _close(
                        gaps["terms"]["internet"],
                        100 * (record["ours_dollars"] - record["bls_dollars"]) / published,
                        f"internet level term, {accounting} {label}",
                    )
                    _close(
                        gaps["total"],
                        entry["with_in_kind"]["gap_percent"][tenure],
                        f"level terms total, {accounting} {label}",
                    )
                    if run == "package":
                        shares[("ours", accounting)].append(record["ours_percent_of_threshold"])
                        shares[("bls", accounting)].append(record["bls_percent_of_threshold"])
    ours = [components["runs"]["package"]["years"][year]["with_in_kind"]["band"]["pooled"]["internet"] for year in YEARS]
    bls = [bls_years[year]["band"]["pooled"]["internet"] for year in YEARS]
    ratios = [a / b for a, b in zip(ours, bls, strict=True)]
    # Owners' spending under the CE's rented-dwelling summary, which the
    # Garner–Munoz runs keep: per owner without a mortgage in the band.
    kept = [
        components["runs"]["package_bls_definition"]["years"][year]["with_in_kind"]["band_pieces"][
            "owner_without_mortgage"
        ]["rent_and_rental_costs"]
        for year in YEARS
    ]

    def span(values: list[float]) -> tuple[float, float]:
        return (min(values), max(values))

    return {
        "bls_internet_share_range": span(shares[("bls", "other_spread")]),
        "bls_internet_row_share_range": span(shares[("bls", "other_separate")]),
        "our_internet_share_range": span(shares[("ours", "other_spread")]),
        "our_internet_row_share_range": span(shares[("ours", "other_separate")]),
        "our_internet_range": span(ours),
        "internet_ratio_range": span(ratios),
        "garner_munoz_owner_rent_range": span(kept),
    }


def _year_table(components: dict, figures: dict) -> dict:
    """BLS's and our band means in every threshold year: all imputed
    benefits per unit and rental assistance per renter."""
    out = {}
    for year in YEARS:
        bls = components["bls"]["years"][year]
        ours = components["runs"]["package"]["years"][year]["with_in_kind"]
        _close(mean(ours["imputed_total_by_implicate"]), ours["imputed_total"], f"imputed total implicate mean {year}")
        out[year] = {
            "bls_total": bls["imputed_total"],
            "bls_rent": bls["band"]["by_tenure"]["renter"]["rental_assistance"],
            "total": ours["imputed_total"],
            "rent": mean(ours["rental_assistance_per_renter_by_implicate"]),
        }
    for year, column in (("2022", 0), ("2025", 1)):
        _close(out[year]["total"], figures["amounts"]["package"]["imputed_total"][column], f"year table total {year}")
        _close(out[year]["rent"], figures["amounts"]["package"]["rental_assistance_per_renter"][column], f"year table rent {year}")
        _close(out[year]["bls_rent"], figures["amounts"]["bls"]["rental_assistance_per_renter"][column], f"year table BLS rent {year}")
    early = [out[year]["rent"] / out[year]["bls_rent"] - 1 for year in YEARS if int(year) <= 2023]
    figures_range = (100 * min(early), 100 * max(early))
    return {"years": out, "rent_excess_2019_2023": figures_range}


def published_standard_errors(data_dir: Path) -> dict[str, dict[str, float]]:
    """BLS's published threshold standard errors for 2019-2025 from the
    paper's own records: the revised 2019-2024 series and the 2025 workbook.
    The paper's checksum manifest covers both files."""
    series = json.loads((data_dir / "threshold_series.json").read_text())
    revised = series["series"][BLS_SERIES]["segments"][BLS_REVISED_SEGMENT]["years"]
    out = {
        year: {tenure: revised[year][tenure]["standard_error"] for tenure in TENURES}
        for year in YEARS
        if year in revised
    }
    out["2025"] = {
        tenure: json.loads((data_dir / "bls_2025_thresholds.json").read_text())["standard_errors"][tenure]
        for tenure in TENURES
    }
    _require(set(out) == set(YEARS), "BLS standard errors for every year")
    return out


def _replicate_variance(full: float, replicates: list[float]) -> float:
    """Standard BRR: squared deviations of the 44 replicate estimates from
    the full-sample estimate, summed and divided by 44 (BLS, "Standard Errors
    in the Consumer Expenditure Surveys")."""
    _require(len(replicates) == REPLICATES, f"{REPLICATES} replicates")
    return sum((value - full) ** 2 for value in replicates) / (REPLICATES * (1 - STANDARD_BRR) ** 2)


def _rubin(series: list[list[float]]) -> dict[str, float]:
    """Rubin's rules over implicates, each given as [full sample, replicates
    1-44]: T = U + (1 + 1/M) B, with Barnard and Rubin's degrees of freedom on
    the CE's 43 complete-data degrees of freedom."""
    m = len(series)
    _require(m >= 2, "at least two implicates")
    estimates = [values[0] for values in series]
    within = mean(_replicate_variance(values[0], values[1:]) for values in series)
    between = variance(estimates)
    total = within + (1 + 1 / m) * between
    fraction = (1 + 1 / m) * between / total if total > 0 else 0.0
    observed = COMPLETE_DATA_DF * (COMPLETE_DATA_DF + 1) * (1 - fraction) / (COMPLETE_DATA_DF + 3)
    df = 1 / (fraction**2 / (m - 1) + 1 / observed) if observed > 0 else 0.0
    return {
        "estimate": mean(estimates),
        "within_variance": within,
        "between_variance": between,
        "total_variance": total,
        "standard_error": math.sqrt(total),
        "fraction_missing_information": fraction,
        "df": df,
    }


def _check_combined(recomputed: dict[str, float], recorded: dict, label: str) -> None:
    for key in ("estimate", "within_variance", "between_variance", "standard_error", "fraction_missing_information", "df"):
        _close(recomputed[key], recorded[key], f"{key.replace('_', ' ')} {label}")


def uncertainty_figures(inputs: dict, published_se: dict[str, dict[str, float]]) -> dict:
    """Recompute, from the stored replicate thresholds, every standard error
    the prose reports, and check each against the receipt."""
    uncertainty, components = inputs["uncertainty"], inputs["components"]
    first, last = GROWTH_WINDOW
    figures: dict = {"runs": {}, "growth_window": GROWTH_WINDOW}
    for run in UNCERTAINTY_RUNS:
        entry = uncertainty["runs"][run]
        level_errors = {}
        ratios: dict = {"with_in_kind": {t: [] for t in TENURES}, "without_in_kind": {t: [] for t in TENURES}}
        for year in YEARS:
            record = entry["years"][year]
            replicates = record["replicates"]
            for tenure in TENURES:
                label = f"{run} {year} {tenure}"
                _close(record["bls"]["standard_errors"][tenure], published_se[year][tenure], f"BLS standard error {label}")
                with_stage = _rubin(replicates["with_in_kind"][tenure])
                _check_combined(with_stage, record["with_in_kind"][tenure], f"level with benefits {label}")
                without = replicates["without_in_kind"][tenure]
                without_se = math.sqrt(_replicate_variance(without[0], without[1:]))
                _close(without[0], record["without_in_kind"][tenure]["estimate"], f"level without benefits {label}")
                _close(without_se, record["without_in_kind"][tenure]["standard_error"], f"standard error without benefits {label}")
                level_errors[year, tenure] = {
                    "with": with_stage["standard_error"], "without": without_se,
                    "estimate": with_stage["estimate"], "bls": published_se[year][tenure],
                    "ratio": with_stage["standard_error"] / published_se[year][tenure],
                }
                for stage, se in (("with_in_kind", with_stage["standard_error"]), ("without_in_kind", without_se)):
                    ratio = se / published_se[year][tenure]
                    _close(ratio, record["ratio_to_bls_standard_error"][stage][tenure], f"ratio to BLS {stage} {label}")
                    ratios[stage][tenure].append(ratio)
        start, end = entry["years"][first]["replicates"], entry["years"][last]["replicates"]
        growth = entry["growth"][f"{first}-{last}"]["stage_change_points"]
        stage_change = {}
        for tenure in TENURES:
            label = f"{run} {first}-{last} {tenure}"
            # Replicate r of each window shares one replicate weight, so the
            # growth replicates pair them index by index.
            without_growth = [
                _growth(a, b) for a, b in zip(start["without_in_kind"][tenure], end["without_in_kind"][tenure], strict=True)
            ]
            changes = [
                [_growth(a, b) - w for a, b, w in zip(early, late, without_growth, strict=True)]
                for early, late in zip(start["with_in_kind"][tenure], end["with_in_kind"][tenure], strict=True)
            ]
            combined = _rubin(changes)
            _check_combined(combined, growth[tenure], f"stage change {label}")
            # The prose states the change in growth of the mean thresholds,
            # as the component receipt records it.
            change = components["runs"][run]["growth_2022_2025"]["by_tenure"][tenure]["stage_change_points"]
            _close(change, growth[tenure]["from_mean_thresholds"], f"stage change of mean thresholds {label}")
            stage_change[tenure] = {
                "change": change,
                "standard_error": combined["standard_error"],
                "standard_errors_from_zero": abs(change) / combined["standard_error"],
                "implicate_variance_share": combined["fraction_missing_information"],
            }
        figures["runs"][run] = {
            "level_errors": level_errors,
            "level_ratio_range": {
                stage: {tenure: (min(values), max(values)) for tenure, values in by_tenure.items()}
                for stage, by_tenure in ratios.items()
            },
            "stage_change": stage_change,
            **_amount_and_lift_errors(entry, run),
        }
    patterns = uncertainty["checks"]["half_sample_patterns"]["quarters_with_changes"]
    figures["half_sample_changes"] = {
        quarter: record["share_keeping_pattern"] for quarter, record in patterns.items()
    }
    return figures


def _amount_and_lift_errors(entry: dict, run: str) -> dict:
    """Standard errors of the band amounts in each year and of their
    2022-2025 rises, and of the benefits' lift to each year's threshold,
    from the stored replicates. Replicate r of every window shares one
    replicate weight, so rises and lifts pair replicates index by index."""
    first, last = GROWTH_WINDOW
    amounts = {}
    for year in YEARS:
        record = entry["years"][year]
        amounts[year] = {}
        for name in AMOUNTS:
            combined = _rubin(record["replicates"]["amounts"][name])
            _check_combined(combined, record["amounts"][name], f"{name} {run} {year}")
            amounts[year][name] = combined
    rises = {}
    for name in AMOUNTS:
        series = [
            [b - a for a, b in zip(early, late, strict=True)]
            for early, late in zip(
                entry["years"][first]["replicates"]["amounts"][name],
                entry["years"][last]["replicates"]["amounts"][name],
                strict=True,
            )
        ]
        combined = _rubin(series)
        _check_combined(combined, entry["amount_rise_2022_2025"][name], f"{name} rise {run}")
        rises[name] = combined
    lifts = {tenure: {} for tenure in TENURES}
    for year in YEARS:
        replicates = entry["years"][year]["replicates"]
        for tenure in TENURES:
            series = [
                [_growth(w, v) for w, v in zip(replicates["without_in_kind"][tenure], draw, strict=True)]
                for draw in replicates["with_in_kind"][tenure]
            ]
            combined = _rubin(series)
            _check_combined(combined, entry["years"][year]["in_kind_lift_percent"][tenure], f"lift {run} {year} {tenure}")
            lifts[tenure][year] = combined
    return {"amounts": amounts, "amount_rises": rises, "lifts": lifts}


CELLS = tuple((year, tenure) for year in YEARS for tenure in TENURES)


def _summary(levels, published):
    gaps = {cell: _growth(published[cell], value) for cell, value in levels.items()}
    return {
        "levels": levels, "gaps": gaps, "mad": mean(map(abs, gaps.values())),
        "above": sum(g > 0 for g in gaps.values()), "mean": mean(gaps.values()),
    }


def switch_figures(components, published):
    """Changes in points of BLS's threshold, over just the cells tested."""
    item, runs = components["item_level"], components["runs"]
    _check_alternative_coverage(item)
    figures = {}
    for spec in replication_text.ALTERNATIVES:
        kind, name = key = spec["key"]
        base = DEFINITION_RUN if kind == "definition_run_apparel" else MAIN_RUN
        if kind == "run":
            variant = runs[name]
        elif kind == "definition_run_apparel":
            variant = item[kind]["variants"][name]
        else:
            variant = item[kind][name]
        recent = name == "food_all_quarters"
        _require(spec["cells"] == ("2024-2025" if recent else "all"), f"alternative years {key}")
        levels, shifts = {}, {}
        for y, t in CELLS:
            if recent and y not in ("2024", "2025"):
                continue
            changed = variant["years"][y]["with_in_kind"]
            level = changed["thresholds"][t] if kind == "run" else changed[t]
            original = runs[base]["years"][y]["with_in_kind"]["thresholds"][t]
            levels[y, t] = level
            shifts[y, t] = 100 * (level - original) / published[y, t]
        figures[key] = dict(
            _summary(levels, published), shifts=shifts,
            unmoved=all(row.get("records_tagged_unlike_main") == 0 for row in variant["years"].values())
            and all(abs(s) < 1e-9 for s in shifts.values()),
        )
    return figures


def path_figures(components, published):
    """Appendix A alone starts with the broad run."""
    path, previous = {}, None
    cumulative = components["item_level"]["cumulative"]["years"]
    for _, key in replication_text.PATH_ROWS:
        if key[0] == "run":
            years = components["runs"][key[1]]["years"]
            levels = {(y, t): years[y][key[2]]["thresholds"][t] for y, t in CELLS}
        else:
            levels = {(y, t): cumulative[y][key[1]]["with_in_kind"][t] for y, t in CELLS}
        row = _summary(levels, published)
        if previous is not None:
            row["effects"] = {c: _growth(previous[c], levels[c]) for c in CELLS}
        path[key] = row
        previous = levels
    return path


def replication_figures(components):
    """Rebuild levels, signed gaps, stage effects and term totals for the article."""
    published = {(y, t): components["bls"]["years"][y]["published_thresholds"][t] for y, t in CELLS}
    runs = {}
    for run in (MAIN_RUN, DEFINITION_RUN):
        years = components["runs"][run]["years"]
        runs[run] = {}
        previous = None
        for stage in STAGES:
            levels = {(y, t): years[y][stage]["thresholds"][t] for y, t in CELLS}
            result = _summary(levels, published)
            if previous is not None:
                result["effects"] = {c: _growth(previous[c], levels[c]) for c in CELLS}
            previous = levels
            runs[run][stage] = result

    terms = {}
    names = [name for _, group in replication_text.TERM_ROWS for name in group]
    for y, t in CELLS:
        row = components["runs"][MAIN_RUN]["years"][y]["level_gap_percent_of_bls"]["other_separate"][t]
        _require(sorted(names) == sorted(row["terms"]), f"gap term coverage {y} {t}")
        _same(sum(row["terms"].values()), row["total"], f"gap term sum {y} {t}")
        # The terms subtract the threshold reconstructed from the BLS
        # shares. Add back its recorded dollar residual, scaled to points
        # of the published threshold, before testing against the direct gap.
        residual = components["bls"]["years"][y]["checks"]["threshold_error_dollars"][t]
        direct = runs[MAIN_RUN]["with_in_kind"]["gaps"][y, t]
        _same(row["total"] + 100 * residual / published[y, t], direct, f"total gap {y} {t}")
        terms[y, t] = {
            label: sum(row["terms"][k] for k in group) for label, group in replication_text.TERM_ROWS
        }
        terms[y, t]["Total gap"] = row["total"]

    return {
        "published": published, "runs": runs, "terms": terms,
        "alternatives": switch_figures(components, published),
    }


def check_receipt_pins(data_dir: Path) -> None:
    """Each receipt's bytes and calculator commit match ``RECEIPT_PINS``.
    The guard runs this after every consistency check, so an edit those
    checks catch fails with their label first."""
    provenance = json.loads((data_dir / PROVENANCE).read_text())
    _require(set(RECEIPT_PINS) == set(INKIND_FILES) - {PROVENANCE}, "pins cover exactly the three receipts")
    for name, (digest, commit) in RECEIPT_PINS.items():
        _require(_sha256(data_dir / name) == digest, f"{name} matches the SHA-256 pinned in inkind_inputs.py")
        _require(
            provenance["artifacts"][f"data/inkind/{name}"]["calculator_commit"] == commit,
            f"{name} comes from the calculator commit pinned in inkind_inputs.py",
        )


def article_statistics(components, figures, errors):
    """Additional cell selections for figures quoted outside Appendix A."""
    main = figures["runs"][MAIN_RUN]
    overall = main["with_in_kind"]
    published = figures["published"]
    mortgage, outright, renter = TENURES
    cumulative = components["item_level"]["cumulative"]["years"]
    joint, food, spread = [], [], []
    for y, t in CELLS:
        path = cumulative[y]
        sample = path["sample"]["with_in_kind"][t]
        joint.append(100 * (sample - path["home_equity"]["with_in_kind"][t]) / published[y, t])
        food.append(_growth(sample, path["food_at_home"]["with_in_kind"][t]))
        year = components["runs"][MAIN_RUN]["years"][y]["with_in_kind"]
        sd = stdev(draw[t] for draw in year["thresholds_by_implicate"])
        _same(sd, year["between_implicate_sd"][t], f"between-implicate SD {y} {t}")
        spread.append(100 * sd / published[y, t])

    shifts = {key: alt["shifts"] for key, alt in figures["alternatives"].items()}
    switches = {name: values for (kind, name), values in shifts.items() if kind == "leave_one_out"}
    largest = {key: max(map(abs, values.values())) for key, values in shifts.items()}
    cutoff = 0.10
    _require(all(
        t == outright for key, values in shifts.items() for (y, t), value in values.items()
        if abs(value) == largest[key] and abs(value) > cutoff
    ), "largest absolute shift above 0.10 points is for owners without mortgages")
    for name, y, sign in (("other_lodging_kept", "2020", 1), ("food_all_quarters", "2024", -1),
                          ("tenure5_excluded", "2020", 1)):
        values = switches[name]
        _require(sign * values[y, outright] == max(map(abs, values.values())), f"shift extreme {name} {y}")

    terms = figures["terms"]
    shelter = {cell: row["Shelter"] for cell, row in terms.items()}
    _require(min(shelter, key=shelter.get) == ("2020", outright)
             and max(shelter, key=shelter.get) == ("2024", renter), "shelter extremes")
    gaps = {t: {y: overall["gaps"][y, t] for y in YEARS} for t in TENURES}
    _require([y for y, g in gaps[outright].items() if g >= 0] == ["2023"], "six shortfalls without mortgage")
    levels = errors["level_errors"]
    return {
        "gaps": gaps,
        "joint": joint,
        "food": food,
        "spread": spread,
        "shifts": shifts,
        "switches": switches,
        "cutoff": cutoff,
        "largest": max(largest.values()),
        "utilities": max(largest["leave_one_out", name] for name in ("renter_utilities_garner2021", "cross_tenure_kept")),
        "terms": {label: [terms[c][label] for c in CELLS] for label, _ in replication_text.TERM_ROWS},
        "our_rent": [errors["amounts"][y]["rental_assistance_per_renter"]["estimate"] for y in ("2019", "2025")],
        "bls_rent": [components["bls"]["years"][y]["band"]["by_tenure"][renter]["rental_assistance"]
                     for y in ("2019", "2025")],
        "se": [row["with"] for row in levels.values()],
        "relative_se": [100 * row["with"] / row["estimate"] for row in levels.values()],
        "ratios": {t: [levels[y, t]["ratio"] for y in YEARS] for t in TENURES},
        "lift_ratios": {t: [v["estimate"] / v["standard_error"] for v in errors["lifts"][t].values()]
                        for t in TENURES},
    }


def method_claims(components):
    """Reconcile the CE windows, count unit-quarters and read the two pooled bands."""
    from decimal import Decimal, ROUND_HALF_UP

    item = components["item_level"]
    counts = item["utility_code_42_counts"]
    windows = {}
    for year in YEARS:
        mtbi = item["definition_check"][year]["mtbi_items"]
        # From (T-5)Q2 through TQ1, with Q1 at offset zero.
        quarters = [f"{q // 4}Q{q % 4 + 1}" for q in range(4 * (int(year) - 5) + 1, 4 * int(year) + 1)]
        _require(
            mtbi["quarters"] == quarters
            and not mtbi["allowed_exceptions"]
            and 0 <= mtbi["largest_unit_gap_dollars"] <= mtbi["tolerance_dollars"] == 0.005,
            f"MTBI reproduces FMLI within half a cent in the {year} window",
        )
        # The calculator records the apparel summary's reconciliation separately.
        _require(
            all(0 <= mtbi["apparel"][field] <= mtbi["tolerance_dollars"]
                for field in ("largest_unit_gap_dollars", "largest_other_apparel_gap_dollars")),
            f"MTBI reproduces FMLI's apparel within half a cent in the {year} window",
        )
        windows[year] = set(quarters)
    all_quarters = sorted(set.union(*windows.values()))
    _require(counts["quarters"] == all_quarters, "code 42 counts cover all CE quarters")
    length = len(windows[YEARS[0]])
    overlap = length - 4
    _require(
        all(len(windows[a] & windows[b]) == overlap for a, b in zip(YEARS, YEARS[1:])),
        "consecutive CE windows share all but four quarters",
    )
    total = counts["unit_quarters"]
    coded = counts["unit_quarters_with_a_utility_record_coded_42"]
    rent_free = counts["rent_free_unit_quarters_with_a_utility_record_coded_42"]
    rent_count, rent_total = f"{coded['rent_free']:,}", f"{total['rent_free']:,}"
    neither = f"{rent_free['no_utility_coded_43_or_40']:,}"
    other_count, other_total = f"{coded['owners_and_renters']:,}", f"{total['owners_and_renters']:,}"
    rent_phrase = (
        f"From {all_quarters[0]} through {all_quarters[-1]}, rent-free units report a utility coded 42 "
        f"in {rent_count} of {rent_total} unit-quarters"
    )
    grocery = item["grocery_allocation_check"]["quarters"]
    _require(
        grocery == ["2023Q2", "2023Q3", "2023Q4", "2024Q1"]
        and item["item_steps"]["food_at_home"] == "from_2024q2",
        "food-at-home quarters",
    )
    prepared, share, first = _summary_food(components)
    food_summary = (
        f"For {grocery[0]} through {grocery[-1]}, BLS builds that summary as {share} percent of UCC 790210 plus UCC {prepared}"
    )
    food_items = (
        f"{food_summary} [@cepumddictionary; @blspumderrata2023food]. From {first}, when the grocery summary "
        "replaces it, we build food at home the same way from the item records. We read that formula as "
        f"continuing after {grocery[-1]}, so we count {prepared} at full value from {first}"
    )
    grocer = f"{share} percent of FMLI's grocery summary, which includes UCC {prepared}"
    published_food = f"From {first}, we take food at home as {grocer}"
    path_food = f"At every stage before the last, we take food at home from {first} as {grocer}"
    food_methods = (
        f"BLS's methods page says that since April {grocery[0][:4]}, BLS has asked CE respondents about food "
        f"and nonfood groceries together. It says that for its {YEARS[-2]} and {YEARS[-1]} thresholds, BLS derives "
        f"food at home as {share} percent of item code 790210"
    )
    # spm_equivalence_scale: the single-parent numerator base is
    # 1.8 + 0.5 * (children - 1), normalized by the 2A2C reference scale.
    parent, reference = 1.8 + 0.5 * (2 - 1), 2 + 0.5 * 2
    example = (
        f"For example, one adult with two children has $q(1,2)={parent}^{{0.7}}/{reference:g}^{{0.7}}$, "
        "while $q(2,2)=1$. Census sets the scale for two adults without children at $e(2,0)=1.41$"
    )
    # apparel_uccs at the ITEM_RULES fingerprint adds suits outside the
    # summary from 2021Q2 and takes 2025Q1's groupings from 2024.
    for year, quarters in windows.items():
        apparel = item["definition_check"][year]["mtbi_items"]["apparel"]
        _require(
            (apparel["records_outside_summary"].get("360110", 0) > 0) == (max(quarters) >= "2021Q2"),
            f"men's suits outside FMLI's summary {year}",
        )
    suits = "From 2021Q2, the summary holds three UCCs alone. It omits men's suits (UCC 360110)"
    groupings = f"We read {all_quarters[-1]} with the 2024 groupings"
    items = [
        (str(length), f"we pool the {length} quarters BLS pools"),
        (str(overlap), f"consecutive targets share {overlap} of their {length} quarters"),
        (str(len(all_quarters)), f"In all {len(all_quarters)} quarters, the totals match the summaries "
                                 "for every unit within half a cent"),
        (rent_count, rent_phrase),
        (rent_total, rent_phrase),
        (neither, f"In {neither} of those {rent_count}, the unit reports no utility coded 43 or 40"),
        (other_count, f"Owners and renters report a utility coded 42 in {other_count} of {other_total} unit-quarters"),
        (other_total, f"of {other_total} unit-quarters"),
        (share, food_summary),
        (share, food_items),
        (first, food_items),
        ("every", "For every unit but rent-free ones, we also remove records for a property the unit neither "
                  "owns nor rents"),
        ("Unless", "Unless a record's property code marks the current home, we also remove what owners report "
                   "under rent and renter-utility codes and what renters report under owned-home codes"),
        ("2024Q2", "We apply that cross-tenure rule neither to rent-free units nor to the four housing items "
                   "with no property code that the CE added in 2024Q2"),
        ("2021Q2", suits),
        ("360110", suits),
        (all_quarters[-1], groupings),
        ("2024", groupings),
    ]
    for year, prefix in (("2024", "Those quarters make up"), ("2025", "thresholds and")):
        affected = sum(quarter >= "2023Q2" for quarter in windows[year])
        items.append((str(affected), f"{prefix} {affected} of the {length} behind the {year} thresholds"))

    def internet_range(years):
        amounts = [years[year]["band"]["pooled"]["internet"] for year in YEARS]
        return tuple(str(Decimal(str(v)).quantize(Decimal(1), rounding=ROUND_HALF_UP)) for v in (min(amounts), max(amounts)))

    main = components["runs"][MAIN_RUN]["years"]
    low, high = internet_range({year: main[year]["with_in_kind"] for year in YEARS})
    bls_low, bls_high = internet_range(components["bls"]["years"])
    internet_means = (
        rf"Across the seven target years, we estimate mean home internet spending of \${low} to \${high} "
        rf"per unit in our band, against \${bls_low} to \${bls_high} in BLS's band"
    )
    internet_rows = (
        f'We use the one that holds equal dollars across tenures: "OOP Internet" through {YEARS[-2]} '
        f'and "Total Internet Share" in {YEARS[-1]}'
    )
    bound = f"{BLS_IDENTITY_TOLERANCE_DOLLARS:.5f}"
    identities = (
        rf"BLS's published shares, thresholds and tenure shares satisfy both identities within \${bound} "
        f"in every year from {YEARS[0]} to {YEARS[-1]}"
    )
    owned, rented = VACATION_FUELS
    fuels = (
        f"FMLI's vacation-home utility summaries omit coal, wood and other fuels (UCCs {owned} and {rented}), "
        "so we also keep those fuels for vacation homes"
    )
    return {
        "definitions": [(value, food_methods) for value in (grocery[0][:4], YEARS[-2], YEARS[-1], share, "790210")],
        "unit": [
            ("1.41", r"\begin{cases} 1, & A=1,\ C=0,\\ 1.41, & A=2,\ C=0"),
            (str(parent), example),
            ("1.41", example),
        ],
        "items": items,
        "benefits": [
            ("FCSUti", "BLS adds home internet service expenditures to FCSUti, outside shelter and utilities"),
            (str(INTERNET_UCC), f"We sum each unit's MTBI records under UCC {INTERNET_UCC}, computer information services"),
            ("four", "and multiply the three-month total by four, as we do for every component"),
            *((value, internet_means) for value in (low, high, bls_low, bls_high)),
        ],
        "published-run": [
            ("remove", "we start from each unit's FMLI summaries. From them, we remove rent and meals received "
                       "as pay, other lodging, and vacation homes' mortgage principal and utilities"),
            ("remove", "For vacation-home utilities, we remove owners' summaries for owned and rented vacation "
                       "homes and renters' summaries for rented ones alone"),
            *((code, fuels) for code in VACATION_FUELS),
            *((value, published_food) for value in (first, share, prepared)),
        ],
        "path": [
            ("restrict", "From the written-definition stage through the cross-tenure stage, we count renters' "
                         "utilities at every property but a rented vacation home, and at the current-residence "
                         "stage we restrict them to the current residence"),
            *((value, path_food) for value in (first, share, prepared)),
        ],
        "terms": [
            (YEARS[-2], internet_rows),
            (YEARS[-1], internet_rows),
            ("subtract", "We treat that row as including broadband subsidies and subtract them to recover home internet spending"),
            ("less", "With the Other share kept separate, we read BLS's home internet share for a tenure as that "
                     "row less the tenure's own broadband row"),
            ("add", "For broadband subsidies, we use each tenure's own mean on both sides. On each side, we therefore "
                    "add the band's mean broadband subsidy less the tenure's own to the home internet term"),
            *((value, identities) for value in (bound, YEARS[0], YEARS[-1])),
        ],
        "band": [
            ("47", "an inclusive 47th–53rd percentile band"),
            ("53", "an inclusive 47th–53rd percentile band from the midpoint"),
            (str(ANCHOR_SHARE), f"formula of @sec-national with $s={ANCHOR_SHARE}$"),
        ],
        "national": [
            ("47", "survey-weighted 47th–53rd percentile band"),
            ("53", "survey-weighted 47th–53rd percentile band of reference-unit FCSUti"),
            ("1.2", r"B_{T,h}=s\left(1.2\,\overline{FCSUti}_{E}"),
            ("1.2", "BLS multiplies the pooled FCSUti mean by 1.2 to allow for other basic goods and services"),
            (str(ANCHOR_SHARE), f"BLS sets $s$ at {ANCHOR_SHARE} in the corrected series"),
        ],
    }
