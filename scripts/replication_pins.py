"""Section-local figure registry. Each token is tied to the phrase that gives it meaning."""

import re
from decimal import Decimal, ROUND_HALF_UP

from inkind_inputs import (
    CELLS, DEFINITION_RUN, MAIN_RUN, REPLICATES, SHARED_IMPUTED, SHELTER_UTILITY_IMPUTED,
    TENURES, YEARS, article_statistics, method_claims,
)


def number(value, digits=2, signed=False):
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return format(rounded, ("+" if signed else "") + f",.{digits}f").replace("-", "−")


def bounds(values, *, signed=False, decline=False, digits=2):
    lo, hi = min(values), max(values)
    if decline:
        lo, hi = -hi, -lo
    if signed:
        if not lo < 0 < hi:
            raise ValueError("expected shifts of both signs")
    elif not lo > 0:
        raise ValueError("range contradicts the stated direction")
    return number(lo, digits, signed), number(hi, digits, signed)


def gap_bounds(gaps):
    lo, hi = min(gaps), max(gaps)
    if not lo < 0 < hi:
        raise ValueError("thresholds must range from below to above BLS's")
    return number(-lo), number(hi)


def half_sample_pairs(uncertainty):
    """Each change is keyed by the second quarter of two consecutive interviews."""
    changes = uncertainty["checks"]["half_sample_patterns"]["quarters_with_changes"]
    pairs = []
    for after, record in sorted(changes.items()):
        if not re.fullmatch(r"\d{4}Q[1-4]", after) or not 0 <= record["share_keeping_pattern"] < 0.5:
            raise ValueError(f"most units must change replicate patterns in {after}")
        year, quarter = map(int, after.split("Q"))
        before = f"{year}Q{quarter - 1}" if quarter > 1 else f"{year - 1}Q4"
        pairs.append((before, after))
    if len(pairs) != 2:
        raise ValueError("expected two pairs of interviews with changed replicate weights")
    return pairs


def uncertainty_claims(tie, uncertainty, components):
    section = "standard-errors"
    fixed = uncertainty["method"]["held_fixed"]
    if ("the CPI series and BLS's FCSUti index" not in fixed
            or "each implicate's imputed in-kind amounts, as the full-sample imputation drew them" not in fixed):
        raise ValueError("price factors and imputed amounts must be held fixed across replicates")
    tie(section, "We apply BLS's published FCSUti index in {} replicate and hold each implicate's imputed amounts fixed",
        "every")
    pairs = half_sample_pairs(uncertainty)
    windows = components["item_level"]["definition_check"]
    targets = uncertainty["targets"]
    if list(map(str, targets)) != list(YEARS):
        raise ValueError("replicate targets must cover the CE windows")
    affected = set()
    for before, after in pairs:
        years = [y for y in targets if {before, after} <= set(windows[str(y)]["mtbi_items"]["quarters"])]
        if not years:
            raise ValueError(f"no threshold window spans {before} and {after}")
        affected.update(years)
    if sorted(affected) != list(range(min(affected), max(affected) + 1)):
        raise ValueError("affected threshold windows must be consecutive")
    tie(section, "For most units interviewed in both {} and {}, or in both {} and {}, "
        "BLS leaves a different set of replicate weights blank in the two quarters. "
        "For the {} thresholds, whose windows span at least one of those pairs, "
        "we can therefore miss part of the correlation between a unit's interviews",
        *pairs[0], *pairs[1], f"{min(affected)}–{max(affected)}")


def article_claims(inputs, figures, errors, count_word):
    """Only the two comparison runs and explicit alternatives feed the body."""
    components = inputs["components"]
    claims = method_claims(components)

    def tie(section, template, *values):
        phrase = template.format(*values)
        claims.setdefault(section, []).extend((value, phrase) for value in values)

    method = inputs["replication"]["in_kind_methodology"]
    benefits = method["components"]
    if sorted(benefits) != sorted(SHARED_IMPUTED + SHELTER_UTILITY_IMPUTED):
        raise ValueError("imputation components must match the five benefits in the accounting")
    programs = count_word(len(benefits))
    draws = count_word(method["implicates"])
    for section in ("abstract", "intro"):
        tie(section, "impute the {} in-kind benefits BLS adds to spending", programs)
    tie("benefits", "We follow BLS's methods page in imputing the {} benefits", programs)
    tie("benefits", "We draw {} implicates, each with fresh model parameters", draws)
    tie("published-run", "We add home internet and the {} imputed benefits", programs)

    mortgage, outright, renter = TENURES
    main, published = figures["runs"][MAIN_RUN], figures["runs"][DEFINITION_RUN]
    result, comparison = main["with_in_kind"], published["with_in_kind"]
    gap = gap_bounds(result["gaps"].values())
    stats = article_statistics(components, figures, errors)
    count = str(len(CELLS))
    for section in ("abstract", "intro", "main"):
        baseline = "the ones BLS publishes" if section == "intro" else "BLS's published thresholds"
        tie(section, f"thresholds range from {{}} percent below {baseline} to {{}} percent above them",
            *gap)
        tie(section, "Across " + ("the" if section == "main" else "all") + " {} tenure-years", count)
        tie(section, "mean absolute deviation of {} percent", number(result["mad"]))
    tie("abstract", "rebuild its {} thresholds", f"{YEARS[0]}–{YEARS[-1]}")
    tie("abstract", "since April {}", "2023")
    tie("abstract", "BLS's {} definitions paper", "2021")
    if not result["mean"] < 0:
        raise ValueError("main thresholds must trail BLS's on average")
    tie("intro", "Ours exceed BLS's in {} of the {} cells and trail them by {} percent on average",
        str(result["above"]), count, number(-result["mean"]))
    for section in ("intro", "main"):
        context = " in every cell," if section == "intro" else ""
        tie(section, "With out-of-pocket spending alone, our thresholds fall short of BLS's" + context
            + " by {} to {} percent", *bounds(main["without_home_internet"]["gaps"].values(), decline=True))
        tie(section, "When we add home internet, our thresholds rise by {} to {} percent",
            *bounds(main["without_in_kind"]["effects"].values()))
        tie(section, "the imputed benefits, they rise by a further {} to {} percent", *bounds(result["effects"].values()))
    for section in ("intro", "published-run"):
        tie(section, "thresholds exceed BLS's in all {} cells, by {} to {} percent", str(comparison["above"]),
            *bounds(comparison["gaps"].values()))
        tie(section, "mean absolute deviation of {} percent", number(comparison["mad"]))
    for section in ("intro", "published-run", "discussion"):
        subject = "thresholds" if section == "discussion" else "every threshold"
        tie(section, "we lower " + subject + " by {} to {} points", *bounds(stats["joint"], decline=True))

    switches = stats["switches"]
    food = switches["food_all_quarters"]
    pools = sorted({y for y, _ in food})
    food_high = -min(food.values())
    lodging = max(switches["other_lodging_kept"].values())
    if lodging != stats["largest"] or not 0 < food_high <= lodging:
        raise ValueError("keeping other lodging must give the largest shift")
    tie("intro", "We estimate the largest shift when we keep other lodging, which BLS documents as excluded: "
        "the 2020 threshold for owners without mortgages rises by {} points of BLS's threshold", number(lodging))
    tie("intro", "the 2024 threshold falls by {} points when we apply the {} percent food rule "
        "to every quarter of the {} and {} pools", number(food_high), "80", *pools)
    tie("intro", "The tenure's 2020 threshold rises by {} points when we exclude rent-free units",
        number(max(switches["tenure5_excluded"].values())))
    tie("discussion", "we estimate shifts of up to {} points of BLS's threshold", number(food_high))
    tie("discussion", "quarters the {} percent food rule covers", "80")

    gaps = stats["gaps"]
    tie("main", "renter thresholds exceed BLS's in every year, by {} to {} percent", *bounds(gaps[renter].values()))
    tie("main", "mortgage trail BLS's in every year, by {} to {} percent", *bounds(gaps[mortgage].values(), decline=True))
    short = [g for g in gaps[outright].values() if g < 0]
    if not gaps[outright]["2023"] > 0:
        raise ValueError("owners without mortgages must exceed BLS's threshold in 2023")
    tie("main", "fall short of BLS's by {} to {} percent in {} years and exceed BLS's by {} percent in 2023",
        *bounds(short, decline=True), count_word(len(short)), number(gaps[outright]["2023"]))
    order = (renter, mortgage, outright)
    tie("main", r"in {} we estimate thresholds of \${} for renters, \${} for owners with a mortgage and "
        r"\${} for owners without one, against BLS's \${}, \${} and \${}", YEARS[-1],
        *(number(levels[YEARS[-1], t], 0) for levels in (result["levels"], figures["published"]) for t in order))
    tie("main", "still fall short by {} to {} percent", *bounds(main["without_in_kind"]["gaps"].values(), decline=True))
    tie("main", "Across the {} implicates, we estimate standard deviations of {} to {} points",
        draws, *bounds(stats["spread"]))
    tie("published-run", "thresholds fall short of BLS's by {} to {} percent in every cell",
        *bounds(published["without_home_internet"]["gaps"].values(), decline=True))
    tie("published-run", "from 2024Q2, thresholds change by {} to {} percent", *bounds(stats["food"], signed=True))

    section = "alternatives"
    tie(section, "we estimate a largest shift of {} points of BLS's threshold, which exceeds the main run's "
        "largest gap of {} percent", number(stats["largest"]), number(max(map(abs, result["gaps"].values()))))
    exclusions = ("other_lodging_kept", "home_equity_kept", "vacation_kept", "pay_kept")
    tie(section, "When we reverse any of BLS's {} documented exclusions, every threshold rises: "
        "by {} to {} points when we keep other lodging, {} to {} for home-equity loans and lines, "
        "{} to {} for vacation homes, and {} to {} for meals and rent received as pay",
        count_word(len(exclusions)), *(v for key in exclusions for v in bounds(switches[key].values())))
    tie(section, "in place of BLS's published FCSUti index, thresholds shift by {} to {} points",
        *bounds(stats["shifts"]["run", "package_item_level"].values(), signed=True))
    tie(section, "quarters the {} percent food rule covers. In the main run, the rule covers quarters from "
        "April 2023 only. When we apply it to every quarter of the {} and {} pools, those {} thresholds fall "
        "by {} to {} points", "80", *pools, count_word(len(food)), *bounds(food.values(), decline=True))
    tie(section, "Thresholds rise by {} to {} points when we ignore property codes for tenure codes 1–4 "
        "and by {} to {} when we keep former homes",
        *bounds(switches["current_residence_off"].values()), *bounds(switches["former_home_kept"].values()))
    tie(section, "They shift by {} to {} when we keep other property and by {} to {} when we keep cross-tenure items",
        *bounds(switches["other_property_kept"].values(), signed=True),
        *bounds(switches["cross_tenure_kept"].values(), signed=True))
    tie(section, "They shift by {} to {} when we count renters' utilities at every property but a rented vacation home",
        *bounds(switches["renter_utilities_garner2021"].values(), signed=True))
    tie(section, "Thresholds rise by {} to {} points when we exclude them", *bounds(switches["tenure5_excluded"].values()))
    tie(section, "and shift by {} to {} points when we count them as renters", *bounds(switches["tenure5_renter"].values(), signed=True))
    for where in ("alternatives", "terms"):
        tie(where, "with men's suits from 2021Q2, the main run's thresholds rise by {} to {} points",
            *bounds(switches["apparel_groupings"].values()))
    tie(section, "in the published-definitions run, where we also take clothing from FMLI's apparel summary, "
        "its thresholds rise by {} to {} points", *bounds(stats["shifts"]["definition_run_apparel", "apparel_groupings"].values()))
    tie(section, "Thresholds fall by {} to {} points when we drop records", *bounds(switches["unresolved_property_dropped"].values(), decline=True))
    tie(section, "They shift by {} to {} points when we use FMLI's adult and child counts",
        *bounds(switches["unit_rule_fmli"].values(), signed=True))
    tie(section, "Whenever we estimate a shift above {} points under an alternative, we estimate the largest one "
        "for owners without mortgages", number(stats["cutoff"]))

    section = "terms"
    other = components["accountings"]["other_separate"]
    if not other.startswith("0.2 FCSUti forms its own 'other' term"):
        raise ValueError("separate Other share must use 0.2 of FCSUti")
    coefficient = other.split()[0]
    tie(section, r"+\overline{{SU}}_{{E,h}}+{}\,\overline{{FCSUti}}_E", coefficient)
    tie(section, r"BLS publishes the share of ${}\,\overline{{FCSUti}}_E$ as a separate Other share", coefficient)
    tie(section, "Our clothing spending falls short of BLS's in every cell, by {} to {} points",
        *bounds(stats["terms"]["Clothing"], decline=True))
    tie(section, "Our school lunch values fall short of BLS's by {} to {} points", *bounds(stats["terms"]["School lunch"], decline=True))
    rent = [figures["terms"][y, renter]["Rental assistance"] for y in ("2019", "2025")]
    if not min(rent) > 0 or not stats["bls_rent"][1] > stats["bls_rent"][0]:
        raise ValueError("rental assistance must exceed BLS's and BLS's amount must rise")
    tie(section, "our rental assistance exceeds BLS's by {} points of BLS's threshold in 2019 and {} points in 2025",
        *(number(v) for v in rent))
    tie(section, r"rental assistance of \${} per renter in the band for 2019 and \${} for 2025",
        *(number(x, 0) for x in stats["our_rent"]))
    tie(section, r"BLS's amount rises from \${} to \${}", *(number(x, 0) for x in stats["bls_rent"]))
    tie(section, "Our shelter terms range from {} points for owners without mortgages in 2020 to {} points for renters in 2024",
        *bounds(stats["terms"]["Shelter"], signed=True))

    section = "standard-errors"
    tie(section, "CE's {} replicate weights [@blscese; @spmcalculator2026se]", str(REPLICATES))
    tie(section, "CE's {} replicate weights, and Garner and Gudrais", str(REPLICATES))
    tie(section, r"standard errors of \${} to \${}, or {} to {} percent of our thresholds",
        *bounds(stats["se"], digits=0), *bounds(stats["relative_se"]))
    tie(section, "Ours equal {} to {} times BLS's published standard errors for renters, "
        "{} to {} times for owners with a mortgage, and {} to {} times for owners without one",
        *(v for t in order for v in bounds(stats["ratios"][t])))
    tie(section, "When we add the benefits, each threshold rises by {} to {} standard errors for renters, "
        "{} to {} for owners with a mortgage, and {} to {} for owners without one",
        *(v for t in order for v in bounds(stats["lift_ratios"][t], digits=1)))
    uncertainty_claims(tie, inputs["uncertainty"], components)
    return claims


def path_claims(path):
    """The broad run contributes prose figures only in Appendix A."""
    start = path["run", "fcsuti", "without_home_internet"]
    broad = path["cumulative", "broad"]
    pairs = []

    def tie(template, *values):
        pairs.extend((value, template.format(*values)) for value in values)

    tie("our thresholds range from {} percent below BLS's to {} percent above them", *gap_bounds(start["gaps"].values()))
    tie("mean absolute deviation of {} percent", number(start["mad"]))
    tie("When we add both, our thresholds exceed BLS's in all {} cells, by {} to {} percent",
        str(broad["above"]), *bounds(broad["gaps"].values()))

    def declines(*stages):
        return [value for name in stages for value in bounds(path["cumulative", name]["effects"].values(), decline=True)]

    tie("Thresholds fall by {} to {} percent when we apply BLS's written definitions for pay, other lodging and "
        "vacation homes, and by {} to {} percent when we remove home equity", *declines("written_definition", "home_equity"))
    tie("Thresholds then fall by {} to {} percent when we remove cross-tenure items, by {} to {} percent when we "
        "keep shelter and utilities for the current residence alone, and by {} to {} percent when we move to the "
        "member-file sample with rent-free units", *declines("cross_tenure", "current_residence", "sample"))
    tie("from 2024Q2, thresholds change by {} to {} percent", *bounds(path["cumulative", "food_at_home"]["effects"].values(), signed=True))
    return pairs
