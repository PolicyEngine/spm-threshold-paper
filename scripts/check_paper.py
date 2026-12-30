"""Pre-render guard: fail the build if the paper drifts from the data.

Wired into ``_quarto.yml`` as a pre-render step and run by CI on every
push to master and every pull request. It fails when:

(a) the committed tables differ from what the generators regenerate
    from the artifacts in ``data/`` — with an explicit allowlist of
    generated tables, so a missing or extra table also fails;
(b) any QMD ``{{< include tables/... >}}`` names a table outside that
    allowlist, or the paper leaves out an article table; the archived
    tables and the forecasting tables are generated
    and byte-checked but never included;
(c) ``data/SHA256SUMS`` does not list exactly the artifacts present in
    ``data/`` or any listed hash mismatches (an emptied manifest fails),
    or ``data/inkind`` fails ``inkind_inputs.load_inkind``: its own
    manifest, provenance, and the receipts' agreement with each other and
    with the out-of-pocket replication in ``data/current``; or a receipt
    differs from the SHA-256 and calculator commit that
    ``inkind_inputs.RECEIPT_PINS`` records outside ``data/inkind``;
(d) a figure quoted in the prose no longer matches the artifact it
    derives from. Literals are matched at numeric-token boundaries
    (so ``41,036.34`` does not match ``141,036.34``), spelled-out
    counts at word boundaries (so ``seven`` does not match inside
    ``sevens``), and the three tenure amounts are matched as ordered
    triples in the sentences that state them, so a swap between
    tenures fails. The guard pins every registered figure inside the
    section that states it: a slice between two heading strings that
    must each occur exactly once in the paper, code and tables included.
    A raw slice must also begin with whitespace and, when an end heading
    bounds it, end with whitespace. The same numeral elsewhere in the
    paper cannot satisfy the pin, and a renamed, repeated, reordered or
    run-on heading fails every figure in that section instead of
    widening the search. Where the abstract and the discussion repeat a
    figure, each copy has its own pin. Most pins also hold the figure
    beside the words that say what it measures, so a swap between
    neighbors fails. The guard reads those phrases from
    whitespace-normalized text, so rewrapping a line cannot split them,
    and when a pin's figure occurs in its section but a phrase doesn't,
    the report names the phrase. Pins built with ``stated()`` match
    their figure in the section's source text as written, so a line
    break inside a multi-word figure fails. The guard reads
    each figure the abstract quotes from the front matter's
    ``abstract: |`` block alone, as Quarto and pandoc read it, in the
    sentence that states it. Every token in the abstract that holds a
    digit must be one of its tied figures, stated once and as a bare
    number, or a registered year or year range, so a drifted figure, a flipped
    sign, a range with a numeral at either end or an added number fails
    even beside a correct copy. The guard fails every abstract tie, and
    says why, when it cannot read the block. It cannot when the
    front matter steps outside the plain YAML the parser reads, sets the
    abstract other than in one top-level block, holds an HTML comment or
    code fence, holds a line that ends, past any trailing spaces or tabs,
    in a character Quarto trims, such as a no-break space, or holds a line
    that opens with ``---`` outside a block. Nor can it when the body holds
    a line that could set the abstract, a metadata block or a grid table,
    when a line ends in a carriage return without a line feed or holds a
    Unicode line separator, or when the abstract holds anything but plain
    prose. A project or directory metadata file that names the abstract or
    more metadata files, a paper that names more, or an include other than
    a generated table fails too;
(e) the README miscounts the in-kind receipts or omits a calculator
    commit that their provenance records;
(f) the paper cites a key that ``bibliography/references.bib`` lacks, or
    holds a draft's marker for something missing: ``[NEEDS ...]``,
    ``TODO``, ``PENDING`` or ``@@``.

Scope, stated honestly: the guard covers artifact hashes, generated
tables, and the figures registered below. Numbers quoted from
external publications (P60 reports, BLS pages, Census working papers)
are bound to their citations, not to artifacts, and are the citation
referee's job; dates and ordinals are not registered. A 2026-09-04
reproducibility audit demonstrated the earlier substring-only version
passing under several of these attacks.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
from rolling_inputs import (
    ROLLING_FILES, CALCULATOR_COMMIT, CONTENT_SHA256,
    load_rolling_forecast,
)
from verify_commitments import verify_commitments
from inkind_inputs import (
    COMPONENTS,
    INKIND_FILES,
    REPLICATION,
    UNCERTAINTY,
    check_cpi_vintage,
    check_receipt_pins,
    inkind_figures, MAIN_RUN, path_figures, replication_figures,
    load_inkind,
    published_standard_errors,
    uncertainty_figures,
)
from imputation_pins import check_imputation, rental_tests
from captions import check_captions
from replication_pins import article_claims, half_sample_pairs, path_claims
from paper_text import block_problem, block_scalar_span, block_words

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"
TABLES = REPO / "paper" / "tables"
FORECAST_RECORD = REPO / "docs" / "forecast-record.md"
QMD = (REPO / "paper" / "index.qmd").read_text()
# The paper as stored, line endings included: read_text() turns a lone
# carriage return into a line feed, and the abstract's parser fails closed on
# one, since Quarto and pandoc read it differently. Quarto and pandoc skip a
# byte-order mark, so the guard does too.
QMD_RAW = (REPO / "paper" / "index.qmd").read_bytes().decode("utf-8-sig")
# The files the paper includes, quotes removed, as Quarto reads the paths.
INCLUDES = [name.strip("\"'") for name in re.findall(r"\{\{<\s*include\s+(.*?)\s*>\}\}", QMD_RAW)]
# How the paper names a generated table it includes.
TABLE_INCLUDE = re.compile(r"tables/[A-Za-z0-9_-]+\.md").fullmatch

TENURES = ("owner_with_mortgage", "owner_without_mortgage", "renter")

EXPECTED_TABLES = {
    "correction.md",
    "package_errors.md",
    "replication.md",
    "backtest.md",
    "nowcast.md",
    "evaluation.md",
    "evaluation_main.md",
    "evaluation_levels.md",
    "evaluation_levels_main.md",
    "composite_validation.md",
    "current_release.md",
    "current_replication.md",
    "current_sensitivity.md",
    "current_projection.md",
    "rolling_projection.md",
    "rolling_validation.md",
    "inkind_growth.md",
    "inkind_amounts.md",
    "inkind_levels.md",
    "inkind_series.md",
    "inkind_accounting.md",
    "documented.md",
    "main_levels.md",
    "definitions_comparison.md",
    "alternatives.md",
    "gap_terms.md",
    "path.md",
    "standard_errors.md",
}
ARCHIVED_TABLES = {
    "correction.md",
    "package_errors.md",
    "evaluation.md",
    "evaluation_levels.md",
    "current_replication.md",
    "current_sensitivity.md",
    "inkind_growth.md",
    "inkind_amounts.md",
    "inkind_levels.md",
    "inkind_series.md",
}
# Tables of the forecasting experiments the paper no longer reports: the
# benchmark replication, the five-year backtest, the 2025 nowcast and its
# evaluation, the price comparator, the retrospective projections, the rolling
# forecast and the in-kind accounting of growth beyond CPI-U. The generators
# still write them and (a) byte-checks them like every expected table, but the
# paper may not include them.
FORECAST_TABLES = {
    "replication.md",
    "backtest.md",
    "nowcast.md",
    "evaluation_main.md",
    "evaluation_levels_main.md",
    "composite_validation.md",
    "current_projection.md",
    "rolling_projection.md",
    "rolling_validation.md",
    "inkind_accounting.md",
}
ARTICLE_TABLES = EXPECTED_TABLES - ARCHIVED_TABLES - FORECAST_TABLES
GENERATORS = (
    "build_tables.py",
    "evaluate_nowcast_2025.py",
    "build_current_tables.py",
    "build_inkind_tables.py",
    "build_replication_tables.py",
)

failures: list[str] = []
# Lines the guard prints under its failures to say what a check found.
failure_notes: list[str] = []


phrase_misses: list[str] = []


def check(label: str, ok: bool) -> None:
    if not ok:
        failures.append(label)


# The start of the failure the guard reports when it cannot read the
# abstract; the parser's reason follows it.
ABSTRACT_UNREAD = "paper's abstract cannot be read:"


def bounded(literal: str) -> str:
    """A literal that cannot match inside a longer token: numeric-token
    boundaries for figures, word boundaries for spelled-out counts. A literal
    that starts or ends with a letter also refuses a letter (in any script)
    or a hyphen (ASCII, U+2010 or U+2011) beside that edge, so "six states"
    fails on "twenty-six states" and "one of the" on "none of the", whether
    or not the literal holds a figure. A literal without a figure takes a
    word boundary only at an edge that is a word character, so one that
    starts or ends with a quote or bracket can still match."""
    pattern = re.escape(literal)
    if any(character.isdigit() for character in literal):
        left, right = r"(?<![\d.,])", r"(?![\d]|[.,]\d)"
    else:
        left = r"\b" if re.match(r"\w", literal[:1]) else ""
        right = r"\b" if re.match(r"\w", literal[-1:]) else ""
    if literal[:1].isalpha():
        left += r"(?<![^\W\d_])(?<![-‐‑])"
    if literal[-1:].isalpha():
        right = r"(?![^\W\d_])(?![-‐‑])" + right
    return left + pattern + right


def has_number(literal: str, *, text: str, min_count: int = 1) -> bool:
    """Literal present at numeric-token boundaries: no digit, comma-digit,
    or dot-digit continuation on either side. The caller names the text,
    so no tie can fall back to searching the whole paper."""
    return len(re.findall(bounded(literal), text)) >= min_count


def has_ordered(literals: list[str], window: int = 400, *, text: str) -> bool:
    """The literals appear in this order, each at a token boundary, within
    one window of text."""
    joiner = rf"[\s\S]{{0,{window}}}"
    return re.search(joiner.join(bounded(x) for x in literals), text) is not None


def normalized(text: str) -> str:
    """Each run of whitespace collapsed to one space, so a rewrapped line
    cannot split a multi-word phrase."""
    return " ".join(text.split())


def section_source(start: str, end: str | None = None, text: str = QMD) -> str:
    """The paper's text between two heading strings, as written.

    Each heading string must occur exactly once anywhere in ``text``, code
    spans, tables and fenced code included; the start must come before the
    end; and the slice must begin with whitespace and, when an end heading
    bounds it, end with whitespace, so a heading cannot run on into the
    text beside it. Otherwise the slice comes back empty and the guard
    records a failure that names the heading, once even when it bounds two
    slices, so every pin inside the slice fails rather than silently
    widening to the whole document. When ``text`` is empty, as after an
    enclosing slice fails, the failure says so and names the start heading
    rather than counting headings the paper may hold.

    No pinned figure begins or ends with whitespace, so a figure that
    matches inside the slice has the same neighbors in the whole paper,
    and a presence pin that passes on the slice passes on the whole
    paper."""
    problems = (
        [
            f"paper section heading not unique: {marker!r} occurs {text.count(marker)} times"
            for marker in (start, end)
            if marker is not None and text.count(marker) != 1
        ]
        if text
        else [f"no text to slice for paper section {start!r}"]
    )
    if not problems:
        first = text.index(start) + len(start)
        last = len(text) if end is None else text.index(end)
        if last <= first:
            problems.append(
                f"nothing follows paper section heading {start!r}"
                if end is None
                else f"paper sections out of order: {start!r} before {end!r}"
            )
        elif not text[first].isspace():
            problems.append(f"paper section heading runs into the text after it: {start!r}")
        elif end is not None and not text[last - 1].isspace():
            problems.append(f"paper section text runs into the heading after it: {end!r}")
    for problem in problems:
        if problem not in failures:
            failures.append(problem)
    return "" if problems else text[first:last]


def section(start: str, end: str | None = None, text: str = QMD) -> str:
    """Whitespace-normalized prose between two headings that must each occur
    exactly once. A pin evaluated inside this slice cannot be satisfied by
    the same numeral elsewhere in the paper, and rewrapped lines cannot
    split a multi-word literal. A missing, duplicated or reordered heading
    yields an empty slice, so every pin inside it fails rather than
    silently widening to the whole document. The boundary rules in
    section_source() also reject text adjoining either heading, empty
    input and a slice with nothing after the opening heading. Each
    failure is recorded and returns an empty string."""
    return normalized(section_source(start, end, text))


def stated(literal: str, source: str, *phrases: str) -> bool:
    """The literal appears in a section's source text, and each phrase in
    that text with its whitespace normalized.

    The literal matches the source as written, line breaks included, so the
    tie fails wherever a search of the whole paper for the literal would
    fail. Each phrase holds the figure beside the words that say what it
    measures, and rewrapping a line cannot split a phrase. When the literal
    occurs in the source and a phrase doesn't, the report lists the phrase
    after the failures."""
    if not has_number(literal, text=source):
        return False
    text = normalized(source)
    missing = [phrase for phrase in phrases if not has_number(phrase, text=text)]
    phrase_misses.extend(f"{literal!r} occurs in the section; {phrase!r} doesn't" for phrase in missing)
    return not missing


def pinned_links(path: str, text: str) -> bool:
    """A plain inline link to ``path`` at the pinned commit, and every URL
    in ``text`` that names this repository and ``path`` pointing at the
    pinned commit's blob, whether it carries a fragment, a query, a title,
    angle brackets or a reference definition, or sits on tree/, raw/ or
    raw.githubusercontent.com. The repository's name matches in any letter
    case."""
    refs = re.findall(
        rf"(?i:spm-threshold-paper)/([^\s()<>\[\]\"']*?)/?{re.escape(path)}(?![\w/-]|\.\w)", text
    )
    return f"]({SUPPORTING_URL_BASE}{path})" in text and set(refs) == {f"blob/{SUPPORTING_COMMIT}"}


def report_phrase_misses() -> None:
    """After the failures, list each phrase a pin missed in a section where
    the pin's figure occurs."""
    if phrase_misses:
        print("Phrases missing from sections that hold the pin's figure:")
        for miss in phrase_misses:
            print(f"    {miss}")


def front_matter_block(key: str, text: str = QMD_RAW) -> str:
    """Whitespace-normalized words of the front matter's one ``key: |``
    literal block, read as Quarto and pandoc read it. Pins that read it see
    no other metadata field, comment or body text. When the parser cannot
    read the block, the guard records why and the slice is empty, so every
    pin inside it fails instead of reading other text."""
    problem = block_problem(text, key)
    if problem is not None:
        failures.append(f"{ABSTRACT_UNREAD} {problem}")
        return ""
    return block_words(text, key)


def front_matter_source(key: str, text: str = QMD_RAW) -> str:
    """Raw text of the front matter's one ``key: |`` block, as the paper's
    bytes hold it, or an empty string when ``block_scalar_span`` finds no such
    block. The block starts at the start of a line and ends after a line
    feed, so a figure that matches inside it at numeric-token boundaries
    has the same neighbors in the paper."""
    span = block_scalar_span(text, key)
    return "" if span is None else text[span[0] : span[1]]


COUNT_WORDS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
    "twenty-one",
)


def count_word(value: int) -> str:
    """Small count as the paper spells it. A count outside that range yields
    a literal no prose can contain, so the pin fails instead of raising."""
    if 0 <= value < len(COUNT_WORDS):
        return COUNT_WORDS[value]
    return f"<unspelled count {value}>"


# (c) SHA256SUMS lists exactly the artifacts present, and every hash holds.
# This must happen before any artifact is parsed or generator is invoked.
listed: dict[str, str] = {}
for number, line in enumerate((DATA / "SHA256SUMS").read_text().splitlines(), 1):
    fields = line.split()
    if len(fields) != 2:
        failures.append(f"malformed checksum manifest line {number}")
        continue
    digest, name = fields
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or not re.fullmatch(
        r"data/[^/]+\.(?:json|xlsx)", name
    ):
        failures.append(f"invalid checksum manifest line {number}")
        continue
    if name in listed:
        failures.append(f"duplicate checksum manifest entry: {name}")
    listed[name] = digest
present_artifacts = {
    f"data/{p.name}" for p in DATA.iterdir() if p.suffix in (".json", ".xlsx")
}
check(
    f"SHA256SUMS coverage (unlisted {present_artifacts - set(listed)}, stale {set(listed) - present_artifacts})",
    set(listed) == present_artifacts and len(listed) > 0,
)
for name, digest in listed.items():
    path = REPO / name
    check(
        f"artifact hash mismatch: {name}",
        path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
    )

# Bundled BLS workbooks are the exact files BLS served on the stated dates.
BLS_WORKBOOK_SHA256 = "e7931a1f2540d52877d6fd14a8ed1e421e977a85c952ae1b6f690a04d904f2cb"
BLS_CURRENT_WORKBOOK_SHA256 = (
    "95f39fb5479ee5c196de627e06e10efd59af5148cf1c8466924e3fb2e5e2bd3b"
)
for fname, expected in (
    ("spm_threshold_200524_corrected.xlsx", BLS_WORKBOOK_SHA256),
    ("spm_thresholds_current_2026-09-04.xlsx", BLS_CURRENT_WORKBOOK_SHA256),
):
    check(
        f"bundled BLS workbook hash: {fname}",
        (DATA / fname).is_file()
        and hashlib.sha256((DATA / fname).read_bytes()).hexdigest() == expected,
    )

failures.extend(verify_commitments(REPO))

# The current experiment has a separate manifest, never the old timestamp.
CURRENT_RETROSPECTIVE_MANIFEST_SHA256 = (
    "9bbba66e0a96fbb8b0524fa57a8e532c6401323db782042fc794e339824822cb"
)
check(
    "retrospective checksum manifest history changed",
    hashlib.sha256((DATA / "current" / "SHA256SUMS").read_bytes()).hexdigest()
    == CURRENT_RETROSPECTIVE_MANIFEST_SHA256,
)
current_names = {"spm-release.json", "ce_replication_2019_2025.json", "provenance.json"}
current_listed = {}
for number, line in enumerate(
    (DATA / "current" / "SHA256SUMS").read_text().splitlines(), 1
):
    fields = line.split()
    if (
        len(fields) != 2
        or not re.fullmatch(r"[0-9a-f]{64}", fields[0])
        or fields[1] not in {f"data/current/{name}" for name in current_names}
    ):
        failures.append(f"invalid current checksum manifest line {number}")
        continue
    digest, name = fields
    if name in current_listed:
        failures.append(f"duplicate current checksum entry: {name}")
    current_listed[name] = digest
current_present = {str(p.relative_to(REPO)) for p in (DATA / "current").glob("*.json")}
rolling_paths = {f"data/current/{name}" for name in ROLLING_FILES}
check(
    "current checksum coverage",
    set(current_listed)
    == current_present - rolling_paths
    == {f"data/current/{name}" for name in current_names},
)
for name, digest in current_listed.items():
    path = REPO / name
    check(
        f"current artifact hash mismatch: {name}",
        path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
    )
try:
    rolling_forecast = load_rolling_forecast(DATA / "current")
except (OSError, KeyError, TypeError, ValueError) as error:
    failures.append(f"rolling input validation: {error}")
try:
    inkind_inputs = load_inkind(DATA / "inkind", DATA / "current")
    inkind = inkind_figures(inkind_inputs)
    inkind_se = uncertainty_figures(inkind_inputs, published_standard_errors(DATA))
    components = inkind_inputs["components"]
    figures = replication_figures(components)
    claims = article_claims(inkind_inputs, figures, inkind_se["runs"][MAIN_RUN], count_word)
    claims["path"].extend(path_claims(path_figures(components, figures["published"])))
    # Last, so a resealed edit that a consistency check catches fails with
    # that check's label; only edits that pass every one reach the pins.
    check_receipt_pins(DATA / "inkind")
except (OSError, KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as error:
    failures.append(f"in-kind input validation: {error!r}")
if failures:
    print("PAPER INPUT CHECK FAILED (generators were not run):")
    for failure in failures:
        print(f"  - {failure}")
    sys.exit(1)

# All input byte checks have passed; it is now safe to parse current inputs.
release = json.loads((DATA / "current" / "spm-release.json").read_text())
content = {key: value for key, value in release.items() if key != "content_sha256"}
content_digest = hashlib.sha256(
    json.dumps(
        content,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
).hexdigest()
current_ce = json.loads(
    (DATA / "current" / "ce_replication_2019_2025.json").read_text()
)
current_provenance = json.loads((DATA / "current" / "provenance.json").read_text())
check(
    "release canonical content hash",
    release["content_sha256"]
    == content_digest
    == current_provenance["release_content_sha256"],
)
check(
    "current CE provenance hash",
    current_provenance["ce_artifact_sha256"]
    == current_listed["data/current/ce_replication_2019_2025.json"],
)
check(
    "current CE executed source fingerprints",
    current_provenance["ce_code_sha256"] == current_ce["code_sha256"],
)
check(
    "current inputs are outside frozen commitment",
    current_provenance["covered_by_original_timestamp"] is False
    and current_provenance["frozen_commitments_modified"] is False
    and current_ce["frozen_commitments_modified"] is False,
)
if failures:
    print("PAPER INPUT CHECK FAILED (generators were not run):")
    for failure in failures:
        print(f"  - {failure}")
    sys.exit(1)

# (a) Generate only in scratch; never repair or restore source files.
present_before = {p.name for p in TABLES.glob("*.md")}
check(
    f"generated tables present == expected (missing {EXPECTED_TABLES - present_before}, extra {present_before - EXPECTED_TABLES})",
    present_before == EXPECTED_TABLES,
)
expected_outputs = {f"paper/tables/{name}" for name in EXPECTED_TABLES} | {
    "data/evaluation_2025.json"
}
with tempfile.TemporaryDirectory(prefix="spm-paper-check-") as tmp:
    scratch = Path(tmp)
    for script in GENERATORS:
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts" / script),
                "--output-root",
                str(scratch),
            ],
            capture_output=True,
            check=False,
            text=True,
            cwd=REPO,
        )
        if proc.returncode != 0:
            failures.append(f"{script} failed:\n{proc.stderr[-2000:]}")
    generated = {str(p.relative_to(scratch)) for p in scratch.rglob("*") if p.is_file()}
    check(
        f"generator output coverage: missing {expected_outputs - generated}, extra {generated - expected_outputs}",
        generated == expected_outputs,
    )
    for name in sorted(expected_outputs):
        original, regenerated = REPO / name, scratch / name
        check(
            f"generated output drifted: {name}",
            original.is_file()
            and regenerated.is_file()
            and original.read_bytes() == regenerated.read_bytes(),
        )

# (b) Every QMD include names an article table, and the paper includes each one.
check(
    "forecasting tables are expected tables, apart from the archived ones",
    FORECAST_TABLES <= EXPECTED_TABLES and not FORECAST_TABLES & ARCHIVED_TABLES,
)
includes = {name.removeprefix("tables/") for name in INCLUDES if TABLE_INCLUDE(name)}
check(
    f"qmd includes outside allowlist: {includes - ARTICLE_TABLES}",
    includes <= ARTICLE_TABLES,
)
check(
    f"article tables never included: {ARTICLE_TABLES - includes}",
    ARTICLE_TABLES <= includes,
)

# (d) Load-bearing prose figures re-derive from the artifacts. The guard reads
# each figure from the section that states it, between two headings that must
# each occur exactly once, so a copy elsewhere in the paper cannot satisfy it
# and a renamed or repeated heading fails every figure in that section. The
# *_SOURCE slices keep line breaks for stated(); slices built with section()
# normalize whitespace.
RELEASE_SOURCE = section_source(
    "::: {#tbl-current-release}",
    "# Building the thresholds from public files {#sec-method}",
)
anchor_year = rolling_forecast["national_anchor_year"]
check(
    "published reference thresholds",
    stated(
        f"published {anchor_year}",
        RELEASE_SOURCE,
        f"published {anchor_year} reference-family thresholds",
    ),
)

nowcast = json.loads((DATA / "nowcast_2025.json").read_text())
AMENDED = {t: f"{nowcast['values'][t]:,.2f}" for t in TENURES}
check("forecast registration record exists", FORECAST_RECORD.is_file())
record_text = FORECAST_RECORD.read_text() if FORECAST_RECORD.is_file() else ""
SUPPORTING_COMMIT = "20bfbe1abcb83b4f9f60fbe54789144321ff62b0"
SUPPORTING_URL_BASE = (
    f"https://github.com/PolicyEngine/spm-threshold-paper/blob/{SUPPORTING_COMMIT}/"
)
LINKED_SUPPORTING_PATHS = ("data/PROVENANCE.md", "docs/reproducing-experiments.md")
for supporting_path in ("docs/forecast-record.md", *LINKED_SUPPORTING_PATHS):
    pinned = subprocess.run(
        ["git", "show", f"{SUPPORTING_COMMIT}:{supporting_path}"],
        cwd=REPO,
        capture_output=True,
    )
    local_path = REPO / supporting_path
    check(
        f"pinned supporting document matches: {supporting_path}",
        pinned.returncode == 0
        and local_path.is_file()
        and pinned.stdout == local_path.read_bytes(),
    )
ORIGINAL = {
    "owner_with_mortgage": 41099.57,
    "owner_without_mortgage": 34250.70,
    "renter": 40791.72,
}
ORIG_LIT = {t: f"{v:,.2f}" for t, v in ORIGINAL.items()}
for t in TENURES:
    check(
        f"forecast record original literal {ORIG_LIT[t]}",
        has_number(ORIG_LIT[t], text=record_text),
    )
check(
    "forecast record pairs original -> amended per tenure, in order",
    has_ordered(
        [
            ORIG_LIT["owner_with_mortgage"],
            AMENDED["owner_with_mortgage"],
            ORIG_LIT["owner_without_mortgage"],
            AMENDED["owner_without_mortgage"],
            ORIG_LIT["renter"],
            AMENDED["renter"],
        ],
        window=60,
        text=record_text,
    ),
)
shifts = [abs(nowcast["values"][t] / ORIGINAL[t] - 1) for t in TENURES]
check(
    "forecast record size 0.1 to 0.3 percent",
    has_number("0.1 to 0.3", text=record_text)
    and 0.0005 <= min(shifts)
    and max(shifts) < 0.0035,
)
check(
    "forecast record preserves correction rationale and chronology",
    "different index bases" in record_text
    and "corrected the calculation before BLS" in record_text
    and "equal blend remained the primary forecast" in record_text,
)
check(
    "forecast record preserves timestamp qualification",
    "August 7, 2026 archived page" in record_text
    and "precede the August 24 publication" in record_text
    and "original timestamp does not cover that amendment" in record_text,
)

_prov = nowcast["method"] + " ".join(nowcast["caveats"])
check(
    "nowcast provenance strings repaired",
    "0.76" in nowcast["method"]
    and "0.41" in nowcast["method"]
    and "1.35" not in _prov
    and "biased low in 2022" not in _prov,
)

rate = json.loads((DATA / "nowcast_rate_impact.json").read_text())
delta_2025 = rate["2025"]["all"]["delta_pp"]
check(
    "archived poverty sensitivity rounds to 0.4pp",
    abs(delta_2025 - 0.4) < 0.05,
)

backtest = (TABLES / "backtest.md").read_text()
for literal in ("2.23%", "1.57%", "0.41%", "**0.76%**"):
    check(f"backtest table literal {literal}", literal in backtest)

# The forecasting experiments' results, re-derived from their artifacts. The
# paper no longer reports the five-year benchmark, the benchmark replication,
# the 2025 nowcast and its evaluation, the price comparator or the rolling
# forecast, but their artifacts and tables stay in the repository and the
# forecast record cites them, so the guard still checks the results the paper
# once stated against the data.
# Recompute all four backtest rules (mirrors build_tables.py).
cpi = json.loads((DATA / "bls_cpi_series.json").read_text())
replication = json.loads((DATA / "replication_results.json").read_text())
series_doc = json.loads((DATA / "threshold_series.json").read_text())


def flat(series_name: str) -> dict[int, dict[str, float]]:
    entry = series_doc["series"][series_name]
    out: dict[int, dict[str, float]] = {}
    segments = (
        entry["segments"].values()
        if "segments" in entry
        else [{"years": entry["years"]}]
    )
    for seg in segments:
        for y, tenures in seg["years"].items():
            out[int(y)] = {t: m["threshold"] for t, m in tenures.items()}
    return out


def flat_measure(series_name: str, measure: str) -> dict[int, dict[str, float]]:
    entry = series_doc["series"][series_name]
    out: dict[int, dict[str, float]] = {}
    for seg in entry["segments"].values():
        for y, tenures in seg["years"].items():
            out[int(y)] = {t: m.get(measure) for t, m in tenures.items()}
    return out


corrected = flat("bls-corrected-2026-07-17")
published = flat("census-published-pre-correction")
legacy = flat("package-legacy-0.3")

CPI_IDS = {
    "food": "CUUR0000SAF",
    "apparel": "CUUR0000SAA",
    "shelter": "CUUR0000SAH1",
    "utilities": "CUUR0000SAH2",
    "telephone": "CUUR0000SEED",
}
WEIGHTS = {
    "food": 0.30,
    "apparel": 0.05,
    "shelter": 0.45,
    "utilities": 0.12,
    "telephone": 0.04,
}
REBASE_YEAR = 2019


def composite(year: int) -> float:
    avail = {
        c: w
        for c, w in WEIGHTS.items()
        if str(year) in cpi.get(CPI_IDS[c], {})
        and str(REBASE_YEAR) in cpi.get(CPI_IDS[c], {})
    }
    return sum(
        w * cpi[CPI_IDS[c]][str(year)] / cpi[CPI_IDS[c]][str(REBASE_YEAR)]
        for c, w in avail.items()
    ) / sum(avail.values())


replicated_82 = {
    r["target_year"]: r["calculated"]
    for r in replication
    if r["principal"] == "include"
    and r["annualization"] == "quarter4"
    and r["anchor"] == "82"
}
signed_by_rule: dict[str, list[float]] = {}
annual_signed: dict[str, list[float]] = {}
abs_by_rule: dict[str, list[float]] = {}
for year in range(2020, 2025):
    f_cpi = cpi["CUUR0000SA0"][str(year)] / cpi["CUUR0000SA0"][str(year - 1)]
    f_fcs = composite(year) / composite(year - 1)
    for rule in ("cpi_u", "fcsuti_cpi", "replication_ratio", "blend"):
        errs = []
        for t in TENURES:
            r_rep = replicated_82[year][t] / replicated_82[year - 1][t]
            factor = {
                "cpi_u": f_cpi,
                "fcsuti_cpi": f_fcs,
                "replication_ratio": r_rep,
                "blend": (f_fcs + r_rep) / 2,
            }[rule]
            errs.append(corrected[year - 1][t] * factor / corrected[year][t] - 1)
        signed_by_rule.setdefault(rule, []).extend(errs)
        annual_signed.setdefault(rule, []).append(sum(errs) / 3)
        abs_by_rule.setdefault(rule, []).append(sum(abs(e) for e in errs) / 3)


def mae(rule: str) -> float:
    return sum(abs_by_rule[rule]) / len(abs_by_rule[rule])


signed_mean = sum(signed_by_rule["cpi_u"]) / len(signed_by_rule["cpi_u"])
check("signed CPI-U bias -1.9", abs(signed_mean - (-0.019)) < 0.002)
cpiu_low_years = sum(1 for m in annual_signed["cpi_u"] if m < 0)
check("CPI-U understated four of five years", cpiu_low_years == 4)
check(
    "composite removes ~thirty percent of CPI-U error",
    abs((1 - mae("fcsuti_cpi") / mae("cpi_u")) - 0.30) < 0.02,
)
rep_signed = sum(signed_by_rule["replication_ratio"]) / len(
    signed_by_rule["replication_ratio"]
)
check("replication signed mean +0.1", abs(rep_signed - 0.001) < 0.001)
check(
    "replication annual signed range +0.5 to −0.3",
    abs(max(annual_signed["replication_ratio"]) - 0.005) < 0.001
    and abs(min(annual_signed["replication_ratio"]) - (-0.003)) < 0.001,
)
check(
    "blend annual signed range −0.1 to −1.4",
    abs(max(annual_signed["blend"]) - (-0.001)) < 0.001
    and abs(min(annual_signed["blend"]) - (-0.014)) < 0.001,
)

# Archived correction and package tables remain byte-checked above.
# Their former audit claims are intentionally absent from this methods paper.
se = flat_measure("bls-corrected-2026-07-17", "standard_error")
se_ratio = [
    se[y][t] / corrected[y][t] for y in range(2019, 2025) for t in TENURES if se[y][t]
]
check(
    "SE range 0.7 to 2.1 percent",
    abs(min(se_ratio) - 0.007) < 0.001 and abs(max(se_ratio) - 0.021) < 0.001,
)

# The benchmark replication's level fidelity ranges.
mad_corrected, mad_published = [], []
for year in range(2019, 2025):
    for anchor, key, out in (
        ("82", "dev_vs_corrected", mad_corrected),
        ("83", "dev_vs_published", mad_published),
    ):
        row = next(
            r
            for r in replication
            if r["target_year"] == year
            and r["anchor"] == anchor
            and r["principal"] == "include"
            and r["annualization"] == "quarter4"
        )
        out.append(sum(abs(v) for v in row[key].values()) / 3)
check(
    "replication fidelity 1.5 to 2.1 vs corrected",
    abs(min(mad_corrected) - 0.015) < 0.001 and abs(max(mad_corrected) - 0.021) < 0.001,
)
check(
    "replication fidelity 1.0 to 1.6 vs published",
    abs(min(mad_published) - 0.010) < 0.001 and abs(max(mad_published) - 0.016) < 0.001,
)

# Nowcast growth ranges.
rep_growth = [nowcast["components"][t]["replication_ratio"] - 1 for t in TENURES]
blend_growth = [nowcast["components"][t]["blend_ratio"] - 1 for t in TENURES]
price_growth = nowcast["components"]["renter"]["price_ratio"] - 1
check(
    "replication growth 4.4 to 6.0",
    abs(min(rep_growth) - 0.044) < 0.001 and abs(max(rep_growth) - 0.060) < 0.001,
)
check("price growth 3.2", abs(price_growth - 0.032) < 0.001)
check(
    "blend growth 3.8 to 4.6",
    abs(min(blend_growth) - 0.038) < 0.001 and abs(max(blend_growth) - 0.046) < 0.001,
)
realized_2025 = cpi["CUUR0000SA0"]["2025"] / cpi["CUUR0000SA0"]["2024"] - 1
check("realized CPI-U 2025 growth 2.6", abs(realized_2025 - 0.026) < 0.002)
check("eleven-month CPI-U growth 2.63", abs(realized_2025 - 0.0263) < 0.0005)

# Figures in the abstract also appear in the body or its tables, so their
# abstract ties read only the front matter's `abstract: |` block, as Quarto
# and pandoc read it. Other metadata fields, comments and body text fall
# outside it, so a copy there cannot rescue a drifted figure. When the
# parser cannot read the block (paper_text.block_scalar_span lists when),
# every tie fails and the guard says why.
ABSTRACT = front_matter_block("abstract")
# Include years and year ranges. Spelled-out counts have their own phrase
# ties but do not contribute a digit-bearing token to the inventory.
ABSTRACT_NUMBERS = Counter(literal for literal, _ in claims["abstract"] if re.search(r"\d", literal))

# Quarto merges the project's _quarto file, with its profile and .local
# variants, paper/_metadata, and any metadata-files they or the paper name
# into the paper's metadata, so an abstract set there could replace the block
# the ties read. None of them, nor a _metadata file at the root, may name the
# abstract or more metadata files.
# Names match in any case, since macOS finds `_Metadata.yml` as Quarto looks
# for `_metadata.yml`. The check reads the files' text, not their keys, so it
# also fails on a comment or a key such as `abstract-title` that mentions the
# abstract; set those in the paper's own front matter instead.
METADATA_SOURCES = sorted(
    path
    for folder in (REPO, REPO / "paper")
    for path in folder.iterdir()
    if path.is_file() and re.fullmatch(r"_quarto.*\.ya?ml(?:\.local)?|_metadata\.ya?ml", path.name, re.I)
)
# Quarto also renders an included file's own front matter and metadata
# blocks into the paper's metadata, so the paper may include only the
# generated tables that (a) and (b) check, each named as `tables/<name>.md`.
check(
    "paper/index.qmd may include only the generated tables, as tables/<name>.md",
    all(TABLE_INCLUDE(name) for name in INCLUDES),
)
check(
    "only paper/index.qmd may set the abstract or name metadata files",
    not re.search(r"metadata-files?", QMD_RAW)
    and not any(re.search(r"abstract|metadata-files?", path.read_text()) for path in METADATA_SOURCES),
)

# Pandoc warns about a citation key the bibliography lacks and renders on, so
# the guard fails on one. It reads a key as pandoc does, after an @ that no
# letter, digit or backslash precedes, so an email address names none. Quarto
# reads the four prefixes below as cross-references.
BIB_TEXT = (REPO / "bibliography" / "references.bib").read_text()
BIB_KEYS = set(re.findall(r"^@(?!(?i:comment|preamble|string)\b)\w+\{([^\s,{}]+),", BIB_TEXT, re.MULTILINE))
BANNED_PHRASES = (
    "as BLS does", "closest", "as close as possible", "best replication", "validates",
    "within sampling error",
    "summary-level run", "the fit supports", "reproduces BLS's method",
    "Garner–Munoz restrictions", "forthcoming",
    "nowcast", "forecast", "projection", "all items CPI-U", "all-items CPI-U",
)


def check_article_text(source, text):
    cited = {
        key
        for key in re.findall(r"(?<![^\W_])(?<!\\)@\{?(\w+(?:[:.#$%&+?<>~/-]\w+)*)", text)
        if not key.startswith(("sec-", "tbl-", "fig-", "eq-"))
    }
    check(f"{source} cites keys the bibliography lacks: {sorted(cited - BIB_KEYS)}", cited <= BIB_KEYS)
    markers = re.findall(r"\[NEEDS\b[^]\n]*|(?<![A-Za-z])(?:TODO|PENDING)|@@", text)
    check(f"{source} holds unresolved markers: {sorted(set(markers))}", not markers)
    words = " ".join(text.split()).casefold().replace("’", "'")
    for phrase in BANNED_PHRASES:
        check(f"{source} contains banned phrase {phrase!r}", phrase.casefold() not in words)
    check(f"{source} uses a receipt tag", not re.search(r"inkind-receipts-|paper-inkind-(?:components|se)-", words))


check_article_text("paper", QMD_RAW)
for name in sorted(includes):
    if (TABLES / name).is_file():
        check_article_text(name, (TABLES / name).read_text())
# Include even strings that a change to the generator might omit. Parse the
# Python literals so quotes, escapes and implicit concatenation match Python.
table_text = ast.parse((REPO / "scripts/replication_text.py").read_text())
for node in ast.walk(table_text):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        check_article_text(f"replication_text.py line {node.lineno}", node.value)

# The 2020–2025 retrospective comparison scores the four projection rules.
retrospective = current_ce["projection_evaluation"]["summary_2020_2025"]
check(
    "retrospective comparison scores the four projection rules",
    set(retrospective) == {"cpi_u", "fcsuti_cpi", "replication_ratio", "blend"},
)

# (e) The September evaluation, re-derived from data/evaluation_2025.json.
ev = json.loads((DATA / "evaluation_2025.json").read_text())
R = ev["rules"]
amended = R["Amended nowcast (50/50 blend, committed)"]
original = R["Original nowcast (pre-repair blend)"]
repl = R["CE replication growth ratio alone"]
comp = R["FCSUti-composite CPI aging alone"]
cpiu = R["All-Items CPI-U aging (status quo)"]
for label, value, literal in (
    ("evaluation amended MAE 1.17", amended["mae"], "1.17"),
    ("evaluation replication MAE 0.75", repl["mae"], "0.75"),
    ("evaluation composite MAE 2.02", comp["mae"], "2.02"),
    ("evaluation CPI-U MAE 2.58", cpiu["mae"], "2.58"),
):
    check(label, f"{value:.2%}".rstrip("%") == literal)
# The forecast record compares the superseded blend's error with the
# committed blend's.
check(
    "forecast record evaluation original MAE 0.98",
    has_number("0.98", text=record_text) and f"{original['mae']:.2%}".rstrip("%") == "0.98",
)
check(
    "evaluation per-tenure misses 0.69, 0.55, 2.27 in order",
    abs(amended["errors"]["owner_with_mortgage"] - (-0.0069)) < 0.0001
    and abs(amended["errors"]["owner_without_mortgage"] - (-0.0055)) < 0.0001
    and abs(amended["errors"]["renter"] - (-0.0227)) < 0.0001,
)
ev_signed = sum(amended["errors"].values()) / 3
check("evaluation signed mean −1.17", abs(ev_signed - (-0.0117)) < 0.00005)
cpiu_errs = [abs(v) for v in cpiu["errors"].values()]
cpiu_error_range = f"{min(cpiu_errs):.2%} to {max(cpiu_errs):.2%}".replace("%", "")
check(
    f"CPI-U 2025 understated every tenure by {cpiu_error_range} percent",
    all(v < 0 for v in cpiu["errors"].values()),
)
check(
    "replication only rule with errors both sides of zero",
    max(repl["errors"].values()) > 0 > min(repl["errors"].values())
    and all(
        max(R[k]["errors"].values()) < 0
        for k in R
        if not k.startswith("CE replication")
    ),
)
actual = json.loads((DATA / "bls_2025_thresholds.json").read_text())
for literal, value in [
    ("41,323", actual["values"]["owner_with_mortgage"]),
    ("34,326", actual["values"]["owner_without_mortgage"]),
    ("41,701", actual["values"]["renter"]),
]:
    check(f"BLS 2025 literal {literal}", f"{round(value):,}" == literal)
g = actual["bls_stated_growth_pct_2025_over_2024"]
check(
    "BLS-stated 2025 growth 4.40-6.33 and per-tenure 5.33/4.40/6.33",
    abs(min(g.values()) - 4.402) < 0.001
    and abs(max(g.values()) - 6.325) < 0.001
    and abs(g["owner_with_mortgage"] - 5.332) < 0.001,
)
now_growth_renter = (
    nowcast["values"]["renter"] / ev["corrected_2024_base"]["renter"] - 1
) * 100
check("nowcast renter growth 3.92", abs(now_growth_renter - 3.92) < 0.005)
check(
    "replication renter growth 4.62",
    abs((nowcast["components"]["renter"]["replication_ratio"] - 1) * 100 - 4.62) < 0.005,
)
se25 = actual["standard_errors"]
miss_se = {t: (amended["values"][t] - actual["values"][t]) / se25[t] for t in TENURES}
check(
    "owner misses within one SE; renter about 2.4 SE",
    abs(miss_se["owner_with_mortgage"]) < 1
    and abs(miss_se["owner_without_mortgage"]) < 1
    and abs(abs(miss_se["renter"]) - 2.4) < 0.05,
)
for literal, key in (
    ("327", "owner_with_mortgage"),
    ("560", "owner_without_mortgage"),
    ("393", "renter"),
):
    check(f"2025 SE literal {literal}", f"{round(se25[key])}" == literal)
gaps = ev["composite_vs_bls_fcsuti_gap_pp"]
check(
    "composite within 0.7pp of BLS FCSUti, mean gap 0.4",
    max(abs(v) for v in gaps.values()) < 0.7
    and abs(sum(abs(v) for v in gaps.values()) / len(gaps) - 0.4) < 0.05,
)
bls_cpiu_2025 = actual["bls_chart4_annual_average_inflation_pct"]["2025"]["cpi_u"]
check("BLS page 2025 CPI-U growth 2.70", abs(bls_cpiu_2025 - 2.70) < 0.005)

# (f) The rolling artifact still supplies the current release table.
fit = rolling_forecast["assumptions"]["real_growth_fit"]
SENSITIVITIES = fit["sensitivities"]
TEN_BLOCK = SENSITIVITIES["latest_ten_blocks"]
PANDEMIC_EXCLUDED = SENSITIVITIES["pandemic_excluded"]


def block_end_years(entry: dict) -> list[int]:
    return [block["end_year"] for block in entry["annual_blocks"]]


# The recorded rates are compounded equivalents exp(r) - 1 of the applied
# log rate r, which is itself the declared half-shrinkage of the OLS slope.
check(
    "recorded real-growth rates are exp(r) - 1 of the half-shrunk log slope",
    fit["shrinkage"] == 0.5
    and math.isclose(
        fit["applied_log_rate"], fit["log_slope"] * fit["shrinkage"], rel_tol=1e-12
    )
    and all(
        math.isclose(
            math.exp(entry["applied_log_rate"]) - 1,
            entry["shrunk_annual_rate"],
            rel_tol=1e-12,
        )
        for entry in (fit, TEN_BLOCK, PANDEMIC_EXCLUDED)
    ),
)
check(
    "CE-trend scenario applies the fitted rate and zero-real applies none",
    rolling_forecast["default_scenario"] == "ce_trend"
    and math.isclose(
        rolling_forecast["scenarios"]["ce_trend"]["real_growth_rate"],
        fit["shrunk_annual_rate"],
        rel_tol=1e-12,
    )
    and rolling_forecast["scenarios"]["zero_real"]["real_growth_rate"] == 0,
)
fit_years = block_end_years(fit)
fit_window = f"{fit_years[0]}–{fit_years[-1]}" if len(fit_years) > 1 else "(no blocks)"
check(
    f"rolling fit uses {len(fit_years)} blocks ending {fit_window}",
    len(fit_years) > 1 and fit_years == sorted(fit_years),
)
excluded_years = sorted(set(fit_years) - set(block_end_years(PANDEMIC_EXCLUDED)))
check("rolling pandemic-excluded sensitivity drops two fitted blocks", len(excluded_years) == 2)

# Geography: the published/modeled area menu, the retrospective validation
# area count, the stabilization year and the thin-donor support count.
menu_counts: dict[int, set[tuple[int, int]]] = {}
for scenario in rolling_forecast["scenarios"].values():
    for year, record in scenario["years"].items():
        statuses = Counter(
            area.get("anchor_status") for area in record["geography_by_area"].values()
        )
        menu_counts.setdefault(int(year), set()).add(
            (statuses["published_anchor"], statuses["modeled_unanchored"])
        )
menu_years = sorted(menu_counts)
opening_year = menu_years[0]
settled_year = menu_years[1] if len(menu_years) > 1 else opening_year
menu = {year: min(pairs) for year, pairs in menu_counts.items()}
check(
    f"area menus agree across scenarios and settle after {opening_year}",
    len(menu_years) > 1
    and all(len(pairs) == 1 for pairs in menu_counts.values())
    and sum(menu[opening_year]) == sum(menu[settled_year])
    and menu[opening_year] != menu[settled_year]
    and all(menu[year] == menu[settled_year] for year in menu_years[1:]),
)

acs_validation = rolling_forecast["validation"]["acs"]
check(
    f"rolling geographic validation covers {acs_validation['area_count']} anchored areas",
    acs_validation["status"] == "complete"
    and acs_validation["unvalidated"] is False
    and acs_validation["area_count"] == menu[settled_year][0],
)

projected_years = rolling_forecast["scenarios"][rolling_forecast["default_scenario"]][
    "years"
]
horizon = sorted(map(int, projected_years))
first_constant_index_year = next(
    (
        year
        for year in horizon[:-1]
        if all(
            projected_years[str(after)]["rent_indices"]
            == projected_years[str(year)]["rent_indices"]
            for after in horizon
            if after > year
        )
    ),
    None,
)
stabilization = rolling_forecast["assumptions"]["acs"]["relative_index_stabilization"]
check(
    f"relative rent indices first constant in {first_constant_index_year}",
    first_constant_index_year is not None
    and first_constant_index_year > horizon[0]
    and first_constant_index_year == stabilization["first_constant_index_year"]
    and projected_years[str(first_constant_index_year - 1)]["rent_indices"]
    != projected_years[str(first_constant_index_year)]["rent_indices"],
)

thin_counts = {
    sum(
        bool(area.get("thin_support")) for area in record["median_diagnostics"].values()
    )
    for scenario in rolling_forecast["scenarios"].values()
    for record in scenario["years"].values()
    if record["acs_window"]["projected_years"] > 0
}
check(
    f"thin-donor support is one constant count across projected windows: {sorted(thin_counts)}",
    len(thin_counts) == 1,
)

README_TEXT = " ".join((REPO / "README.md").read_text().split())
inkind_provenance = json.loads((DATA / "inkind" / "provenance.json").read_text())
receipt_commits = {
    Path(path).name: record["calculator_commit"] for path, record in inkind_provenance["artifacts"].items()
}


# The page the bibliography links for each calculator commit.
CALCULATOR_DOC = "https://github.com/PolicyEngine/spm-calculator/blob/{}/docs/ce-inkind-imputation.md"
# The Census SPM team's state WIC table, as the imputation receipt's commit holds it.
CALCULATOR_WIC_TABLE = (
    "https://github.com/PolicyEngine/spm-calculator/blob/{}/spm_calculator/data/inkind/census_wic_state_monthly_cost.csv"
)


def receipt_links(text: str) -> bool:
    return (
        "](https://github.com/PolicyEngine/spm-threshold-paper/tree/master/data/inkind)" in text
        and all(
            f"](https://github.com/PolicyEngine/spm-calculator/blob/{commit}/spm_calculator/data/current/{name})" in text
            for name, commit in receipt_commits.items()
        )
        and not re.search(r"inkind-receipts-|paper-inkind-(?:components|se)-", text, re.I)
    )


def inkind_bib_note(commits):
    """The in-kind entry's note: one commit when the imputation and the
    comparison with BLS's components share it, else each."""
    if commits[REPLICATION] == commits[COMPONENTS]:
        return f"Imputation and comparison with BLS components at commit {commits[COMPONENTS]}"
    return (
        f"Imputation at commit {commits[REPLICATION]}; comparison with BLS components at commit "
        f"{commits[COMPONENTS]}"
    )


def bib_field(key: str, field: str) -> str | None:
    """One field of one bibliography entry, or None when the entry or the
    field is missing, so its pin fails."""
    entry = re.search(r"@\w+\{" + re.escape(key) + r",(.*?)\n\}", BIB_TEXT, re.S)
    value = entry and re.search(r"^\s*" + field + r"\s*=\s*\{(.*)\},?\s*$", entry.group(1), re.M)
    return value.group(1) if value else None


replication_receipt = inkind_inputs["replication"]
# The rental-assistance sensitivities: scripts/rent_sensitivity.py writes this
# receipt, so replacing it takes an edit here.
RENT_SENSITIVITY = DATA / "rent_sensitivity" / "rent_model_sensitivity_2022.json"
RENT_SENSITIVITY_SHA256 = "f36ab621dc597643084cab0957b8791f69744358b31a2ebe8566b25c7b9e609a"
rent_sensitivity = json.loads(RENT_SENSITIVITY.read_text())
rent_base = rent_sensitivity["variants"]["base"]["dollars_per_assisted_renter"]
rent_recorded = replication_receipt["imputation_diagnostics"]["rental_assistance"][
    str(rent_sensitivity["reference_year"])
]


inkind_pins = (
    (
        "bibliography cites the recorded calculator commits",
        bib_field("spmcalculator2026code", "note") == f"Commit {receipt_commits[COMPONENTS]}"
        and bib_field("spmcalculator2026code", "url")
        == f"https://github.com/PolicyEngine/spm-calculator/tree/{receipt_commits[COMPONENTS]}"
        and bib_field("spmcalculator2026inkind", "note") == inkind_bib_note(receipt_commits)
        and bib_field("spmcalculator2026inkind", "url") == CALCULATOR_DOC.format(receipt_commits[COMPONENTS])
        and bib_field("spmcalculator2026se", "note") == f"Commit {receipt_commits[UNCERTAINTY]}"
        and bib_field("spmcalculator2026se", "url") == CALCULATOR_DOC.format(receipt_commits[UNCERTAINTY])
        and bib_field("spmcalculator2026wictable", "note") == f"Data file at commit {receipt_commits[REPLICATION]}, as received"
        and bib_field("spmcalculator2026wictable", "url") == CALCULATOR_WIC_TABLE.format(receipt_commits[REPLICATION]),
    ),
    (
        "rent sensitivity receipt matches its pin, its script and the imputation receipt",
        hashlib.sha256(RENT_SENSITIVITY.read_bytes()).hexdigest() == RENT_SENSITIVITY_SHA256
        and rent_sensitivity["calculator_commit"] == receipt_commits[REPLICATION]
        and rent_sensitivity["generated_by"] == "scripts/rent_sensitivity.py"
        and rent_sensitivity["script_sha256"]
        == hashlib.sha256((REPO / rent_sensitivity["generated_by"]).read_bytes()).hexdigest()
        and rent_sensitivity["replication_receipt"]["sha256"]
        == hashlib.sha256((DATA / "inkind" / REPLICATION).read_bytes()).hexdigest()
        and math.isclose(rent_base, rent_recorded["ce_mean_amount_per_participant"], rel_tol=1e-9)
        and all(
            math.isclose(
                row["percent_vs_base"], 100 * (row["dollars_per_assisted_renter"] / rent_base - 1), abs_tol=1e-9
            )
            for row in rent_sensitivity["variants"].values()
        ),
    ),
    (
        "README links the rent sensitivity script and receipt",
        "(scripts/rent_sensitivity.py)" in README_TEXT
        and "(data/rent_sensitivity/rent_model_sensitivity_2022.json)" in README_TEXT,
    ),
    (
        "README counts the receipts and links their commits",
        has_number(
            f"uses {count_word(len(inkind_provenance['artifacts']))} receipts from spm-calculator",
            text=README_TEXT,
        )
        and all(
            f"`{record['calculator_commit']}`" in README_TEXT
            for record in inkind_provenance["artifacts"].values()
        )
        and receipt_links(README_TEXT),
    ),
    (
        "README describes the pre-render checks",
        has_number(
            "Before each render, the guard checks the receipts' hashes, recomputes each threshold gap and "
            "standard error from the receipts' thresholds and replicate thresholds, rebuilds the home internet "
            "term from its band means and checks that the component terms sum to each gap",
            text=README_TEXT,
        ),
    ),
)
for label, ok in inkind_pins:
    check(f"in-kind prose: {label}", ok)

# One raw source per section. Each tie searches only its own section.
ABSTRACT_SOURCE = front_matter_source("abstract") if ABSTRACT else ""
INTRO_SOURCE = section_source(
    "# Introduction {#sec-intro}",
    "# How BLS builds the thresholds {#sec-production}",
)
NATIONAL_SOURCE = section_source(
    "## National reference thresholds {#sec-national}",
    "## What BLS's definitions count {#sec-definitions}",
)
DEFINITIONS_SOURCE = section_source(
    "## What BLS's definitions count {#sec-definitions}",
    "## Applying a threshold to an SPM unit {#sec-unit}",
)
UNIT_SOURCE = section_source(
    "## Applying a threshold to an SPM unit {#sec-unit}",
    "# Building the thresholds from public files {#sec-method}",
)
ITEMS_SOURCE = section_source(
    "## Item-level records {#sec-items}",
    "## Estimation sample {#sec-sample}",
)
BENEFITS_SOURCE = section_source(
    "## Home internet and the five imputed benefits {#sec-benefits}",
    "## Prices, pooling and the percentile band {#sec-band}",
)
BAND_SOURCE = section_source(
    "## Prices, pooling and the percentile band {#sec-band}",
    "## What BLS documents and what we assume {#sec-documented}",
)
DOCUMENTED_SOURCE = section_source(
    "## What BLS documents and what we assume {#sec-documented}",
    "# Results {#sec-results}",
)
MAIN_SOURCE = section_source(
    "## The main run {#sec-main}",
    "## The published-definitions run {#sec-published-run}",
)
PUBLISHED_RUN_SOURCE = section_source(
    "## The published-definitions run {#sec-published-run}",
    "## What the alternatives change {#sec-alternatives}",
)
ALTERNATIVES_SOURCE = section_source(
    "## What the alternatives change {#sec-alternatives}",
    "## Where the remaining gap sits {#sec-terms}",
)
TERMS_SOURCE = section_source(
    "## Where the remaining gap sits {#sec-terms}",
    "# Discussion {#sec-discussion}",
)
DISCUSSION_SOURCE = section_source(
    "# Discussion {#sec-discussion}",
    "# Appendix A: from the CE's summaries to the main run {#sec-path .unnumbered}",
)
PATH_SOURCE = section_source(
    "# Appendix A: from the CE's summaries to the main run {#sec-path .unnumbered}",
    "# Appendix B: standard errors {#sec-standard-errors .unnumbered}",
)
STANDARD_ERRORS_SOURCE = section_source(
    "# Appendix B: standard errors {#sec-standard-errors .unnumbered}",
    "# Appendix C: imputation models {#sec-imputation .unnumbered}",
)
IMPUTATION_SOURCE = section_source(
    "# Appendix C: imputation models {#sec-imputation .unnumbered}",
    "# Data and code availability {#sec-availability .unnumbered}",
)
AVAILABILITY_SOURCE = section_source(
    "# Data and code availability {#sec-availability .unnumbered}",
    "# References {.unnumbered}",
)

for literal, phrase in claims["abstract"]:
    check(f"abstract figure {literal} in {phrase!r}", stated(literal, ABSTRACT_SOURCE, phrase))
for literal, phrase in claims["intro"]:
    check(f"intro figure {literal} in {phrase!r}", stated(literal, INTRO_SOURCE, phrase))
for literal, phrase in claims["national"]:
    check(f"national figure {literal} in {phrase!r}", stated(literal, NATIONAL_SOURCE, phrase))
for literal, phrase in claims["definitions"]:
    check(f"definitions figure {literal} in {phrase!r}", stated(literal, DEFINITIONS_SOURCE, phrase))
for literal, phrase in claims["unit"]:
    check(f"unit figure {literal} in {phrase!r}", stated(literal, UNIT_SOURCE, phrase))
for literal, phrase in claims["items"]:
    check(f"items figure {literal} in {phrase!r}", stated(literal, ITEMS_SOURCE, phrase))
for literal, phrase in claims["benefits"]:
    check(f"benefits figure {literal} in {phrase!r}", stated(literal, BENEFITS_SOURCE, phrase))
for literal, phrase in claims["band"]:
    check(f"band figure {literal} in {phrase!r}", stated(literal, BAND_SOURCE, phrase))
for literal, phrase in claims["main"]:
    check(f"main figure {literal} in {phrase!r}", stated(literal, MAIN_SOURCE, phrase))
for literal, phrase in claims["published-run"]:
    check(f"published-run figure {literal} in {phrase!r}", stated(literal, PUBLISHED_RUN_SOURCE, phrase))
for literal, phrase in claims["alternatives"]:
    check(f"alternatives figure {literal} in {phrase!r}", stated(literal, ALTERNATIVES_SOURCE, phrase))
for literal, phrase in claims["terms"]:
    check(f"terms figure {literal} in {phrase!r}", stated(literal, TERMS_SOURCE, phrase))
for literal, phrase in claims["discussion"]:
    check(f"discussion figure {literal} in {phrase!r}", stated(literal, DISCUSSION_SOURCE, phrase))
for literal, phrase in claims["path"]:
    check(f"path figure {literal} in {phrase!r}", stated(literal, PATH_SOURCE, phrase))
for literal, phrase in claims["standard-errors"]:
    check(f"standard-errors figure {literal} in {phrase!r}", stated(literal, STANDARD_ERRORS_SOURCE, phrase))

caption_sections = {
    "documented": normalized(DOCUMENTED_SOURCE),
    "main": normalized(MAIN_SOURCE),
    "published-run": normalized(PUBLISHED_RUN_SOURCE),
    "alternatives": normalized(ALTERNATIVES_SOURCE),
    "terms": normalized(TERMS_SOURCE),
    "path": normalized(PATH_SOURCE),
    "standard-errors": normalized(STANDARD_ERRORS_SOURCE),
}
for label, ok in check_captions(caption_sections, TABLES):
    check(label, ok)

check("CE income implicates", has_number(
    "BLS imputes missing CE income five times, and we use the mean of the five", text=normalized(STANDARD_ERRORS_SOURCE)
))
check(
    "Appendix B names each changed replicate-weight quarter pair exactly once",
    re.findall(r"\b(\d{4}Q[1-4]) and (\d{4}Q[1-4])\b", normalized(STANDARD_ERRORS_SOURCE))
    == half_sample_pairs(inkind_inputs["uncertainty"]),
)
for label, ok in check_imputation(inkind_inputs, rent_sensitivity, normalized(IMPUTATION_SOURCE), has_number, count_word):
    check(f"in-kind prose: {label}", ok)

availability = normalized(AVAILABILITY_SOURCE)
for supporting_path in LINKED_SUPPORTING_PATHS:
    check(f"manuscript links fixed supporting document: {supporting_path}", pinned_links(supporting_path, availability))
check("paper links each receipt at its recorded commit and the data/inkind folder", receipt_links(availability))
check(
    "availability cites the companion calculator's estimators",
    has_number("the companion calculator [@spmcalculator2026code] holds the estimators", text=availability),
)
check(
    "availability describes the pre-render checks",
    has_number(
        "Before each render, we check the receipts' hashes and recompute each threshold gap and standard "
        "error from the receipts' thresholds and replicate thresholds. We also rebuild the home internet term "
        "from its band means and check that the component terms sum to each gap. `scripts/check_paper.py` "
        "holds these checks",
        text=availability,
    ),
)
check(
    "availability names the receipt count and calculator commits",
    has_number(f"We keep {count_word(len(receipt_commits))} receipts from the calculator", text=availability)
    and all(f"`{commit}`" in availability for commit in receipt_commits.values()),
)
check(
    "availability identifies the rent sensitivity script, source, year and receipt",
    has_number(
        f"we use the paper repository's `{rent_sensitivity['generated_by']}` to rerun the calculator's rental model "
        f"at commit `{receipt_commits[REPLICATION][:7]}` for reference year {rent_sensitivity['reference_year']}. "
        f"The script writes `{RENT_SENSITIVITY.relative_to(REPO)}`. In its base case, we reproduce the imputation "
        f"receipt's {rent_sensitivity['reference_year']} rental assistance per assisted renter, and before each render "
        f"we check all {count_word(len(rental_tests(rent_sensitivity)))} tests against that file",
        text=availability,
    ),
)
check(
    "rolling reproducibility identity matches the sealed calculator commit and content",
    has_ordered([
        f"published {anchor_year} thresholds and shares in @tbl-current-release",
        "calculator's 1.0.0 release candidate at commit", f"`{CALCULATOR_COMMIT}` [@spmcalculator2026]",
        "which records them as published values", "candidate's content digest is", CONTENT_SHA256,
    ], text=availability),
)

# The in-kind accounting of BLS's growth beyond CPI-U and the 2024-2025
# renter split. The paper no longer reports either, but build_inkind_tables.py
# still writes inkind_accounting.md from the accounting, so the guard still
# checks that its parts add up and that it starts from the thresholds BLS
# reissued in July 2026.
GROWTH_FIRST = inkind_se["growth_window"][0]
package_run = inkind["runs"]["package"]
bls_shares = [inkind["bls"][t]["imputed_share_beyond_cpi_u"] for t in TENURES]
renter = package_run["growth"]["renter"]
recent = inkind["bls_2024_2025"]["renter"]
accounting = [inkind["accounting"][t] for t in TENURES]
# The same split with BLS's Other share kept separate: the benefits' five
# share rows in place of their terms.
separate = [inkind["accounting_other_separate"][t] for t in TENURES]
separate_price_shares = [part["shares"]["prices"] for part in separate]
price_shares = [part["shares"]["prices"] for part in accounting]
try:
    check_cpi_vintage(bls_cpiu_2025)
    cpi_vintage_ok = True
except ValueError:
    cpi_vintage_ok = False

inkind_data_checks = (
    (
        "three-part accounting of BLS's growth beyond CPI-U",
        all(
            math.isclose(
                part["prices"] + part["benefits"] + part["out_of_pocket"], part["excess"], abs_tol=1e-9
            )
            and math.isclose(part["shares"]["benefits"], share, rel_tol=1e-9)
            for part, share in zip(accounting, bls_shares, strict=True)
        ),
    ),
    (
        # The component receipt keeps home internet in its own out-of-pocket
        # component, and I sums only the benefits' terms or rows: for BLS's
        # series and ours, inkind_inputs rebuilds both from the band means
        # without internet, so internet stays in B - I on both sides.
        "home internet counts with out-of-pocket spending in the accounting",
        "We count home internet as out-of-pocket spending in its own component, and no in-kind total, share or "
        "contribution includes it" in inkind_inputs["components"]["limitations"],
    ),
    (
        "accounting with the index's lead on the benefits' terms",
        all(
            math.isclose(sum(part["index_on_benefits_shares"].values()), 100, abs_tol=1e-9)
            and math.isclose(
                part["index_on_benefits_shares"]["out_of_pocket"], part["shares"]["out_of_pocket"], abs_tol=1e-9
            )
            and 0 < part["index_on_benefits_shares"]["benefits"] < part["shares"]["benefits"]
            for part in accounting
        ),
    ),
    (
        "accounting with the Other share kept separate",
        all(
            math.isclose(part["prices"] + part["benefits"] + part["out_of_pocket"], part["excess"], abs_tol=1e-9)
            and math.isclose(part["excess"], spread["excess"], abs_tol=1e-9)
            and 0 < part["shares"]["benefits"] < spread["shares"]["benefits"]
            and math.isclose(
                part["index_on_benefits_shares"]["out_of_pocket"], part["shares"]["out_of_pocket"], abs_tol=1e-9
            )
            for part, spread in zip(separate, accounting, strict=True)
        ),
    ),
    (
        "both accountings round the index's share alike",
        f"{min(price_shares):.0f} {max(price_shares):.0f}"
        == f"{min(separate_price_shares):.0f} {max(separate_price_shares):.0f}",
    ),
    (
        # load_inkind already requires BLS's shares to reproduce each year's
        # thresholds within $0.00001 through the share identities. This check
        # adds that the 2022 thresholds the component receipt starts from are
        # the ones BLS reissued on July 17, 2026, not the earlier release.
        "growth split from BLS's July 2026 reissue",
        all(
            inkind_inputs["components"]["bls"]["years"][str(GROWTH_FIRST)]["published_thresholds"][tenure]
            == corrected[int(GROWTH_FIRST)][tenure]
            != published[int(GROWTH_FIRST)][tenure]
            for tenure in TENURES
        ),
    ),
    ("CPI-U vintage on BLS's 2025 page", cpi_vintage_ok),
    (
        "renter shortfall with imputed terms removed",
        renter["less_bls"] < renter["less_bls_without_imputed_terms"] < 0,
    ),
    (
        "BLS 2024-2025 renter growth without its imputed terms",
        math.isclose(recent["growth"] - recent["growth_without_imputed_terms"], recent["imputed_points"], abs_tol=1e-9)
        and 0 < recent["rental_assistance_points"] < recent["imputed_points"],
    ),
)
for label, ok in inkind_data_checks:
    check(f"in-kind data: {label}", ok)

# The abstract states each figure and year as often as its ties require,
# all written as bare numbers, and no other number. Any token that holds a digit counts, so
# ".85", "2,31", "10,000" and the "31" of "2. 31" count. So a changed,
# signed or added figure, a unit glued to a figure, a range with a numeral
# at either end, or a rounded copy, fails even beside a correct copy; a
# statement whose wording changed cannot hide a drifted figure from its tie;
# and a tied figure restated in other wording, or a correct copy beside a
# changed statement, fails as a second copy.
# Each token minus any of ( ) , . ; : at its ends. Other punctuation stays,
# so "2025's", "2025?" or a quoted "2025" fails the check.
abstract_numbers = Counter(token.strip("(),.;:") for token in re.findall(r"\S*\d\S*", ABSTRACT))
check(
    "abstract states exactly the numbers the guard lists, each as a bare number",
    bool(ABSTRACT) and abstract_numbers == ABSTRACT_NUMBERS,
)
if ABSTRACT and abstract_numbers != ABSTRACT_NUMBERS:
    failure_notes.append(
        f"the abstract states {sorted((abstract_numbers - ABSTRACT_NUMBERS).elements())} beyond the lists "
        f"and lacks {sorted((ABSTRACT_NUMBERS - abstract_numbers).elements())}"
    )

if failures:
    print("PAPER DRIFT CHECK FAILED:")
    for f in failures:
        print(f"  - {f}")
    for note in failure_notes:
        print(f"    {note}")
    report_phrase_misses()
    sys.exit(1)
print(
    f"paper drift check passed ({len(EXPECTED_TABLES)} tables, {len(listed)} frozen + {len(current_listed)} retrospective + {len(ROLLING_FILES)} rolling + {len(INKIND_FILES)} in-kind artifacts, prose pins OK)"
)
