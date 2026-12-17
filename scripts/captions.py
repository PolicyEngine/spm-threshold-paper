"""Tie each article caption to its own include, column labels and row order."""

import replication_text as text
from inkind_inputs import TENURES, YEARS

# Section ID -> (table ID, included file, whitespace-normalized caption).
CAPTIONS = {
    "documented": (
        "documented", "documented.md",
        "What BLS documents and what we assume. For each rule, we list the main run's treatment, its "
        "class, any public source and any alternative we test. @tbl-alternatives reports each tested "
        "alternative's effect. In the main run and the published-definitions run, we take clothing "
        "from FMLI's apparel summary, which omits some of what Garner and Munoz count as apparel.",
    ),
    "main": (
        "main-levels", "main_levels.md",
        "Our main run's thresholds against BLS's published thresholds. For the reference family, we "
        "show our threshold with home internet and the five imputed benefits, as the mean of five "
        "implicates, beside BLS's, in dollars. We then show the signed gap from BLS's threshold in "
        "percent at three stages: out-of-pocket spending alone, with home internet, and with home "
        "internet and the benefits.",
    ),
    "published-run": (
        "definitions", "definitions_comparison.md",
        "Signed gap from BLS's published thresholds in percent, with home internet and the five "
        "imputed benefits, first under the published definitions and then in the main run. In both "
        "runs, we take clothing from FMLI's apparel summary, which omits some of what Garner and "
        "Munoz count as apparel.",
    ),
    "alternatives": (
        "alternatives", "alternatives.md",
        "What each tested alternative changes, with home internet and the five imputed benefits. For "
        "each alternative, we give the cells it covers; the range and mean absolute deviation of the "
        "changed run's signed gaps, and the number of cells in which its thresholds exceed BLS's; and "
        "the range of its shift in points of BLS's threshold. We re-estimate the percentile band under each alternative. We measure each shift "
        "as the changed run's gap less the main run's, except in the two clothing rows on the "
        "published-definitions run, where we subtract that run's gap. In both baseline runs, we take "
        "clothing from FMLI's apparel summary, which omits some of what Garner and Munoz count as "
        "apparel.",
    ),
    "terms": (
        "terms", "gap_terms.md",
        "The main run's gap by term, in points of BLS's threshold, across the seven years for each "
        "tenure. We keep the 0.2 × FCSUti term (Other) separate, as BLS publishes it. For each "
        "tenure-year, the terms sum to the gap in @tbl-main-levels.",
    ),
    "path": (
        "path", "path.md",
        "One path from the CE's own summaries to the main run. For each stage, we give the range and "
        "mean absolute deviation of the signed gaps across the 21 tenure-years, the number of cells "
        "in which our thresholds exceed BLS's, and the stage's effect on our thresholds in percent of "
        "the stage before. At every stage, we "
        "take clothing from FMLI's apparel summary, which omits some of what Garner and Munoz count "
        "as apparel.",
    ),
    "standard-errors": (
        "standard-errors", "standard_errors.md",
        "Standard errors of the main run's thresholds by balanced repeated replication, in dollars, "
        "without and with the five imputed benefits, against BLS's published standard errors. We "
        "divide our standard error with the benefits by BLS's for the ratio. We also give the rise in each threshold when we add the benefits, in percent, with its standard "
        "error in parentheses.",
    ),
}


def _layouts():
    tenures = tuple(text.TENURE_LABELS[t] for t in TENURES)
    cells = [(year, tenure) for year in YEARS for tenure in tenures]
    return {
        "documented": (text.TABLE1_COLUMNS, [(r["rule"],) for r in text.TABLE1_ROWS]),
        "main": (("Year", "Tenure", "Ours", "BLS", "Out-of-pocket", "With home internet", "With both"), cells),
        "published-run": (("Year", *tenures), [(y,) for y in YEARS]),
        "alternatives": (
            ("Alternative", "Cells", "Changed run's gaps", "Mean absolute deviation", "Above BLS", "Shift, points"),
            [(r["label"], "All 21" if r["cells"] == "all" else "2024-2025 (6)") for r in text.ALTERNATIVES],
        ),
        "terms": (("Term", *tenures), [(label,) for label, _ in text.TERM_ROWS] + [("Total gap",)]),
        "path": (
            ("Stage", "Gaps", "Mean absolute deviation", "Above BLS", "Effect, percent of the stage before"),
            [(label,) for label, _ in text.PATH_ROWS],
        ),
        "standard-errors": (
            ("Year", "Tenure", "Without benefits", "With benefits", "BLS", "Ratio to BLS", "Benefits' lift"),
            cells,
        ),
    }


def _matches_table(path, header, labels):
    if not path.is_file():
        return False
    lines = path.read_text().splitlines()
    rows = [tuple(cell.strip() for cell in line.strip("|").split("|")) for line in lines]
    return (
        len(rows) == len(labels) + 2
        and rows[0] == header
        and all(len(row) == len(header) for row in rows)
        and [row[:len(labels[0])] for row in rows[2:]] == labels
    )


def check_captions(sections, tables):
    """Check a single complete caption block in each normalized section."""
    layouts = _layouts()
    results = []
    for section, (tag, name, caption) in CAPTIONS.items():
        body = sections.get(section, "")
        marker = "::: {#tbl-" + tag + "}"
        include = "{{< include tables/" + name + " >}}"
        ok = (
            body.count(marker) == body.count(include) == 1
            and f"{marker} {include} {caption} :::" in body
            and _matches_table(tables / name, *layouts[section])
        )
        results.append((f"tbl-{tag} caption, columns and row order", ok))
    return results
