"""Generate the article's replication tables from the pinned CE receipts."""

import argparse
from pathlib import Path

import replication_text as text
from build_inkind_tables import dollars, markdown_table
from inkind_inputs import (
    CELLS, DEFINITION_RUN, MAIN_RUN, STAGES, TENURES, YEARS, load_inkind,
    path_figures, published_standard_errors, replication_figures, uncertainty_figures,
)

REPO = Path(__file__).resolve().parents[1]
LABELS = [text.TENURE_LABELS[t] for t in TENURES]


def span(values, suffix="%", collapse=False):
    # Keep both ends when a range straddles zero even if both round to zero.
    low, high = f"{min(values):+.2f}", f"{max(values):+.2f}"
    bounds = (low,) if collapse and low == high else (low, high)
    return " to ".join(("0.00" if value in ("-0.00", "+0.00") else value) + suffix for value in bounds)


def summary(row):
    return [span(row["gaps"].values()), f"{row['mad']:.2f}%", f"{row['above']} of {len(row['gaps'])}"]


def documented():
    fields = ("rule", "main", "class", "source", "alternative")
    rows = [[row[key] for key in fields] for row in text.TABLE1_ROWS]
    lines = markdown_table(text.TABLE1_COLUMNS, rows).splitlines()
    lines[1] = "|:------------------|:----------------------|:----------------|:----------------------|:----------------------|"
    return "\n".join(lines) + "\n"


def tables(inputs, errors):
    figures = replication_figures(inputs["components"])
    main = figures["runs"][MAIN_RUN]
    definitions = figures["runs"][DEFINITION_RUN]["with_in_kind"]
    levels, uncertainty = [], []
    for y, t in CELLS:
        label = text.TENURE_LABELS[t]
        levels.append([
            y, label, dollars(main["with_in_kind"]["levels"][y, t]), dollars(figures["published"][y, t]),
            *(f"{main[s]['gaps'][y, t]:+.2f}%" for s in STAGES),
        ])
        se = errors["level_errors"][y, t]
        lift = errors["lifts"][t][y]
        uncertainty.append([
            y, label, dollars(se["without"]), dollars(se["with"]), dollars(se["bls"]), f"{se['ratio']:.2f}",
            f"{lift['estimate']:.2f}% ({lift['standard_error']:.2f})",
        ])

    comparison = [
        [y, *(f"{definitions['gaps'][y, t]:+.2f}% / {main['with_in_kind']['gaps'][y, t]:+.2f}%" for t in TENURES)]
        for y in YEARS
    ]
    alternatives = []
    for spec in text.ALTERNATIVES:
        row = figures["alternatives"][spec["key"]]
        cells = "All 21" if spec["cells"] == "all" else "2024-2025 (6)"
        shift = "Moves no record" if row["unmoved"] else span(row["shifts"].values(), "")
        alternatives.append([spec["label"], cells, *summary(row), shift])

    terms = []
    for label in [name for name, _ in text.TERM_ROWS] + ["Total gap"]:
        terms.append([label, *(
            span([figures["terms"][y, t][label] for y in YEARS], "", collapse=True) for t in TENURES
        )])

    path = path_figures(inputs["components"], figures["published"])
    stages = []
    for label, key in text.PATH_ROWS:
        row = path[key]
        effect = span(row["effects"].values()) if "effects" in row else "-"
        stages.append([label, *summary(row), effect])

    return {
        "documented.md": documented(),
        "main_levels.md": markdown_table(
            ["Year", "Tenure", "Ours", "BLS", "Out-of-pocket", "With home internet", "With both"], levels,
            (5, 12, 7, 7, 8, 10, 7),
        ),
        "definitions_comparison.md": markdown_table(["Year", *LABELS], comparison, (5, 15, 15, 15)),
        "alternatives.md": markdown_table(
            ["Alternative", "Cells", "Changed run's gaps", "Mean absolute deviation", "Above BLS", "Shift, points"],
            alternatives, (23, 8, 11, 10, 7, 10),
        ),
        "gap_terms.md": markdown_table(["Term", *LABELS], terms, (15, 12, 12, 12)),
        "path.md": markdown_table(
            ["Stage", "Gaps", "Mean absolute deviation", "Above BLS", "Effect, percent of the stage before"],
            stages, (21, 11, 10, 7, 13),
        ),
        "standard_errors.md": markdown_table(
            ["Year", "Tenure", "Without benefits", "With benefits", "BLS", "Ratio to BLS", "Benefits' lift"],
            uncertainty, (5, 12, 8, 8, 6, 6, 9),
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=REPO)
    output = parser.parse_args().output_root / "paper/tables"
    inputs = load_inkind(REPO / "data/inkind", REPO / "data/current")
    errors = uncertainty_figures(inputs, published_standard_errors(REPO / "data"))
    output.mkdir(parents=True, exist_ok=True)
    for name, body in tables(inputs, errors["runs"][MAIN_RUN]).items():
        (output / name).write_text(body)


if __name__ == "__main__":
    main()
