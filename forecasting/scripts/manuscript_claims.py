"""Local figure checks for check_manuscript, grouped by manuscript heading.

Use source precision before formatting. Read the accounting and registration
benchmark tables at their printed precision and compare the displayed CPI columns.
"""

from __future__ import annotations

import csv
import json
import math
import re
import zipfile
from datetime import date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from forecasting.scripts.build_pce_rule import ALL_ITEMS, FRED, VARIANT
from forecasting.scripts.build_text_figures import TENURES

COUNT_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()
MAE = "mean_absolute_error_percent"
SHORT = "mean_absolute_error_2020_2024_percent"


def word(n):
    if not 0 <= n < len(COUNT_WORDS):
        raise ValueError(f"cannot spell count {n}")
    return COUNT_WORDS[n]


def extent(values, places=2):
    values = list(values)
    return f"{min(values):.{places}f} to {max(values):.{places}f}"


def composite_gap_bound(gaps):
    """Round the largest absolute annual gap up to preserve the 'within' claim."""
    largest = Decimal(str(max(map(abs, gaps))))
    return largest.quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def triple(values):
    a, b, c = values
    return f"{a}, {b} and {c}"


def year_list(years):
    """Use 'through' only when no interior year is missing."""
    if len(years) <= 2:
        return " and ".join(years)
    if int(years[-1]) - int(years[0]) == len(years) - 1:
        return f"{years[0]} through {years[-1]}"
    return f"{', '.join(years[:-1])} and {years[-1]}"


def by_tenure(values):
    a, b, c = values
    return f"{a} for owners with mortgages, {b} for owners without mortgages and {c} for renters"


def full_date(stamp):
    d = date.fromisoformat(stamp)
    return f"{d:%B} {d.day}, {d.year}"


def approximate(days):
    """Whole months for the two explicitly approximate timing statements."""
    return word(round(days / (365.25 / 12)))


def ordinal(n):
    return {1: "first", 2: "second", 3: "third", 4: "fourth"}[n]


def price_peaks(cpi, composite):
    def largest_two(rule):
        errors = rule["annual_mean_absolute_error_percent"]
        return sorted(sorted(errors, key=errors.get)[-2:])

    peaks = largest_two(cpi)
    if peaks != largest_two(composite):
        raise ValueError("the two price rules no longer share their two largest annual misses")
    return peaks


def table(repo, name, *, header=False):
    lines = (repo / "forecasting/tables" / f"{name}.md").read_text().splitlines()
    rows = [lines[0], *lines[2:]] if header else lines[2:]
    return [[v.strip(" *%") for v in row.strip("|").split("|")] for row in rows]


def cpi_months(repo, series, year):
    months_by_series = set()
    for series_id in series:
        with (repo / "forecasting/data/pce" / (FRED[series_id] + ".csv")).open() as f:
            months_by_series.add(tuple(int(stamp[5:7]) for stamp, value in csv.reader(f)
                                       if stamp.startswith(year + "-") and value))
    months, = months_by_series
    if len(months) != len(set(months)):
        raise ValueError("duplicate CPI month")
    return set(months)


def check_adjusted_sample(item, adjusted, policy, years, stages):
    path = item["cumulative"]
    differences = item["home_equity_stage_less_fcsuti_bls_definition_percent"]
    if (path["stages"]["home_equity"]["sample_policy"] != policy
            or not years == differences.keys() == path["years"].keys() == adjusted.keys()):
        raise ValueError("the adjusted sample or its comparison years have changed")
    for year, row in differences.items():
        if row.keys() != stages.keys():
            raise ValueError("incomplete adjusted stage comparison")
        for stage, values in row.items():
            if set(values) != set(TENURES):
                raise ValueError("incomplete adjusted tenure comparison")
            for tenure, recorded in values.items():
                amount = path["years"][year]["home_equity"][stage][tenure]
                reference = adjusted[year][stage]["thresholds"][tenure]
                difference = 100 * (amount / reference - 1)
                if not (type(recorded) in (int, float) and abs(difference) <= 1e-9
                        and abs(difference - recorded) <= 1e-9 and abs(recorded) <= 1e-9):
                    raise ValueError("home equity stage differs from the adjusted run")


def quarter_index(label):
    match = re.fullmatch(r"(\d{4})Q([1-4])", label)
    if not match:
        raise ValueError(f"invalid CE quarter: {label}")
    return 4 * int(match[1]) + int(match[2])


def accounting(repo):
    rows = table(repo, "inkind_accounting")
    gap, _, prices, benefits, spending, _, _, separate, other = rows
    points = [[cell.split()[0] for cell in row[1:]] for row in (prices, benefits, spending)]
    shares = [[float(cell.split("(")[1].removesuffix("%)")) for cell in row[1:]]
              for row in (prices, benefits, spending, separate, other)]
    return gap[1:], list(zip(*points)), shares


def claims(repo: Path) -> dict[str, list[str]]:
    def read(path):
        return json.loads((repo / path).read_bytes())

    scores = read("forecasting/data/rule_scores_2020_2025.json")
    pce = read("forecasting/data/pce_rule_scores_2006_2025.json")
    figures = read("forecasting/data/text_figures.json")
    releases = read("forecasting/data/release_dates.json")
    evaluation = read("data/evaluation_2025.json")
    now = read("data/nowcast_2025.json")
    actual = read("data/bls_2025_thresholds.json")
    rolling = read("data/current/rolling_forecast_2026_09_09.json")
    ce = read("data/current/ce_replication_2019_2025.json")
    uncertainty = read("data/inkind/ce_replicate_uncertainty_2019_2025.json")
    series = read("data/threshold_series.json")
    corrected = series["series"][series["default_series"]]
    revision = corrected["provenance"]["published"]
    revised = corrected["segments"]["revised_2019_2024"]
    revision_span = f"{min(revised['years'])}–{max(revised['years'])}"
    published_rate = read("data/census_wp2026_17_rates.json")["all_people"][str(now["base_year"])]["revised"]

    rules = scores["rules"]
    cpi, comp, replication, blend = (rules[r] for r in ("cpi_u", "fcsuti_cpi", "replication_ratio", "blend"))
    targets = sorted(cpi["cells"])
    first, last = targets[0], targets[-1]
    base = str(now["base_year"])
    projections = [row["projection"] for row in ce["projection_evaluation"]["rows"]]
    lead, = {p["target_year"] - p["base_year"] for p in projections}
    horizon = word(lead)
    years = word(len(targets))
    tenures = word(len(scores["tenures"]))
    cells = sum(len(row) for row in cpi["cells"].values())
    runs = scores["runs"]
    stages = runs["package"]["stages"]
    stage_count = word(len(stages))
    feasible = [r["stages"] for r in runs.values() if r["feasible"]]
    combinations = word(sum(map(len, feasible)))
    internet = [s for run in feasible for s in run.values() if s["within_one_standard_error"] is not None]
    all_mae = extent(s[MAE] for run in feasible for s in run.values())
    item = runs["package_item_level"]["stages"]["without_in_kind"]
    definitions = runs["package_bls_definition"]["stages"]["without_in_kind"]
    summary = stages["without_home_internet"]
    se = extent(v for run in internet for v in run["growth_standard_error_range_points"])
    within = extent((s["within_one_standard_error"] for s in internet), 0)
    se_multiple = word(scores["standard_error_multiple"])
    retrospective = extent(s[MAE] for run in runs.values() if not run["feasible"]
                           for s in run["stages"].values())
    quarters = ce["results"][last]["quarters"]
    prior = ce["results"][base]["quarters"]
    window = word(len(quarters) // len({q[-1] for q in quarters}))
    pce_window = word(pce["consumption_window_years"])
    if pce_window != window:
        raise ValueError("the PCE window no longer matches the CE window")
    main = ce["results"][last]["variants"]["exclude_unresolved"]
    q_end = ordinal(int(quarters[-1][-1]))
    recorded = date.fromisoformat(ce["generated_on"]).strftime("%B %Y")

    earlier, later = sorted(pce["rules"]["cpi_u"]["periods"])
    old_span, new_span = sorted(pce["rules"]["cpi_u"]["cumulative_growth_percent"])
    old, new = (pce["rules"]["cpi_u"]["cumulative_growth_percent"][span] for span in (old_span, new_span))
    old_bls, new_bls = ([row[span] for row in pce["bls_cumulative_growth_percent"].values()]
                        for span in (old_span, new_span))
    residual = extent((100 * (b - new) / (100 + b) for b in new_bls), 0)
    aggregates = len(pce["rules"].keys() - {VARIANT})
    number = word(len(set(rules) | (pce["rules"].keys() - {VARIANT})))
    date_span = new_span.replace("–", " to ")
    short_span = f"{first}–{base}"
    vintage, = {date.fromisoformat(v).strftime("%B %d") for v in pce["vintages"].values()}

    def mae(rule, period):
        return f"{pce['rules'][rule]['periods'][period][MAE]:.2f}"

    def without_increment(span):
        score = pce["rules"]["pce"]["periods"][span]
        sensitivity = f"{score['mean_absolute_error_without_increment_percent']:.2f}"
        primary = mae("pce", span)
        if sensitivity != primary:
            raise ValueError(f"Without the increment, {span} MAE rounds to {sensitivity}, not {primary}")
        return sensitivity

    dates = {str(row["target_year"]): row for row in releases["current_method"]}
    for year in targets:
        if dates[year]["ce_release"]["date"] >= dates[year]["december_cpi"]["date"]:
            raise ValueError(f"CE release did not precede December CPI for {year}")
    release = dates[last]["thresholds"]["date"]
    # BLS's page records this date as a finalization. The workbook's source
    # note is the evidence for publication, so the two must agree.
    with zipfile.ZipFile(repo / "data/spm_thresholds_current_2026-09-04.xlsx") as book:
        shared = book.read("xl/sharedStrings.xml").decode()
    notes = [
        m.groups()
        for si in re.findall(r"<si>(.*?)</si>", shared, re.S)
        if (m := re.search(
            r"The (\d{4}) SPM threshold and related statistics were published on (\w+ \d+, \d{4})\.",
            "".join(re.findall(r"<t[^>]*>([^<]*)</t>", si)),
        ))
    ]
    if notes != [(last, full_date(release))]:
        raise ValueError(f"the thresholds workbook dates publication {notes}, not {full_date(release)}")
    cutoff = str(max(map(int, dates)))
    final = max(rolling["assumptions"]["price_projections"])
    ev = evaluation["rules"]
    committed = ev["Amended nowcast (50/50 blend, committed)"]
    shortfalls = [f"{-100 * committed['errors'][t]:.2f}" for t in TENURES]
    growth_key, = (k for k in figures if k.startswith("growth_"))
    growth = figures[growth_key]
    _, start, end = growth_key.split("_")
    if end != last:
        raise ValueError("threshold growth and rule scores end in different years")
    period = f"{start}–{end}"
    accounts = figures["accounting"]
    n_benefits = word(len(accounts["shared_benefits"]) + len(accounts["tenure_benefits"]))
    gap, parts, (prices, benefits, spending, separate, other) = accounting(repo)
    n_parts = word(len(parts[0]))
    share_prices = extent(prices, 0)
    share_spending = extent(spending, 0)
    captured = extent(growth["whole_threshold_captured_percent"].values(), 0)
    left = extent(growth["whole_threshold_left_percent"].values(), 0)
    family = rolling["reference_family"]
    reference = f"{word(family['adults'])} adults and {word(family['children'])} children"
    revised_count = word(sum(k.startswith("revised_") for k in corrected["segments"]))

    pins = {}
    population = (repo / "forecasting/data/pce/PROVENANCE.md").read_text()
    age = re.search(r"Civilian noninstitutional population aged (\d+) and over", population)[1]
    pins["abstract"] = [
        f"From {date_span}, BLS's thresholds for {reference} rose {extent(new_bls, 0)} percent",
        f"(CPI-U) rose {new:.0f} percent",
        f"score {number} rules that grow BLS's threshold for {horizon} year into a projection for the next",
        f"compare each rule's {horizon}-year growth with BLS's",
        f"Over {later}, CPI-U misses BLS's thresholds by a mean absolute {cpi[MAE]:.2f} percent",
        f"composite of the threshold basket's CPI components misses by {comp[MAE]:.2f} percent",
        f"Our adaptation of Corinth's rule misses by {mae('pce', later)} percent",
        f"we grow the thresholds with {pce_window}-year averages of personal consumption expenditures "
        f"per member of the civilian noninstitutional population aged {age} and over, with consumption "
        f"and population as available on {vintage}",
        f"Over {earlier}, our adaptation of Corinth's rule misses by {mae('pce', earlier)} percent, "
        f"against {mae('cpi_u', earlier)} percent for CPI-U",
        f"Survey files misses by {replication[MAE]:.2f} percent in our main run and by "
        f"{all_mae} percent across the runs we score",
        f"An equal blend of our main run's growth with composite prices misses by {blend[MAE]:.2f} percent",
        f"With {years} overlapping years, we cannot rank the replication runs",
        f"Before BLS published its {last} thresholds",
        "fell short by " + by_tenure(f"{v} percent" for v in shortfalls),
        f"beyond BLS's own price index accounts for {share_spending} percent of the thresholds' {period} growth beyond CPI-U",
    ]
    pins["Introduction"] = [
        f"published the {last} thresholds on {full_date(release)}",
        f"With the {base} thresholds the Bureau of Labor Statistics (BLS) published, "
        f"Census put the rate at {published_rate:.1f} percent",
        f"from {window} years of spending on food",
        f"thresholds rose faster than CPI-U from {date_span}, and from {start} to {last} "
        f"faster than BLS's own FCSUti price index",
        f"with the {pce_window}-year average of per-capita personal consumption expenditures",
        f"score {number} rules that grow each of BLS's thresholds {horizon} year ahead",
        f"{word(aggregates).capitalize()} need only published aggregates",
        f"score those {word(aggregates)} over {earlier} under BLS's earlier method and over {later} under its revised {revised_count}",
        f"other {word(len(rules.keys() - pce['rules'].keys()))} need CE microdata",
        f"score them over {later}, the years our replication covers",
        f"Over {later}, replication growth has the smallest mean absolute error, "
        f"{replication[MAE]:.2f} percent, against {cpi[MAE]:.2f} percent for CPI-U",
        f"Before BLS published its {last} thresholds",
        f"project the CE and rent records to {final}",
    ]
    methodology = revised["methodology"]
    lower, upper = re.search(r"(\d+th)-(\d+rd) percentile", methodology["anchor"]).groups()
    historical = corrected["segments"]["published_2005_2019"]
    original = historical["methodology"]
    lo, hi = map(int, re.findall(r"\d+", original["anchor"]))
    old_window = sum(map(int, re.findall(r"T[+-](\d+)", original["ce_window"])))
    revised_start = min(revised["years"])
    overlap, = historical["years"].keys() & revised["years"].keys()
    first_year = min(historical["years"])
    first_position = ordinal(sorted(historical["years"]).index(old_span[:4]) + 1)
    price_series = read("data/bls_cpi_series.json")
    complete_months = cpi_months(repo, price_series, base)
    pins["How BLS sets the thresholds"] = [
        f"reference unit of {reference} in each of {tenures} housing tenures",
        f"Since its revised {revised_start} thresholds",
        f"units between the {lower} and {upper} percentiles. It multiplies that mean by {1 + accounts['other_multiplier']:.1f}",
        f"sets the threshold at {100 * methodology['median_share']:.0f} percent",
        f"bases its {base} thresholds on CE interviews from {prior[0]} through {prior[-1]}",
        f"represent the years {prior[0][:4]} through {int(base)-1}",
        f"builds as a {word(len(complete_months))}-month annual average",
        f"For its {old_span} thresholds, BLS used the {word(old_window)} most recent years",
        f"band around the {(lo+hi)//2}rd percentile",
        f"BLS therefore reports {overlap} thresholds under both methods",
        f"earlier method end our {old_span} span, and those under its revised method start our {new_span} span",
        f"reissued its {revision_span} thresholds on {full_date(revision)}",
        f"We take every threshold from BLS's series as it now stands: the corrected {revision_span} thresholds "
        f"and the {last} thresholds BLS published in "
        + date.fromisoformat(release).strftime("%B %Y"),
    ]
    pins["Cumulative growth"] = [
        f"From {old_span.replace('–', ' to ')}, BLS's thresholds rose {extent(old_bls, 1)} percent and CPI-U {old:.1f} percent",
        f"From {date_span}, they rose {extent(new_bls, 1)} percent and CPI-U {new:.1f} percent",
        f"Over the {ordinal(len(pce['rules']['cpi_u']['periods']))} span, CPI-U alone would have "
        f"left the {last} thresholds {residual} percent below BLS's",
        f"we chain its {horizon}-year growth factors from the span's {first_position} year",
        f"of {word(len(pce['rules']))} aggregate rules, each chained from its {horizon}-year growth factors",
        f"earlier span starts from BLS's {first_year} thresholds under its earlier method, "
        f"and the later span from its revised {revised_start} thresholds",
        f"appear only in the {horizon}-year scores",
    ]
    pins[f"Why CPI-U falls short, {period}"] = [
        f"From {start} to {last}, CPI-U rose {growth['cpi_u_percent']:.2f} percent and BLS's FCSUti index "
        f"{growth['fcsuti_percent']:.2f} percent",
        "thresholds rose " + by_tenure(f"{growth['thresholds_percent'][t]:.2f} percent" for t in TENURES),
        f"growth beyond CPI-U into {n_parts} parts",
        f"index's growth factor from {start} to {last}",
        f"points of the {start} threshold, the {n_parts} parts",
        f"For owners with mortgages, the threshold outgrew CPI-U by {gap[0]} points",
        f"index's lead over CPI-U accounts for {parts[0][0]} of those points, benefits for {parts[0][1]} "
        f"and out-of-pocket spending beyond the index for {parts[0][2]}",
        f"owners without mortgages, the parts are {triple(parts[1])} of {gap[1]} points",
        f"for renters {triple(parts[2])} of {gap[2]} points",
        f"Prices therefore account for {share_prices} percent of the growth beyond CPI-U, benefits for "
        f"{extent(benefits, 1)} percent and out-of-pocket spending for {share_spending} percent",
        f"benefits account for {triple(benefits)} percent",
        f"In this accounting, benefits account for {triple(separate)} percent, and out-of-pocket spending with Other for {triple(other)} percent",
        f"BLS's {period} threshold growth beyond CPI-U in {n_parts} parts, in points of the {start} threshold",
        f"the whole {start} threshold with BLS's own index would have captured {captured} percent of the gap",
    ]

    missing = pce["cpi_cross_check_skipped_years"]
    if price_series.keys() != missing.keys() or any(int(last) not in skipped for skipped in missing.values()):
        raise ValueError("the incomplete CPI series do not match the price inputs")
    months = cpi_months(repo, price_series, last)
    if complete_months != set(range(1, 13)) or months != complete_months - {10}:
        raise ValueError("the price rules require all months except October in the final year")
    with (repo / "forecasting/data/pce" / (FRED[ALL_ITEMS] + ".csv")).open() as f:
        annual = sum(Decimal(value) for stamp, value in csv.reader(f)
                     if stamp.startswith(last + "-") and value) / len(months)
    if any(Decimal(str(series[ALL_ITEMS][last])) != annual
           for series in (price_series, rolling["assumptions"]["ce"]["annual_cpi"])):
        raise ValueError("annual CPI-U differs from the published monthly mean")
    absent, = complete_months - months
    month = date(int(last), absent, 1).strftime("%B")
    observed = word(len(months))
    date_ce = date.fromisoformat(dates[last]["ce_release"]["date"])
    prior_ce = date.fromisoformat(dates[base]["ce_release"]["date"])
    delay = (date_ce - prior_ce.replace(year=date_ce.year)).days
    lags = [(date.fromisoformat(dates[t]["thresholds"]["date"]) -
             date.fromisoformat(dates[t]["december_cpi"]["date"])).days
            for t in targets if len(dates[t]["thresholds"]["date"]) == 10]
    same_day = sorted(r["target_year"] for r in releases["earlier_method"]
                      if r["ce_release"]["date"] == r["thresholds"]["date"])
    release_years = {}
    for t in targets:
        verb = dates[t]["thresholds"]["verb"].split()[0]
        release_years.setdefault(verb, []).append(t)
    weights = [pce["composite_weights"][k] for k in
               ("CUUR0000SAF", "CUUR0000SAA", "CUUR0000SAH1", "CUUR0000SAH2", "CUUR0000SEED")]
    retrieved = re.search(r"retrieved every file on (\d{4})-", population, re.I)[1]
    proxy = pce["proxy_increment"]
    components = main["construction"]["cpi_component_weights"]
    if (set(components) != {"food", "apparel", "shelter", "utilities", "telephone"}
            or set(price_series) != set(FRED) or set(pce["composite_weights"]) != set(FRED) - {ALL_ITEMS}):
        raise ValueError("the main replication or composite price components have changed")
    ce_year, = {row["verified_present_on"][:4] for row in ce["source_bundles"].values()}
    if ce_year != ce["cpi_input"]["retrieved"][:4]:
        raise ValueError("CE and CPI input years differ")
    header, *comparison = table(repo, "composite_validation", header=True)
    cpi_columns = [i for i, title in enumerate(header) if title.endswith("CPI-U")]
    different, = (row[0] for row in comparison if len({row[i] for i in cpi_columns}) > 1)
    # The two papers name their runs differently, and the item-level runs use
    # another sample and keep the food-at-home summary until a set quarter.
    # Tenure code 3 also differs; the replication paper finds no unit with it.
    component_receipt = read("data/inkind/ce_inkind_bls_components_2019_2025.json")
    item_runs = [v for k, v in component_receipt["runs"].items() if k.endswith("_item_level")]
    if len(item_runs) != 2 or any(
        (v["sample_policy"]["tenure3"], v["sample_policy"]["tenure5"], v["sample_policy"]["unit_rule"])
        != ("exclude", "owner_without_mortgage", "member_file")
        for v in item_runs
    ):
        raise ValueError("the item-level runs no longer use the sample the text describes")
    item_level = component_receipt["item_level"]
    checks = item_level["definition_check"]
    if not checks or any(run["years"].keys() != checks.keys() for run in item_runs):
        raise ValueError("incomplete tenure code 3 windows")
    constructions = component_receipt["runs"]
    if constructions.keys() != runs.keys():
        raise ValueError("replication runs differ from the scored runs")
    broadband_years = set()
    for run in constructions.values():
        bands = {y: row["with_in_kind"]["band"]["pooled"] for y, row in run["years"].items()}
        if bands.keys() != checks.keys() or bands[last]["wic"] != 0:
            raise ValueError("incomplete benefit history or nonzero final WIC")
        broadband_years.add(min(y for y, band in bands.items() if band["broadband"] > 0))
    broadband_start, = broadband_years
    code_3 = [row["member_roles"].get("code_3_units") for row in checks.values()]
    if any(type(count) is not int or count != 0 for count in code_3):
        raise ValueError("a unit in these files has tenure code 3, which the text says none has")
    rules_off = component_receipt["item_level"]["all_rules_off_check"]
    if (
        rules_off["sample_policy"]["tenure3"], rules_off["sample_policy"]["tenure5"], rules_off["sample_policy"]["unit_rule"]
    ) != ("owner_with_mortgage", "exclude", "fmli") or max(
        abs(x) for x in rules_off["largest_relative_difference_from_fcsuti"].values()
    ) > rules_off["tolerance"]:
        raise ValueError("the summary run no longer uses the sample the text describes")
    check_adjusted_sample(item_level, component_receipt["runs"]["fcsuti_bls_definition"]["years"],
                          rules_off["sample_policy"], checks.keys(), stages)
    other_runs = [name for name in runs if runs[name]["feasible"] and not name.endswith("_item_level")]
    if set(other_runs) != {"package", "package_bls_definition"}:
        raise ValueError("unexpected summary or adjusted construction")
    food_switch = {v["item_steps"]["food_at_home"] for v in item_runs}
    food_quarter = re.fullmatch(r"from_(\d{4})q([1-4])", food_switch.pop()) if len(food_switch) == 1 else None
    if not food_quarter:
        raise ValueError("the item-level runs no longer switch food at home in one quarter")
    pins[f"{number.capitalize()} projection rules"] = [
        f"including the corrected {revision_span} series",
        f"compare each rule's {horizon}-year growth with BLS's",
        f"For {later}, a forecaster before {full_date(revision)}",
        f"For {short_span}, BLS's original releases of the targets",
        f"CPI-U indexes for food and beverages, apparel, shelter, fuels and utilities, and telephone services "
        f"by {', '.join(map(str, weights[:-1]))} and {weights[-1]}, and divide by their sum of {sum(weights)}",
        f"From {first} to {last}, a fixed-base version of the composite grew within "
        f"{composite_gap_bound(evaluation['composite_vs_bls_fcsuti_gap_pp'].values())} points a year",
        f"published no {month} {last} index for most CPI series, including the {word(len(price_series))} behind our price rules",
        f"For its {last} thresholds, BLS filled that month",
        f"we average the {observed} months BLS published",
        f"population aged {age} and over",
        f"a price index that grows {100 * proxy:.1f} point a year faster than CPI-U",
        f"The {pce_window}-year window matches",
        f"population as available on {vintage} of year",
        f"take its CPI from files we retrieved in {retrieved}",
        f"Without the increment, the rule's mean absolute errors round to the same "
        f"{without_increment(earlier)} and {without_increment(later)} percent",
        f"we use the {100 * proxy:.1f}-point proxy in every year",
        f"score {word(sum(k == VARIANT for k in pce['rules']))} variant",
        f"we build the thresholds {word(len(feasible))} ways",
        f"Each run comes in {stage_count} stages",
        f"Across all {word(len(constructions))} runs, broadband first enters the {broadband_start} thresholds",
        f"All {word(len(constructions))} runs assign zero WIC to the {last} thresholds",
        f"From {food_quarter[1]}Q{food_quarter[2]}, we also build food at home from item records",
        "The item-level run also differs in its sample. "
        "We count adults and children from the CE's member file. We group rent-free units with "
        f"owners without mortgages. In the other {word(len(other_runs))} runs, we take those counts from "
        "the CE's family-level file. We leave rent-free units out of both",
        "We also treat owners with tenure code 3 differently in the item-level run, but no unit in these "
        "files has that code",
        f"home internet and up to {n_benefits} imputed benefits",
        f"we weight the same {word(len(components))} CPI components",
        f"window ends with the {q_end} quarter of the target year",
        f"public Interview files hold the {q_end} quarter of the following year",
        f"From {first} to {last}, that release came out before December CPI",
        f"the {dates[last]['ce_files_year']} files, which complete the {last} window, came out on "
        f"{full_date(date_ce.isoformat())}, almost {approximate(delay)} months later in the year than "
        f"the {dates[base]['ce_files_year']} files",
        f"December {last} CPI on {full_date(dates[last]['december_cpi']['date'])}",
        f"the {dates[cutoff]['ce_files_year']} files, which complete the {cutoff} window, on "
        f"{full_date(dates[cutoff]['ce_release']['date'])}",
        "For the price rules and our main run's replication growth, December CPI was therefore the last "
        f"input with a date in the table. It came out about {approximate(min(lags))} to {approximate(max(lags))} months "
        "before the date BLS's pages give",
        f"We take PCE as of {vintage}",
        f"came out {word(round((date.fromisoformat(dates[last]['thresholds']['date']) - date.fromisoformat(revision)).days / 7))} "
        f"weeks before the {last} thresholds",
        f"CE and CPI files as we retrieved them in {ce_year}",
        f"later, through the {ordinal(int(original['ce_window'][-1]))} quarter after the target year",
        f"For {same_day[0]} and the original {same_day[1]} thresholds, BLS released those files on the same days",
        f"released the {year_list(release_years['released'])} thresholds, published those for "
        f"{year_list(release_years['published'])}, and finalized those for {year_list(release_years['finalized'])}",
        f"give no day for {next(t for t in targets if len(dates[t]['thresholds']['date']) == 7)}",
        f"composite on a fixed {revised_start} base",
        f"with {month} {last} interpolated",
        f"the {word(len(cpi_columns))} differ only in {different}",
    ]
    pins[f"Price and aggregate-consumption rules, {earlier[:4]}–{last}"] = [
        f"Over {earlier}, with PCE as available each {vintage}, it misses BLS's thresholds by a mean absolute "
        f"{mae('pce', earlier)} percent, against {mae('cpi_u', earlier)} percent for CPI-U and "
        f"{mae('fcsuti_cpi', earlier)} percent for composite prices",
        f"Over {later}, it misses by {mae('pce', later)} percent, against {mae('cpi_u', later)} "
        f"and {mae('fcsuti_cpi', later)} percent",
        f"Over {later}, the variant with composite prices misses by {mae(VARIANT, later)} percent, less than our adaptation",
        f"Over {earlier}, it misses by {mae(VARIANT, earlier)} percent, more than our adaptation",
        f"all-items CPI-U for its {old_span} thresholds",
        f"{ordinal(len(pce['rules'][VARIANT]['periods']))} period, when the FCSUti index outgrew CPI-U by "
        f"{growth['fcsuti_percent'] - growth['cpi_u_percent']:.2f} points from {start} to {last}",
        f"{horizon.capitalize()}-year projection errors",
        f"Each statistic pools the {tenures} tenures",
        f"population as available on {vintage}",
    ]

    def annual(y):
        return extent((c["bls_growth_percent"] for c in summary["cells"][y].values()), 1)

    peaks = price_peaks(cpi, comp)
    signed = f"{replication['mean_signed_error_percent']:.2f}".replace("-", "−")
    pins[f"Replication and price rules, {later}"] = [
        f"Over {later}, CPI-U falls short of BLS in {cpi['below_bls']} of {cells} tenure-years and "
        f"composite prices in {comp['below_bls']}",
        f"largest misses come in {peaks[0]} and {peaks[1]}, when BLS's thresholds grew "
        f"{annual(peaks[0])} percent and {annual(peaks[1])} percent",
        f"replication growth misses by a mean absolute {replication[MAE]:.2f} percent, falls short in "
        f"{replication['below_bls']} of {cells} tenure-years and has a mean signed error of {signed} percent",
        f"equal blend misses by {blend[MAE]:.2f} percent and, like the composite it averages in, "
        f"falls short in {blend['below_bls']} of {cells}",
        f"our adaptation of Corinth's rule misses by {mae('pce', later)} percent",
        f"{horizon.capitalize()}-year projection errors, {later}",
        f"mean absolute error across the {tenures} tenures",
        f"summary columns pool all {cells} tenure-years",
        f"inputs recorded in {recorded}",
    ]
    increases = sum(r["with_in_kind"][MAE] > r["without_in_kind"][MAE] for r in feasible)
    run_caption = f"{horizon.capitalize()}-year errors of replication growth, {later}, over {cells} tenure-years"
    pins["The growth rule under each replication definition"] = [
        f"replication growth misses by a mean absolute {all_mae} percent across the {combinations} combinations of run and stage",
        f"item-level run with home internet but without benefits scores best, at {item[MAE]:.2f} percent",
        f"The adjusted run at the same stage scores worst, at {definitions[MAE]:.2f} percent",
        f"Our main run scores {summary[MAE]:.2f} percent",
        f"the other {word(increases)} runs' errors rise",
        f"{run_caption}, for each replication run and stage",
        f"variation across the benefits' {word(uncertainty['inputs']['implicates'])} imputations",
        f"errors that fall within {se_multiple} standard error",
        f"With BLS's own FCSUti index as deflator, the same runs miss by {retrospective} percent",
        f"{run_caption}, for each run and stage when it brings spending",
    ]
    if summary[SHORT] >= item[SHORT] or summary[MAE] <= item[MAE]:
        raise ValueError("including the final year no longer reverses the two replication scores")
    # A single pooled band supplies the tenure-specific subsamples.
    band = main["estimation"]
    if sum(t["rows"] for t in band["tenures"].values()) != band["band_rows"]:
        raise ValueError("tenure counts do not partition the pooled band")
    pooled = word(sum(k.startswith("band_weight_sum") for k in band))
    periods = pce["rules"]["pce"]["periods"]
    price_rules = ("cpi_u", "fcsuti_cpi")
    consistently_lower = [
        rule for rule in pce["rules"].keys() - set(price_rules)
        if all(pce["rules"][rule]["periods"][span][MAE] < pce["rules"][price]["periods"][span][MAE]
               for price in price_rules for span in periods)
    ]
    if consistently_lower != ["pce"]:
        raise ValueError("the aggregate rule's comparison with both price rules has changed")
    pins[f"What {years} years can show"] = [
        f"With {years} target years, we cannot rank the replication definitions",
        f"windows share {len(set(quarters) & set(prior))} of their {len(quarters)} quarters",
        f"The {tenures} tenures share {pooled} pooled spending distribution",
        f"With their own CPI weights, the {word(len(internet))} combinations of run and stage with home internet "
        f"have replicate standard errors of annual growth from {se} points",
        f"In each combination, {within} of the {cells} errors fall within {se_multiple} standard error",
        f"over {short_span}, our main run misses by {summary[SHORT]:.2f} percent, "
        f"and the item-level run with home internet but without benefits by {item[SHORT]:.2f} percent",
        f"When we add {last}, their order reverses, to {summary[MAE]:.2f} and {item[MAE]:.2f} percent",
        f"Across these {years} years, every replication run",
        f"adaptation has a lower {word(len(consistently_lower))} than both price rules in both periods",
    ]
    pins[f"The registered {last} forecast"] = []

    amended_on = re.search(r"\d{4}-\d{2}-\d{2} composite repair", now["method"])[0][:10]
    manifest = (repo / "data/COMMITMENT-MANIFEST.txt").read_text()
    archived_on = re.search(r"both tags date (\d{4}-\d{2}-\d{2})", manifest)[1]
    original = ev["Original nowcast (pre-repair blend)"]
    amendments = [100 * abs(committed["values"][t] / original["values"][t] - 1) for t in TENURES]
    benchmark = {row[0]: row[-1] for row in table(repo, "backtest")}
    composite_label = f"Composite prices (fixed {revised_start} base)"
    length = word(sum(y <= base for y in targets))
    ratios = now["components"]
    benchmark_growth = extent((100 * (ratios[t]["replication_ratio"] - 1) for t in TENURES), 1)
    pins["What we registered"] = [
        f"Before BLS published its {last} thresholds on {full_date(release)}",
        f"equal blend to BLS's corrected {base} thresholds",
        f"registered a forecast for {last}, our only registered target year",
        f"requested every quarter of the {last} CE window, {quarters[0]} through {quarters[-1]}",
        f"For the composite, we used CPI for the {observed} months of {last} BLS published",
        f"On {full_date(amended_on)}, we amended",
        f"amended forecasts differ from the original by {extent(amendments, 1)} percent",
        f"On {full_date(archived_on).split(',')[0]}, we archived both versions",
        f"We originally chose the blend because it scored best in the original {length}-year benchmark, {short_span}",
        f"replication growth missed by a mean absolute {benchmark['Replication growth']} percent, "
        f"the equal blend by {benchmark['Equal blend']} percent, "
        f"composite prices by {benchmark[composite_label]} percent and CPI-U by {benchmark['CPI-U']} percent. "
        "We kept the equal blend as the primary forecast before BLS published the outcome",
        f"The {length}-year benchmark as we repaired it on {full_date(amended_on)}: "
        f"{horizon}-year projection errors, {short_span}",
        f"mean absolute error across the {tenures} tenures, and the last column averages the {length} years",
        f"composite prices use a fixed {revised_start} base",
        "registered values were " + by_tenure(f"${committed['values'][t]:,.2f}" for t in TENURES),
        f"we estimated growth of {benchmark_growth} percent from {base} to {last}. "
        f"The composite grew {100 * (ratios['renter']['price_ratio'] - 1):.1f} percent and "
        f"CPI-U {100 * (evaluation['cpi_u_ratio_pinned'] - 1):.1f} percent",
        f"The registered {last} forecast for the reference unit of {reference}",
        f"each tenure's growth factors from {base} to {last}",
        f"blend applied to BLS's corrected {base} threshold",
    ]

    errors = actual["standard_errors"]
    misses = {t: evaluation["actual_2025"][t] - committed["values"][t] for t in TENURES}
    owner_count = sum(abs(misses[t]) <= scores["standard_error_multiple"] * errors[t]
                      for t in TENURES if t.startswith("owner_"))
    registered_count = word(sum(rule["values"] == now["values"] for rule in ev.values()))
    rent = figures["rental_assistance_per_renter"]
    renter = figures["renter_growth_2024_2025"]

    def dollars(name):
        return f"${rent[name][base]:,.0f} to ${rent[name][last]:,.0f}"

    # In the later replication we drop rent-free and student-housing units
    # (CUTENURE 5 and 6) and minor-only units, which the registered one kept.
    # Rescore its saved sensitivity that counts codes 5 and 6 as renters.
    sample_rows = {(r["rule"], r["target_year"]): r for r in ce["projection_evaluation"]["rows"]}
    later_rows = [sample_rows["replication_ratio", int(last)], sample_rows["fcsuti_cpi", int(last)]]
    official = later_rows[0]["projection"]["inputs"]["official_base"]["values"]
    restored = "include_5_6_as_renter_sensitivity"
    for name, tenure_policy in (("exclude_unresolved", "exclude_5_6_code3_mortgage"),
                                (restored, "include_5_6_as_renter")):
        for y in (base, last):
            config = ce["results"][y]["variants"][name]["methodology_config"]
            if (config["tenure_policy"], config["youth_policy"]) != (tenure_policy, "exclude_unresolved"):
                raise ValueError(f"{name} {y} no longer has the sample rules the text describes")

    def sample_mae(name, weight):
        errors = []
        for t in TENURES:
            results = [ce["results"][y]["variants"][name]["thresholds"][t] for y in (last, base)]
            growth = weight * results[0] / results[1] + (1 - weight) * later_rows[1]["projection"]["growth_factors"][t]
            errors.append(abs(official[t] * growth / evaluation["actual_2025"][t] - 1))
        return 100 * sum(errors) / len(errors)

    for weight, rule in ((1, replication), (0.5, blend)):
        if abs(sample_mae("exclude_unresolved", weight) - rule["annual_mean_absolute_error_percent"][last]) > 1e-6:
            raise ValueError("the sample rescoring no longer reproduces the main run's score")

    pins["How it scored"] = [
        f"registered blend fell short of BLS's {last} thresholds by "
        + by_tenure(f"{v} percent" for v in shortfalls)
        + f", a mean absolute error of {100 * committed['mae']:.2f} percent",
        "BLS published " + triple(f"${evaluation['actual_2025'][t]:,.0f}" for t in TENURES)
        + ", with standard errors of " + triple(f"${errors[t]:,.0f}" for t in TENURES),
        f"The {word(owner_count)} owner forecasts fell within {se_multiple} of BLS's standard errors",
        f"renter forecast fell {misses['renter'] / errors['renter']:.1f} standard errors short, "
        f"by ${misses['renter']:,.2f}",
        f"Replication growth alone would have missed by {100 * ev['CE replication growth ratio alone']['mae']:.2f} percent, "
        f"composite prices by {100 * ev['FCSUti-composite CPI aging alone']['mae']:.2f} percent and "
        f"CPI-U by {100 * ev['All-Items CPI-U aging (status quo)']['mae']:.2f} percent",
        f"original version of the blend would have missed by {100 * original['mae']:.2f} percent",
        f"CPI-U as a benchmark, against BLS's published {last} thresholds",
        f"averages the absolute errors across the {tenures} tenures",
        f"BLS's published {last} thresholds and the registered forecast",
        f"BLS's growth rates are those its {last} threshold page states",
        f"each {registered_count}'s growth from BLS's corrected {base} threshold",
        f"replication we rebuilt in {recorded} with a later release of the calculator",
        f"It misses {last} by {replication['annual_mean_absolute_error_percent'][last]:.2f} percent, "
        f"and its blend by {blend['annual_mean_absolute_error_percent'][last]:.2f} percent",
        "If we count rent-free and student-housing units as renters again, "
        f"while still leaving out units made up only of children, "
        f"replication growth misses {last} by {sample_mae(restored, 1):.2f} percent and the blend by "
        f"{sample_mae(restored, 0.5):.2f} percent, against "
        f"{100 * ev['CE replication growth ratio alone']['mae']:.2f} and {100 * committed['mae']:.2f} percent "
        f"for the registered replication and forecast",
        f"BLS's renter threshold grew {renter['published_percent']:.2f} percent from {base} to {last}, against "
        f"{100 * (ratios['renter']['replication_ratio'] - 1):.2f} percent for the registered replication and "
        f"{100 * (ratios['renter']['blend_ratio'] - 1):.2f} percent for the blend",
        f"renter threshold without the in-kind benefits' terms in both years grows "
        f"{renter['without_benefits_percent']:.2f} percent, {renter['benefits_points']:.2f} points less than with them",
        f"Without rental assistance alone, it grows {renter['rental_assistance_points']:.2f} points less",
        f"BLS's rental assistance per renter in the band rose from {dollars('bls')}",
        f"rise from {dollars('package_item_level')} with the item-level run",
        f"from {dollars('package')} with the summary run",
    ]
    assumptions = rolling["assumptions"]
    fit = assumptions["real_growth_fit"]
    blocks = [b["end_year"] for b in fit["annual_blocks"]]
    ten = fit["sensitivities"]["latest_ten_blocks"]
    reduced = fit["sensitivities"]["pandemic_excluded"]
    omitted = sorted(set(blocks) - {b["end_year"] for b in reduced["annual_blocks"]})
    cbo = date.fromisoformat(assumptions["ce"]["price_source"]["source_vintage"] + "-01")
    info = full_date(rolling["information_date"])
    scenarios = rolling["scenarios"]
    if set(scenarios) != {"zero_real", "ce_trend"}:
        raise ValueError("expected only the zero-real and CE-trend scenarios")
    if (fit["common_price_year"] != rolling["national_anchor_year"]
            or not math.isclose(fit["applied_log_rate"], fit["shrinkage"] * fit["log_slope"], rel_tol=1e-12)
            or not math.isclose(math.expm1(fit["applied_log_rate"]), fit["shrunk_annual_rate"], rel_tol=1e-12)
            or not math.isclose(scenarios["ce_trend"]["real_growth_rate"], fit["shrunk_annual_rate"], rel_tol=1e-12)):
        raise ValueError("the CE trend must use the fitted compounded rate and anchor prices")
    anchor = str(rolling["national_anchor_year"])
    acs = scenarios["ce_trend"]["years"][anchor]["acs_window"]
    validation = rolling["validation"]["acs"]
    observed_ce = assumptions["ce"]["latest_observed_quarter"]
    zero_rate = scenarios["zero_real"]["real_growth_rate"]
    if zero_rate != 0:
        raise ValueError("the zero-growth scenario has a nonzero growth rate")
    zero = word(int(zero_rate))
    shrinkage = "half" if fit["shrinkage"] == 0.5 else str(fit["shrinkage"])
    stabilization = assumptions["acs"]["relative_index_stabilization"]
    projected = scenarios["ce_trend"]["years"]
    if str(stabilization["through_year"]) != max(projected) or final != max(projected):
        raise ValueError("the rent indexes, CE projections and price series end in different years")
    modeled = len(projected[final]["median_diagnostics"])
    threshold = assumptions["acs"]["support_threshold"]
    support = re.fullmatch(r"min\(([^)]*)\)<(\d+)", assumptions["acs"]["support_rule"].split(";")[0])
    if not support or int(support[2]) != threshold:
        raise ValueError("the thin-support rule no longer matches its threshold")
    measures = {"unique originals": "distinct donors",
                "allocation-expected originals": "the expected donors under our population-weighted allocation",
                "donor-collapsed Kish": "a donor-collapsed Kish count"}
    support = support[1].split(", ")
    if support != list(measures):
        raise ValueError("the thin-support rule no longer uses the three counts the caption names")
    if not assumptions["acs"]["geography_method"].startswith("Population-weighted"):
        raise ValueError("the donor allocation is no longer population-weighted")
    if assumptions["acs"]["kish_interpretation"] != "Unequal-weight diagnostic; not survey-design effective sample size":
        raise ValueError("the Kish count's recorded interpretation has changed")
    diagnostics = projected[final]["median_diagnostics"]
    diagnostics = diagnostics.values() if isinstance(diagnostics, dict) else diagnostics
    for area in diagnostics:
        thin = min(area["unique_original_donor_count"], area["expected_whole_record_count"],
                   area["kish_effective_count"]) < threshold
        warning = abs(area["median_topcode_upper_bound"] - area["median_topcode_lower_bound"]) > 1e-8
        if area["thin_support"] is not thin or area["local_median_topcode_warning"] is not warning:
            raise ValueError("area support or local topcoding flag disagrees with its inputs")
    if {frozenset(d["component_topcoding_weight_shares"]) for d in diagnostics} != {
        frozenset({"rent", "electricity", "fuel", "gas", "water"})
    }:
        raise ValueError("the topcoding warnings no longer cover rent and the four utilities")
    donor = assumptions["acs"]["donor_year"]

    def rate(entry):
        return f"{entry['shrunk_annual_rate'] * 100:.2f}".replace("-", "−")

    def projection(scenario, year):
        amounts = scenarios[scenario]["years"][year]["thresholds"]
        return [f"${amounts[t]:,.0f}" for t in TENURES]

    pins["Method"] = [
        f"re-estimate each {word(len(quarters))}-quarter window",
        f"CE files available on {info}, which run through {observed_ce}",
        f"released the {dates[cutoff]['ce_files_year']} Interview files, which reach {cutoff}{observed_ce[-2:]}",
        f"CPI-U through {final} from the Congressional Budget Office's {cbo:%B %Y} projections",
        f"rebase it to the observed {anchor} average",
        f"to BLS's published {anchor} values and move them by the replicated growth since {anchor}",
        f"In the scenario with {zero} real growth, we set to {zero}",
        f"we set it to {shrinkage} the slope",
        f"over {word(len(blocks))} annual blocks of CE data ending in {blocks[0]} through {blocks[-1]}",
        f"band means in {anchor} dollars",
        f"The annual log rate is {fit['applied_log_rate']:.10f}. Its proportional equivalent is "
        f"{fit['shrunk_annual_rate']:.10f}, or {rate(fit)} percent a year",
        f"With {word(len(ten['annual_blocks']))} blocks, we estimate {rate(ten)} percent",
        f"Without the blocks ending in {omitted[0]} and {omitted[1]}, we estimate {rate(reduced)} percent",
        f"(ACS) {word(acs['observed_years'])}-year files through the {acs['start']}–{acs['end']} product",
        f"reuse the {donor} cohort",
        f"From {stabilization['first_constant_index_year']} through {final}, each area's index relative to the nation",
    ]
    origin, target = validation["origin_spm_year"], validation["target_spm_year"]
    windows = {s: {y: (v["ce_window"]["observed_quarters"], v["ce_window"]["projected_quarters"])
                   for y, v in scenarios[s]["years"].items()} for s in scenarios}
    if len({tuple(sorted(w.items())) for w in windows.values()}) != 1:
        raise ValueError("the scenarios project different CE windows")
    observed_end = quarter_index(observed_ce)
    for name, scenario in scenarios.items():
        for year, entry in scenario["years"].items():
            ce_window = entry["ce_window"]
            start_q, end_q = map(quarter_index, (ce_window["start"], ce_window["end"]))
            total = end_q - start_q + 1
            seen = max(0, min(end_q, observed_end) - start_q + 1)
            counts = windows[name][year]
            if (total != len(quarters) or end_q != quarter_index(year + quarters[-1][-2:])
                    or any(type(n) is not int for n in counts) or counts != (seen, total - seen)):
                raise ValueError(f"incorrect CE quarter counts for {name} in {year}")
    composition = next(iter(windows.values()))
    mixed = sorted(y for y, (o, p) in composition.items() if o and p)
    projected_only = sorted(y for y, (o, p) in composition.items() if p and not o)
    window_years = [*mixed, *projected_only]
    if not mixed or not projected_only or window_years[-1] != final or [int(y) for y in window_years] != list(
        range(int(window_years[0]), int(window_years[-1]) + 1)
    ):
        raise ValueError("the projected windows no longer change over in one year")
    pins["Results"] = [
        f"From {mixed[0]} through {mixed[-1]}, each window holds both observed and projected "
        f"quarters, and from {projected_only[0]} on, only projected ones",
        f"Under the CE trend, we estimate that the {final} thresholds reach " + by_tenure(projection("ce_trend", final)),
        f"With {zero} real growth, we estimate " + triple(projection("zero_real", final)),
        f"we estimate the {cutoff} renter threshold at {projection('ce_trend', cutoff)[2]} under the CE trend "
        f"and {projection('zero_real', cutoff)[2]} with {zero} real growth",
        f"Projected thresholds for the reference unit of {reference}",
        f"from CE files available on {info}",
        f"Under the CE trend, we assume real growth of {rate(fit)} percent a year in the spending of "
        f"projected CE records",
        "In each window, we re-estimate the thresholds from the records our sample rules keep. "
        f"For each tenure, we apply the percentage change in our estimate since {anchor} to BLS's "
        f"published {anchor} threshold. The {anchor} values are BLS's published thresholds",
        f"{word(target-origin)}-year test from {origin} to {target} across {validation['area_count']} areas",
        f"indexes missed Census's published values by a mean absolute {validation['mean_absolute_percentage_error']:.2f} "
        f"percent, against {validation['baseline_mean_absolute_percentage_error']:.2f} percent for carrying the {origin} indexes",
        f"projected {target} indexes with Census's for {validation['area_count']} areas",
        f"For the {modeled} modeled areas in the {final} window, the support rows give, across areas, the "
        f"range of {word(len(support))} counts of the {donor} donor records behind each area: "
        + ", ".join(list(measures.values())[:-1]) + ", and " + list(measures.values())[-1]
        + ", which reflects unequal weights but is not a survey-design effective sample size",
        f"smallest of the {word(len(support))} falls below {threshold}. Local topcoding warnings flag areas "
        "whose own median may depend on topcoded rents or utility charges",
    ]
    majority = "more than half" if min(spending) > 50 else "at most half"
    if not (pce["rules"][VARIANT]["periods"][later][MAE] < periods[later][MAE]
            and pce["rules"][VARIANT]["periods"][earlier][MAE] > periods[earlier][MAE]):
        raise ValueError("the relative performance of the two aggregate consumption rules has changed")
    pins["Discussion"] = [
        f"From {date_span}, BLS's thresholds grew {extent((b-new for b in new_bls), 0)} points more than CPI-U",
        f"accounts for {majority} of the {period} gap",
        f"would still have left {left} percent of the gap",
        f"For {horizon}-year projections, our adaptation of Corinth's rule beats both price rules over {earlier} and {later}",
        f"Over {later}, the only years we can test it, replication growth does better",
        f"With {years} target years, we cannot rank the replication runs",
        f"when we add {last}, our main run and the item-level run with home internet but without benefits "
        "reverse their order",
        "The composite variant of the aggregate-consumption rule differs from our adaptation of Corinth's "
        f"rule only in its price index. It beats our adaptation over {later} and loses to it over {earlier}",
        f"Our registered forecast covers only {last}",
        f"revised {revised_start} thresholds and corrected its {revision_span} thresholds in "
        + date.fromisoformat(revision).strftime("%B %Y"),
        f"The {cutoff} window also contains a gap",
        f"Our {date.fromisoformat(rolling['information_date']):%B} scenarios predate the {dates[cutoff]['ce_files_year']} files",
        f"treat the missing months in its {cutoff} thresholds",
    ]
    pins["Appendix A: Reproducibility {#reproducibility .unnumbered}"] = [
        f"behind the registered forecast and the {recorded} receipts",
        "It rebuilds the rules for replication growth and composite prices from the forecast's recorded "
        f"growth ratios, and the CPI-U rule from annual CPI-U levels, with {last} averaged over the "
        f"{observed} months BLS published",
    ]
    return pins
