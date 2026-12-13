"""Section-local figure registry. Each token is tied to the phrase that gives it meaning."""

from decimal import Decimal, ROUND_HALF_UP

from inkind_inputs import CELLS, DEFINITION_RUN, MAIN_RUN, REPLICATES, TENURES, YEARS, article_statistics, method_claims


def number(value, digits=2, signed=False):
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return format(rounded, ("+" if signed else "") + f",.{digits}f").replace("-", "−")


def bounds(values, *, signed=False, decline=False, digits=2):
    lo, hi = min(values), max(values)
    if decline:
        lo, hi = -hi, -lo
    return number(lo, digits, signed), number(hi, digits, signed)


def article_claims(components, figures, errors):
    """Only the two comparison runs and explicit alternatives feed the body."""
    stats = article_statistics(components, figures, errors)
    claims = method_claims(components)

    def tie(section, template, *values):
        phrase = template.format(*values)
        claims.setdefault(section, []).extend((value, phrase) for value in values)

    mortgage, outright, renter = TENURES
    main, published = figures["runs"][MAIN_RUN], figures["runs"][DEFINITION_RUN]
    result, comparison = main["with_in_kind"], published["with_in_kind"]
    count = str(len(CELLS))
    for section in ("abstract", "intro", "main"):
        tie(section, "within {} to {} percent", *bounds(result["gaps"].values(), signed=True))
        tie(section, "across " + ("the" if section == "main" else "all") + " {} tenure-years", count)
        tie(section, "mean absolute deviation of {} percent", number(result["mad"]))
    tie("abstract", "rebuild its {} thresholds", f"{YEARS[0]}–{YEARS[-1]}")
    tie("abstract", "since April {}", "2023")
    tie("abstract", "BLS's {} definitions paper", "2021")
    tie("intro", "above BLS's in {} of the {} cells", str(result["above"]), count)
    tie("intro", "mean signed gap is {} percent", number(result["mean"], signed=True))
    for section in ("intro", "main"):
        tie(section, "by {} to {} percent", *bounds(main["without_home_internet"]["gaps"].values(), decline=True))
        tie(section, "rise by {} to {} percent", *bounds(main["without_in_kind"]["effects"].values()))
        tie(section, "rise by a further {} to {} percent", *bounds(result["effects"].values()))
    for section in ("intro", "published-run"):
        tie(section, "in all {} cells, by {} to {} percent", str(comparison["above"]),
            *bounds(comparison["gaps"].values()))
        tie(section, "mean absolute deviation of {} percent", number(comparison["mad"]))
    for section in ("intro", "published-run", "alternatives", "discussion"):
        tie(section, "threshold" + ("s" if section == "discussion" else "") + " by {} to {} points",
            *bounds(stats["joint"], decline=True))

    switches = stats["switches"]
    food = -min(switches["food_all_quarters"].values())
    tie("intro", "largest shift reaches {} points of BLS's threshold: when we keep other lodging, "
        "which BLS documents as excluded, the 2020 threshold for owners without mortgages rises by that much",
        number(max(switches["other_lodging_kept"].values())))
    tie("intro", "2024 threshold falls by {} points", number(food))
    tie("intro", "the 2020 threshold rises by {} points when we exclude rent-free units",
        number(max(switches["tenure5_excluded"].values())))
    tie("discussion", "shifts a threshold by up to {} points", number(food))

    gaps = stats["gaps"]
    tie("main", "renter thresholds exceed BLS's in every year, by {} to {} percent", *bounds(gaps[renter].values()))
    tie("main", "mortgage trail BLS's in every year, by {} to {} percent", *bounds(gaps[mortgage].values(), decline=True))
    short = [g for g in gaps[outright].values() if g < 0]
    tie("main", "fall short of BLS's by {} to {} percent in six years", *bounds(short, decline=True))
    tie("main", "exceed it by {} percent in 2023", number(gaps[outright]["2023"]))
    order = (renter, mortgage, outright)
    tie("main", r"thresholds of \${} for renters, \${} for owners with a mortgage and \${} for owners without one",
        *(number(result["levels"]["2025", t], 0) for t in order))
    tie("main", r"against BLS's \${}, \${} and \${}", *(number(figures["published"]["2025", t], 0) for t in order))
    tie("main", "still fall short by {} to {} percent", *bounds(main["without_in_kind"]["gaps"].values(), decline=True))
    tie("main", "standard deviation runs from {} to {} points", *bounds(stats["spread"]))
    tie("published-run", "short of BLS by {} to {} percent in every cell",
        *bounds(published["without_home_internet"]["gaps"].values(), decline=True))
    tie("published-run", "no threshold moves by more than {} percent", number(max(stats["food"])))

    section = "alternatives"
    tie(section, "largest shift reaches {} points", number(stats["largest"]))
    tie(section, "main run's largest gap of {} percent", number(max(map(abs, result["gaps"].values()))))
    for name, context in (
        ("other_lodging_kept", "{} to {} points when we keep other lodging"),
        ("home_equity_kept", "{} to {} for home-equity loans and lines"),
        ("vacation_kept", "{} to {} for vacation homes"),
        ("pay_kept", "{} to {} for meals and rent received as pay"),
        ("current_residence_off", "{} to {} points when we turn the property-code rules off"),
        ("former_home_kept", "{} to {} when we keep former homes"),
        ("tenure5_excluded", "{} to {} points when we exclude them"),
        ("apparel_groupings", "thresholds rise by {} to {} points and the published-definitions"),
    ):
        tie(section, context, *bounds(switches[name].values()))
    tie(section, "those six thresholds fall by {} to {} points", *bounds(switches["food_all_quarters"].values(), decline=True))
    tie(section, "shift by {} to {} when we keep other property", *bounds(switches["other_property_kept"].values(), signed=True))
    tie(section, "by more than {} points when we count renters' utilities", number(stats["utilities"]))
    tie(section, "shift by {} to {} points when we count them as renters", *bounds(switches["tenure5_renter"].values(), signed=True))
    tie(section, "published-definitions run's by {} to {}",
        *bounds(stats["shifts"]["definition_run_apparel", "apparel_groupings"].values()))
    tie(section, "Thresholds fall by {} to {} points when we drop records", *bounds(switches["unresolved_property_dropped"].values(), decline=True))
    tie(section, "by no more than {} when we take the CE's own adult and child counts",
        number(max(map(abs, switches["unit_rule_fmli"].values()))))
    tie(section, "thresholds shift by {} to {} points", *bounds(stats["shifts"]["run", "package_item_level"].values(), signed=True))
    tie(section, "moves a cell by more than {} points, the threshold for owners without mortgages moves most",
        number(stats["cutoff"]))

    section = "terms"
    tie(section, r"+{}\,\overline{{FCSUti}}_E", "0.2")
    tie(section, "clothing term falls short of BLS's in every cell, by {} to {} points", *bounds(stats["terms"]["Clothing"], decline=True))
    tie(section, "thresholds rise by {} to {} points", *bounds(switches["apparel_groupings"].values()))
    tie(section, "school lunch term falls short of BLS's by {} to {} points", *bounds(stats["terms"]["School lunch"], decline=True))
    tie(section, "rental-assistance term adds {} points to the gap in 2019 and {} points in 2025",
        *(number(figures["terms"][y, renter]["Rental assistance"]) for y in ("2019", "2025")))
    tie(section, r"rental assistance of \${} per renter in the band for 2019 and \${} for 2025",
        *(number(x, 0) for x in stats["our_rent"]))
    tie(section, r"BLS's amount rises from \${} to \${}", *(number(x, 0) for x in stats["bls_rent"]))
    tie(section, "Shelter terms range from {} points for owners without mortgages in 2020 to {} points for renters in 2024",
        *bounds(stats["terms"]["Shelter"], signed=True))

    section = "standard-errors"
    tie(section, "CE's {} replicate weights [@blscese; @spmcalculator2026se]", str(REPLICATES))
    tie(section, "CE's {} replicate weights, and Garner and Gudrais", str(REPLICATES))
    tie(section, r"standard errors of \${} to \${}", *bounds(stats["se"], digits=0))
    tie(section, "{} to {} percent of our thresholds", *bounds(stats["relative_se"]))
    for t, label in zip(order, ("renters", "owners with a mortgage", "owners without one"), strict=True):
        ratio = " times BLS's published standard errors for " if t == renter else " times for "
        lift = " standard errors for " if t == renter else " for "
        tie(section, "{} to {}" + ratio + label, *bounds(stats["ratios"][t]))
        tie(section, "{} to {}" + lift + label, *bounds(stats["lift_ratios"][t], digits=1))
    tie(section, "in both {} and {}, or in both {} and {}", "2015Q1", "2015Q2", "2016Q4", "2017Q1")
    tie(section, "Replicates for the {} thresholds", "2019–2021")
    return claims


def path_claims(path):
    """The broad run contributes prose figures only in Appendix A."""
    start = path["run", "fcsuti", "without_home_internet"]
    broad = path["cumulative", "broad"]
    pairs = []

    def tie(template, *values):
        pairs.extend((value, template.format(*values)) for value in values)

    tie("comes within {} to {} percent", *bounds(start["gaps"].values(), signed=True))
    tie("mean absolute deviation of {} percent", number(start["mad"]))
    tie("summaries exceed BLS in all {} cells, by {} to {} percent", str(broad["above"]), *bounds(broad["gaps"].values()))
    for name, phrase in (
        ("written_definition", "fall by {} to {} percent when we apply BLS's written definitions"),
        ("home_equity", "by {} to {} percent when we remove home equity"),
        ("cross_tenure", "fall by {} to {} percent when we remove cross-tenure items"),
        ("current_residence", "by {} to {} percent when we keep the current residence alone"),
        ("sample", "by {} to {} percent when we move to the member-file sample"),
    ):
        tie(phrase, *bounds(path["cumulative", name]["effects"].values(), decline=True))
    tie("they move by {} to {} percent", *bounds(path["cumulative", "food_at_home"]["effects"].values(), signed=True))
    return pairs
