"""Local figure checks for check_manuscript, grouped by manuscript heading.

Use source precision before formatting. The two exceptions are the accounting
and registration benchmark tables, which already print the required precision.
"""

from __future__ import annotations

import calendar
import csv
import json
import re
from datetime import date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from forecasting.scripts.build_pce_rule import VARIANT, WEIGHTS, FRED
from forecasting.scripts.build_text_figures import SPAN, TENURES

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


def table(repo, name):
    lines = (repo / "forecasting/tables" / f"{name}.md").read_text().splitlines()
    return [[v.strip(" *%") for v in row.strip("|").split("|")] for row in lines[2:]]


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
    horizon = word(int(last) - int(base))
    years = word(len(targets))
    tenures = word(len(scores["tenures"]))
    cells = sum(len(row) for row in cpi["cells"].values())
    runs = scores["runs"]
    stages = runs["package"]["stages"]
    stage_count = word(len(stages))
    feasible = [r["stages"] for r in runs.values() if r["feasible"]]
    internet = [s for run in feasible for s in run.values() if s["within_one_standard_error"] is not None]
    all_mae = extent(s[MAE] for run in feasible for s in run.values())
    item = runs["package_item_level"]["stages"]["without_in_kind"]
    definitions = runs["package_bls_definition"]["stages"]["without_in_kind"]
    summary = stages["without_home_internet"]
    se = extent(v for run in internet for v in run["growth_standard_error_range_points"])
    within = extent((s["within_one_standard_error"] for s in internet), 0)
    retrospective = extent(s[MAE] for run in runs.values() if not run["feasible"]
                           for s in run["stages"].values() if s["within_one_standard_error"] is not None)
    quarters = ce["results"][last]["quarters"]
    prior = ce["results"][base]["quarters"]
    window = word(len(quarters) // 4)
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
    vintage, = {date.fromisoformat(v).strftime("%B %d") for v in pce["vintages"].values()}

    def mae(rule, period):
        return f"{pce['rules'][rule]['periods'][period][MAE]:.2f}"

    variant_wins = sum(
        pce["rules"][VARIANT]["periods"][span][MAE] < pce["rules"]["cpi_u"]["periods"][span][MAE]
        for span in (earlier, later)
    )

    dates = {str(row["target_year"]): row for row in releases["current_method"]}
    for year in targets:
        if dates[year]["ce_release"]["date"] >= dates[year]["december_cpi"]["date"]:
            raise ValueError(f"CE release did not precede December CPI for {year}")
    release = dates[last]["thresholds"]["date"]
    cutoff = str(max(map(int, dates)))
    final = max(rolling["assumptions"]["price_projections"])
    ev = evaluation["rules"]
    committed = ev["Amended nowcast (50/50 blend, committed)"]
    shortfalls = [f"{-100 * committed['errors'][t]:.2f}" for t in TENURES]
    growth = figures["growth_2022_2025"]
    period = "–".join(SPAN)
    start = SPAN[0]
    accounts = figures["accounting"]
    n_benefits = word(len(accounts["shared_benefits"]) + len(accounts["tenure_benefits"]))
    gap, parts, (prices, benefits, spending, separate, other) = accounting(repo)
    n_parts = word(len(parts[0]))
    share_prices = extent(prices, 0)
    share_spending = extent(spending, 0)

    pins = {}
    pins["abstract"] = [
        f"From {date_span}, BLS's thresholds rose {extent(new_bls, 0)} percent and CPI-U rose {new:.0f} percent",
        f"score {number} rules that project each threshold {horizon} year ahead from the last published one",
        f"Over {later}, CPI-U misses BLS's thresholds by a mean absolute {cpi[MAE]:.2f} percent",
        f"composite of the threshold basket's CPI components misses by {comp[MAE]:.2f} percent",
        f"thresholds with {window}-year averages of per-capita personal consumption expenditures, "
        f"misses by {mae('pce', later)} percent",
        f"Over {earlier}, it misses by {mae('pce', earlier)} percent, against {mae('cpi_u', earlier)} percent for CPI-U",
        f"Survey files misses by {all_mae} percent over {later} across the replication runs",
        f"{years} overlapping years cannot rank them",
        f"Before BLS published its {last} thresholds",
        "fell short by " + by_tenure(f"{v} percent" for v in shortfalls),
        f"beyond BLS's own price index supplies {share_spending} percent of the thresholds' {period} growth beyond CPI-U",
    ]
    pins["Introduction"] = [
        f"published the {last} thresholds on {full_date(release)}",
        f"against the {published_rate:.1f} percent it published with BLS's {base} thresholds",
        f"put the {base} SPM poverty rate",
        f"from {window} years of CE Interview spending",
        f"with the {window}-year average of per-capita personal consumption expenditures",
        f"score {number} rules against BLS's thresholds, {horizon} year ahead",
        f"{word(aggregates).capitalize()} of them need only published aggregates",
        f"score those {word(aggregates)} over {earlier} under BLS's earlier method and over {later} under its revised one",
        f"other {word(len(rules.keys() - pce['rules'].keys()))} need CE microdata",
        f"score them over {later}, the years our replication covers",
        f"Before BLS published its {last} thresholds",
        f"project the CE and rent records to {final}",
    ]
    family = rolling["reference_family"]
    methodology = revised["methodology"]
    lower, upper = re.search(r"(\d+th)-(\d+rd) percentile", methodology["anchor"]).groups()
    original = corrected["segments"]["published_2005_2019"]["methodology"]
    lo, hi = map(int, re.findall(r"\d+", original["anchor"]))
    old_window = sum(map(int, re.findall(r"T[+-](\d+)", original["ce_window"])))
    revised_start = min(revised["years"])
    pins["How BLS sets the thresholds"] = [
        f"reference unit of {word(family['adults'])} adults and {word(family['children'])} children in each of "
        f"{tenures} housing tenures",
        f"Since its revised {revised_start} thresholds",
        f"mean of the {lower} to {upper} percentiles, multiplies it by {1 + accounts['other_multiplier']:.1f}",
        f"sets the threshold at {100 * methodology['median_share']:.0f} percent",
        f"value of {n_benefits} in-kind benefits",
        f"bases its {base} thresholds on CE interviews from {prior[0]} through {prior[-1]}",
        f"represent the years {prior[0][:4]} through {int(base)-1}",
        f"builds as a {word(len(calendar.month_name) - 1)}-month annual average",
        f"For its {old_span} thresholds, BLS used the {word(old_window)} most recent years",
        f"band around the {(lo+hi)//2}rd percentile",
        f"reissued its {revision_span} thresholds on {full_date(revision)}",
        f"with its revised {revised_start} thresholds, and against the {last} thresholds BLS published in "
        + date.fromisoformat(release).strftime("%B %Y"),
    ]
    pins["Cumulative growth"] = [
        f"From {old_span.replace('–', ' to ')}, BLS's thresholds rose {extent(old_bls, 1)} percent and CPI-U {old:.1f} percent",
        f"From {date_span}, they rose {extent(new_bls, 1)} percent and CPI-U {new:.1f} percent",
        f"Over the {ordinal(len(pce['rules']['cpi_u']['periods']))} span, CPI-U alone would have "
        f"left the {last} thresholds {residual} percent below BLS's",
        f"rule's chained {horizon}-year growth factors",
        f"The {old_span} span uses BLS's earlier method and the {new_span} span its revised one",
    ]
    pins[f"Why CPI-U falls short, {period}"] = [
        f"From {start} to {last}, CPI-U rose {growth['cpi_u_percent']:.2f} percent and BLS's FCSUti index "
        f"{growth['fcsuti_percent']:.2f} percent",
        "thresholds rose " + by_tenure(f"{growth['thresholds_percent'][t]:.2f} percent" for t in TENURES),
        f"including the {n_benefits} in-kind benefits",
        f"growth beyond CPI-U into {n_parts} parts",
        f"index's growth factor from {start} to {last}",
        f"points of the {start} threshold, the {n_parts} parts",
        f"For owners with mortgages, the threshold outgrew CPI-U by {gap[0]} points",
        f"index's lead over CPI-U supplies {parts[0][0]} of those points, benefits {parts[0][1]} "
        f"and out-of-pocket spending beyond the index {parts[0][2]}",
        f"owners without mortgages, the parts are {triple(parts[1])} of {gap[1]} points",
        f"for renters {triple(parts[2])} of {gap[2]} points",
        f"Prices therefore supply {share_prices} percent of the growth beyond CPI-U, benefits "
        f"{extent(benefits, 1)} percent and out-of-pocket spending {share_spending} percent",
        f"Other share, the {accounts['other_multiplier']:.1f} multiplier's part",
        f"benefits supply {triple(benefits)} percent",
        f"benefits supply {triple(separate)} percent, and out-of-pocket spending with Other {triple(other)} percent",
        f"BLS's {period} threshold growth beyond CPI-U in {n_parts} parts, in points of the {start} threshold",
        f"accounts for only {share_prices} percent of the gap",
    ]

    missing = pce["cpi_cross_check_skipped_years"]
    months_by_series = set()
    for series_id in missing:
        with (repo / "forecasting/data/pce" / (FRED[series_id] + ".csv")).open() as f:
            months_by_series.add(tuple(row[0][5:7] for row in csv.reader(f)
                                       if row[0].startswith(last + "-") and row[1]))
    months, = months_by_series
    absent, = set(range(1, 13)) - set(map(int, months))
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
    weights = [WEIGHTS[k] for k in ("CUUR0000SAF", "CUUR0000SAA", "CUUR0000SAH1", "CUUR0000SAH2", "CUUR0000SEED")]
    population = (repo / "forecasting/data/pce/PROVENANCE.md").read_text()
    age = re.search(r"population aged (\d+) and over", population)[1]
    proxy = float(re.search(r"plus ([\d.]+)", pce["rules"]["pce"]["specification"])[1])
    pins[f"{number.capitalize()} projection rules"] = [
        f"with weights of {', '.join(map(str, weights[:-1]))} and {weights[-1]} (normalized by their sum of "
        f"{sum(weights)}) on the CPI-U indexes for food and beverages, apparel, shelter, fuels and utilities, "
        "and telephone services",
        f"From {first} to {last}, a fixed-base version of the composite grew within "
        f"{composite_gap_bound(evaluation['composite_vs_bls_fcsuti_gap_pp'].values())} points",
        f"published no {month} {last} index for most CPI series, including all {word(len(missing))} our rules use",
        f"For its {last} thresholds, BLS filled that month",
        f"rules average the {observed} months BLS published",
        f"population aged {age} and over",
        f"a price index that grows {100 * proxy:.1f} point a year faster than CPI-U",
        f"The {window}-year window matches",
        f"vintage published on {vintage} of year",
        f"each of BLS's {tenures} tenure thresholds",
        f"score {word(sum(k == VARIANT for k in pce['rules']))} variant",
        f"window ends with the {q_end} quarter of the target year",
        f"public Interview files hold the {q_end} quarter of the following year",
        f"later, through the {ordinal(int(original['ce_window'][-1]))} quarter after the target year",
        f"from {first} to {last} the release came out before December CPI",
        f"The {dates[last]['ce_files_year']} files, which complete the {last} window, came out on "
        f"{full_date(date_ce.isoformat())}, almost {approximate(delay)} months later in the year than "
        f"the {dates[base]['ce_files_year']} files",
        f"December {last} CPI on {full_date(dates[last]['december_cpi']['date'])}",
        f"the {dates[cutoff]['ce_files_year']} files, which complete the {cutoff} window, on "
        f"{full_date(dates[cutoff]['ce_release']['date'])}",
        f"All {number} rules could therefore project each threshold about {approximate(min(lags))} to "
        f"{approximate(max(lags))} months before BLS",
        f"completed the {same_day[0]} and original {same_day[1]} windows on the same days",
        f"released the {release_years['released'][0]} thresholds, published those for "
        f"{triple(release_years['published'])}, and finalized those for {' and '.join(release_years['finalized'])}",
        f"give no day for {next(t for t in targets if len(dates[t]['thresholds']['date']) == 7)}",
        f"composite on a fixed {revised_start} base, with CPI-U as BLS's {last} page gives it",
        f"average of the {observed} months BLS published",
    ]
    pins[f"Price and aggregate-consumption rules, {earlier[:4]}–{last}"] = [
        f"Over {earlier}, with PCE as published each February, it misses BLS's thresholds by a mean absolute "
        f"{mae('pce', earlier)} percent, against {mae('cpi_u', earlier)} percent for CPI-U and "
        f"{mae('fcsuti_cpi', earlier)} percent for composite prices",
        f"Over {later}, it misses by {mae('pce', later)} percent, against {mae('cpi_u', later)} "
        f"and {mae('fcsuti_cpi', later)} percent",
        f"composite variant shows how little {years} years can settle",
        f"Over {later}, it misses by {mae(VARIANT, later)} percent, better than Corinth's version",
        f"Over {earlier}, it misses by {mae(VARIANT, earlier)} percent, worse than Corinth's",
        f"all-items CPI-U for its {old_span} thresholds",
        f"{ordinal(len(pce['rules'][VARIANT]['periods']))} period, when the FCSUti index outgrew CPI-U by "
        f"{growth['fcsuti_percent'] - growth['cpi_u_percent']:.2f} points "
        f"from {start} to {last}",
        f"{horizon.capitalize()}-year projection errors",
        f"largest absolute error over {tenures} tenures",
        f"population as published on {vintage}",
    ]

    def annual(y):
        return extent((c["bls_growth_percent"] for c in summary["cells"][y].values()), 1)

    peaks = price_peaks(cpi, comp)
    signed = f"{replication['mean_signed_error_percent']:.2f}".replace("-", "−")
    pins[f"All {number} rules, {later}"] = [
        f"Over {later}, CPI-U falls short of BLS in {cpi['below_bls']} of {cells} tenure-years and "
        f"composite prices in {comp['below_bls']}",
        f"largest misses come in {peaks[0]} and {peaks[1]}, when BLS's thresholds grew "
        f"{annual(peaks[0])} percent and {annual(peaks[1])} percent",
        f"CE replication growth misses by a mean absolute {replication[MAE]:.2f} percent, falls short in "
        f"{replication['below_bls']} of {cells} cells and has a mean signed error of {signed} percent",
        f"equal blend misses by {blend[MAE]:.2f} percent and, like the composite it averages in, "
        f"falls short in {blend['below_bls']} of {cells} cells",
        f"Mean absolute error of {horizon}-year projections across the {tenures} tenures",
        f"over all {cells} tenure-years",
        f"inputs recorded in {recorded}",
    ]
    pins["The growth rule under each replication definition"] = [
        f"builds its thresholds {word(len(feasible))} ways",
        f"Each comes in {stage_count} stages",
        f"home internet and the {n_benefits} imputed benefits",
        f"mean absolute error ranges from {extent(s[MAE] for s in internet)} percent across the "
        f"{word(len(internet))} runs with home internet",
        f"item-level replication with home internet scores best, at {item[MAE]:.2f} percent",
        f"published-definitions run with home internet worst, at {definitions[MAE]:.2f} percent",
        f"summary-based run without home internet, which uses, scores {summary[MAE]:.2f} percent",
        f"raise it for the other {word(sum(r['with_in_kind'][MAE] > r['without_in_kind'][MAE] for r in feasible))}",
        f"growth rule's {horizon}-year projection errors, {later}",
        f"in each of its {stage_count} stages",
        "counts errors within one standard error",
        f"Deflated with BLS's own FCSUti index, the same runs miss by {retrospective} percent",
    ]
    short_span = f"{first}–{base}"
    if summary[SHORT] >= item[SHORT] or summary[MAE] <= item[MAE]:
        raise ValueError("including the final year no longer reverses the two replication scores")
    extra_years = "single" if int(last) - int(base) == 1 else word(int(last) - int(base))
    pins[f"What {years} years can show"] = [
        f"{years.capitalize()} target years cannot rank",
        f"windows share {len(set(quarters) & set(prior))} of their {len(quarters)} quarters",
        f"the {tenures} tenures share one pooled spending distribution",
        f"For the {word(len(internet))} runs with home internet, the replicate standard errors of annual "
        f"growth run from {se} points, and {within} of each run's {cells} errors fall within one standard error",
        f"A {extra_years} year changes the order",
        f"Over {short_span}, the summary-based run without home internet misses by {summary[SHORT]:.2f} percent "
        f"and the item-level run with home internet by {item[SHORT]:.2f} percent",
        f"With {last} added, the order reverses, to {summary[MAE]:.2f} and {item[MAE]:.2f} percent",
        f"aggregate-consumption rule in {later}",
        f"Over {later}, the price rules fall short of BLS in {cpi['below_bls']} and {comp['below_bls']} "
        f"of {cells} tenure-years, and replication growth in {replication['below_bls']}",
        f"The registered {last} forecast, next, is the one projection we committed",
    ]
    pins[f"The registered {last} forecast"] = []

    amended_on = re.search(r"\d{4}-\d{2}-\d{2} composite repair", now["method"])[0][:10]
    manifest = (repo / "data/COMMITMENT-MANIFEST.txt").read_text()
    archived_on = re.search(r"both tags date (\d{4}-\d{2}-\d{2})", manifest)[1]
    original = ev["Original nowcast (pre-repair blend)"]
    amendments = [100 * abs(committed["values"][t] / original["values"][t] - 1) for t in TENURES]
    benchmark = {row[0]: row[-1] for row in table(repo, "backtest")}
    rank = sorted(map(float, benchmark.values())).index(float(benchmark["CE replication growth ratio"])) + 1
    length = word(len(targets) - 1)
    ratios = now["components"]
    benchmark_growth = extent((100 * (ratios[t]["replication_ratio"] - 1) for t in TENURES), 1)
    pins["What we registered"] = [
        f"Before BLS published its {last} thresholds on {full_date(release)}",
        f"equal blend to BLS's corrected {base} thresholds",
        f"complete {last} CE window, {quarters[0]} through {quarters[-1]}",
        f"composite used CPI for {observed} months of {last}",
        f"published no {month} {last} index",
        f"On {full_date(amended_on)}, we amended",
        f"amendment moved the forecasts by {extent(amendments, 1)} percent",
        f"On {full_date(archived_on).split(',')[0]}, we archived both versions",
        f"evidence for the rules was a {length}-year benchmark, {short_span}",
        f"CE replication growth missed by a mean absolute {benchmark['CE replication growth ratio']} percent, "
        f"the equal blend {benchmark['50/50 blend (FCSUti CPI + replication)']} percent, "
        f"composite prices {benchmark['FCSUti-composite CPI aging']} percent and "
        f"CPI-U {benchmark['All-Items CPI-U aging']} percent",
        f"moved replication growth to {ordinal(rank)} place in that benchmark",
        f"The {length}-year benchmark available at registration: {horizon}-year projection errors, {short_span}",
        f"composite on a fixed {revised_start} base",
        "registered values were " + by_tenure(f"${committed['values'][t]:,.2f}" for t in TENURES),
        f"Our replication grew {benchmark_growth} percent from {base} to {last}, "
        f"the composite {100 * (ratios['renter']['price_ratio'] - 1):.1f} percent and "
        f"CPI-U {100 * (evaluation['cpi_u_ratio_pinned'] - 1):.1f} percent",
        f"The registered {last} forecast for the reference unit",
        f"blend applied to BLS's corrected {base} threshold",
    ]

    errors = actual["standard_errors"]
    misses = {t: evaluation["actual_2025"][t] - committed["values"][t] for t in TENURES}
    owner_count = sum(abs(misses[t]) <= errors[t] for t in TENURES[:2])
    rent = figures["rental_assistance_per_renter"]
    renter = figures["renter_growth_2024_2025"]

    def dollars(name):
        return f"${rent[name][base]:,.0f} to ${rent[name][last]:,.0f}"

    pins["How it scored"] = [
        # The prose scan replaces the table reference inside parentheses with a space.
        "BLS published " + triple(f"${evaluation['actual_2025'][t]:,.0f}" for t in TENURES)
        + " ( ), with standard errors of " + triple(f"${errors[t]:,.0f}" for t in TENURES),
        f"registered blend fell short by {triple(shortfalls)} percent, a mean absolute error of "
        f"{100 * committed['mae']:.2f} percent",
        f"The {word(owner_count)} owner forecasts fell within one of BLS's standard errors",
        f"renter forecast fell {misses['renter'] / errors['renter']:.1f} standard errors short, "
        f"by ${misses['renter']:,.2f}",
        f"CE replication growth alone would have missed by {100 * ev['CE replication growth ratio alone']['mae']:.2f} percent, "
        f"composite prices by {100 * ev['FCSUti-composite CPI aging alone']['mae']:.2f} percent and "
        f"CPI-U by {100 * ev['All-Items CPI-U aging (status quo)']['mae']:.2f} percent",
        f"superseded version of the blend would have missed by {100 * original['mae']:.2f} percent",
        f"rule against BLS's published {last} thresholds",
        f"BLS's published {last} thresholds and the registered forecast",
        f"each one's growth from BLS's corrected {base} threshold",
        f"BLS's renter threshold grew {renter['published_percent']:.2f} percent, against "
        f"{100 * (ratios['renter']['replication_ratio'] - 1):.2f} percent for our replication and "
        f"{100 * (ratios['renter']['blend_ratio'] - 1):.2f} percent for the blend",
        f"Without the in-kind benefits' terms in both years, BLS's renter threshold grows "
        f"{renter['without_benefits_percent']:.2f} percent, and rental assistance alone "
        f"accounts for {renter['rental_assistance_points']:.2f} of the {renter['benefits_points']:.2f}-point difference",
        f"BLS's rental assistance per renter in the band rose from {dollars('bls')}",
        f"rise from {dollars('package_item_level')} with our item-level replication",
        f"from {dollars('package')} with the summary-based run",
        f"The {last} scores in",
        f"The {years}-year comparison's replication, built later with a different sample policy, misses {last} by "
        f"{replication['annual_mean_absolute_error_percent'][last]:.2f} percent, and its blend by "
        f"{blend['annual_mean_absolute_error_percent'][last]:.2f} percent",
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
    anchor = str(rolling["national_anchor_year"])
    acs = scenarios["ce_trend"]["years"][anchor]["acs_window"]
    validation = rolling["validation"]["acs"]
    observed_ce = assumptions["ce"]["latest_observed_quarter"]
    zero = "zero" if scenarios["zero_real"]["real_growth_rate"] == 0 else "nonzero"
    half = "half" if fit["shrinkage"] == .5 else str(fit["shrinkage"])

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
        f"rebased to the observed {anchor} average",
        f"to BLS's published {anchor} values and move them by the replicated growth since {anchor}",
        f"We report {word(len(scenarios))} scenarios. One sets to {zero}. The other takes {half} the slope",
        f"over {word(len(blocks))} annual blocks of CE data ending in {blocks[0]} through {blocks[-1]}, "
        f"which gives real growth of {rate(fit)} percent a year",
        f"With {word(len(ten['annual_blocks']))} blocks, the same method gives {rate(ten)} percent",
        f"Without the blocks ending in {omitted[0]} and {omitted[1]}, it gives {rate(reduced)} percent",
        f"nor the {zero}-growth scenario",
    ]
    origin, target = validation["origin_spm_year"], validation["target_spm_year"]
    pins["Results"] = [
        f"Under the CE trend, the {final} thresholds reach " + by_tenure(projection("ce_trend", final)),
        f"With {zero} real growth, they reach " + triple(projection("zero_real", final)),
        f"the {cutoff} renter threshold comes out at {projection('ce_trend', cutoff)[2]} under the CE trend "
        f"and {projection('zero_real', cutoff)[2]} with {zero} real growth",
        f"the {word(len(scenarios))} scenarios put different units",
        f"CE files available on {info}. The {anchor} values are BLS's published thresholds",
        f"(ACS) {word(acs['observed_years'])}-year files through the {acs['start']}–{acs['end']} product",
        f"reuse the {assumptions['acs']['donor_year']} cohort",
        f"{word(target-origin)}-year test from {origin} to {target} across {validation['area_count']} areas",
        f"indexes missed Census's published values by a mean absolute {validation['mean_absolute_percentage_error']:.2f} "
        f"percent, against {validation['baseline_mean_absolute_percentage_error']:.2f} percent for carrying the {origin} indexes",
        f"test covers {word(target-origin)} geographic step",
        f"the {word(target-origin)}-year ACS test, donor support in the {final} window",
    ]
    pins["Discussion"] = [
        f"From {date_span}, they grew {extent((b-new for b in new_bls), 0)} points more than CPI-U",
        f"supplies more than half of the {period} gap" if min(spending) > 50 else "spending share no longer exceeds half",
        f"would still have left {extent((100-v for v in prices), 0)} percent of the gap",
        f"beats CPI-U over {earlier} and {later}",
        f"replicated CE thresholds does better over {later}",
        f"{years.capitalize()} years can separate some rules",
        f"{horizon.capitalize()} year more or less reverses their order",
        f"scores best in {word(variant_wins)} period can also lose in another, as the composite variant",
        f"Our {last} forecast is the one score we registered in advance, and it is a {extra_years} year",
        f"revised {revised_start} thresholds and corrected its {revision_span} thresholds in "
        + date.fromisoformat(revision).strftime("%B %Y"),
        f"The {cutoff} window also holds a gap",
        f"its {cutoff} thresholds will treat the missing months",
    ]
    return pins
