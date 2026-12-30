"""Check forecasting/index.qmd against independently regenerated artifacts.

Run python3 -IB forecasting/scripts/check_manuscript.py. During drafting,
--allow-markers (or FORECASTING_ALLOW_MARKERS=1 for Quarto) suppresses
only the marker diagnostic. All other failures still stop pre-render.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from scripts.paper_text import block_problem, block_scalar_span
from forecasting.scripts.manuscript_claims import COUNT_WORDS, claims, table
from forecasting.scripts.verify_commitments import verify_commitments

GENERATORS = (
    "build_tables", "evaluate_nowcast_2025", "build_current_tables", "build_inkind_tables",
    "build_rule_scores", "build_pce_rule", "build_text_figures", "build_release_timing",
)
JSON_OUTPUTS = (
    "data/evaluation_2025.json",
    "forecasting/data/rule_scores_2020_2025.json",
    "forecasting/data/pce_rule_scores_2006_2025.json",
    "forecasting/data/text_figures.json",
)
TABLES = {
    "cumulative": "cumulative_growth", "inkind-accounting": "inkind_accounting",
    "timing": "release_timing", "composite": "composite_validation", "pce": "pce_rule_scores",
    "rule-scores": "rule_scores", "growth-runs": "growth_rule_runs",
    "growth-after": "growth_rule_after_the_fact", "backtest": "backtest", "nowcast": "nowcast",
    "evaluation": "evaluation_main", "evaluation-levels": "evaluation_levels_main",
    "rolling": "rolling_projection", "rolling-validation": "rolling_validation",
}
MARKER = re.compile(r"\[NEEDS\s+CITATION|\b(?:PENDING|TODO)\b", re.I)
BANNED = ("as BLS does", "closest", "as close as possible")
CITATION = re.compile(r"(?<![^\W_])(?<!\\)@\{?(\w+(?:[:.#$%&+?<>~/-]\w+)*)")
TARGET = re.compile(r"\{#((?:sec|tbl)-[\w-]+)(?=[\s}])")
INCLUDE = re.compile(r"\{\{<\s*include\s+(.+?)\s*>\}\}", re.S)
# Match *every* digit run, even inside an unexpected token. Years and
# quarters require a contextual pin just like measurements.
TOKEN = re.compile(
    r"\d+(?:[.,]\d+)*|\b(?:" + "|".join(COUNT_WORDS) +
    r"|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million"
    r"|half|single|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\b", re.I
)


def regenerate(repo: Path) -> dict[str, bytes]:
    """Run each writer out of tree. The seed writers still use paper/tables/."""
    outputs = {}
    with tempfile.TemporaryDirectory(prefix="forecasting-check-") as tmp:
        for name in GENERATORS:
            script = repo / "forecasting/scripts" / (name + ".py")
            # In isolated mode only the seed's own directory is needed for
            # its sibling imports. Never put the process cwd on sys.path.
            run = subprocess.run(
                [sys.executable, "-IB", "-c",
                 "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
                 "runpy.run_path(sys.argv.pop(1),run_name='__main__')",
                 str(script.parent), str(script), "--output-root", tmp],
                cwd=repo, text=True, capture_output=True,
            )
            if run.returncode:
                raise ValueError(f"{script.name} failed\n{run.stdout}{run.stderr}")
        for path in Path(tmp).rglob("*.md"):
            key = f"forecasting/tables/{path.name}"
            if key in outputs:
                raise ValueError(f"Multiple writers for {key}")
            outputs[key] = path.read_bytes()
        for name in JSON_OUTPUTS:
            outputs[name] = (Path(tmp) / name).read_bytes()
    return outputs


def check_artifacts(repo: Path, source: str, outputs: dict[str, bytes]) -> list[str]:
    errors = []
    includes = [m.strip().strip("'\"") for m in INCLUDE.findall(source)]
    for label, name in TABLES.items():
        path = f"tables/{name}.md"
        if not re.search(r":::\s*\{#tbl-" + label + r"\}\s*\{\{<\s*include\s+['\"]?"
                         + re.escape(path) + r"""['"]?\s*>\}\}""", source):
            errors.append(f"expected {path} under #tbl-{label}")
    for path, count in Counter(includes).items():
        key = "forecasting/" + path
        if not re.fullmatch(r"tables/[\w-]+\.md", path) or key not in outputs:
            errors.append(f"no table generator for {path}")
        elif count != 1:
            errors.append(f"included {count} times: {path}")
        elif not (repo / key).is_file() or (repo / key).read_bytes() != outputs[key]:
            errors.append(f"missing or stale table: {key}")
    for key in JSON_OUTPUTS:
        if not (repo / key).is_file() or (repo / key).read_bytes() != outputs[key]:
            errors.append(f"missing or stale JSON: {key}")
    if (repo / "forecasting/tables/backtest.md").is_file():
        rows = table(repo, "backtest")
        ranking = ("Replication growth", "Equal blend", "Composite prices", "CPI-U")
        try:
            means = {row[0].split(" (")[0]: float(row[-1]) for row in rows}
        except ValueError:
            errors.append("invalid mean in forecasting/tables/backtest.md")
        else:
            if (len(rows) != len(ranking) or means.keys() != set(ranking)
                    or not all(means[a] < means[b] for a, b in zip(ranking, ranking[1:]))):
                errors.append("the repaired benchmark ranking has changed")
    return errors


def bibliography_keys(bib: str) -> set[str]:
    return set(re.findall(r"(?im)^[ \t]*@(?!(?:comment|preamble|string)\b)\w+\s*[{(]\s*([^,\s{}]+),", bib))


CitedFigures = dict[str, dict[str, list[str]]]


def cited_figures(document: dict, bib: str) -> CitedFigures:
    """Index the source record by heading and phrase, keeping required keys."""
    if not isinstance(document, dict) or not isinstance(document.get("figures"), list):
        raise ValueError("cited_figures.json requires a figures list")
    if not isinstance(document.get("description"), str) or not document["description"].strip():
        raise ValueError("cited_figures.json requires a description")
    keys = bibliography_keys(bib)
    seen = set()
    cited = {}
    for i, entry in enumerate(document["figures"]):
        label = f"cited_figures.json figures[{i}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{label} must be an object")
        for field in ("section", "phrase", "locator", "url", "quote", "checked"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise ValueError(f"{label} needs a nonempty {field} string")
        citations = entry.get("citations")
        if not isinstance(citations, list) or not all(isinstance(k, str) and k.strip() for k in citations):
            raise ValueError(f"{label} needs a list of citations")
        for key in citations:
            if key not in keys:
                raise ValueError(f"{label} unknown citation @{key}")
        url = entry["url"]
        if not re.fullmatch(r"https://\S+", url) or not urlsplit(url).hostname:
            raise ValueError(f"{label} requires an https URL")
        try:
            checked = date.fromisoformat(entry["checked"])
        except ValueError as exc:
            raise ValueError(f"{label} invalid checked date") from exc
        if checked.isoformat() != entry["checked"]:
            raise ValueError(f"{label} expected YYYY-MM-DD for checked date")
        phrase = " ".join(entry["phrase"].split())
        if phrase in seen:
            raise ValueError(f"{label} duplicate phrase {phrase!r}")
        seen.add(phrase)
        cited.setdefault(entry["section"], {})[phrase] = citations
    return cited


def check_references(text: str, bib: str) -> list[str]:
    keys = bibliography_keys(bib)
    cited = set(CITATION.findall(text))
    refs = {key for key in cited if key.startswith(("tbl-", "sec-"))}
    targets = Counter(TARGET.findall(text))
    # Quarto emits an HTML id for an unnumbered appendix, but cannot
    # generate a numbered section reference to it in either format.
    unnumbered = set(re.findall(r"\{#(sec-[\w-]+)\s+[^}]*\.unnumbered\b", text))
    return (
        [f"unknown citation @{key}" for key in sorted(cited - refs - keys)]
        + [f"unresolved reference @{key}" for key in sorted(refs - targets.keys())]
        + [f"unresolved reference @{key} (unnumbered)" for key in sorted(refs & unnumbered)]
        + [f"unreferenced target #{key}" for key in sorted(targets.keys() - refs)]
        + [f"duplicate target #{key}" for key, n in targets.items() if n > 1]
    )


def blank(match: re.Match) -> str:
    """Preserve line numbers while concealing material that isn't prose."""
    return " " + "\n" * match.group().count("\n")


def without_code(source: str) -> str:
    source = re.sub(r"(?ms)^[ \t]*(\x60{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*$", blank, source)
    return re.sub(r"<!--.*?-->|(\x60+)[^\x60]*?\1", blank, source, flags=re.S)


def prose(source: str) -> str:
    # Keep captions, link text and prose around inline equations. Exclude
    # math, pipe tables, locators and includes. Keep keys until we know
    # which paragraph contains each cited phrase.
    text = re.sub(r"(?m)^[ \t]*\|[^\n]*\|[ \t]*$", blank, source)
    # Bracketed editorial notes are checked separately by the marker scan.
    text = re.sub(r"\[PENDING(?:-GEN)?:[^\[\]]*\]", blank, text)
    # Inline formulas in this manuscript start with a symbol. A bare
    # dollar amount (or a numeral wrapped in math delimiters) is prose.
    text = re.sub(r"(?s)\$\$.*?\$\$|(?<!\\)\$(?=[A-Za-z\\(])[^$]+(?<!\\)\$", blank, text)
    text = re.sub(r"(?<=\w), pp?\. \d+(?:–\d+)?(?=\])", blank, text)
    text = re.sub(r"\]\([^)]*\)|\{#(?:sec|tbl)-[^}]+\}", blank, text)
    text = INCLUDE.sub(blank, text)
    return text.replace(r"\$", "$")


def bounded(phrase: str) -> str:
    """Reject affixes, signs, extra decimal places and compound counts."""
    left = r"(?<![\w‐‑−+–$-])" if phrase[0].isalnum() or phrase[0] == "$" else ""
    if phrase[0].isdigit():
        left += r"(?<![.,])"
    right = r"(?![\w‐‑-])" if phrase[-1].isalnum() else ""
    if phrase[-1].isdigit():
        right += r"(?![.,]\d|[%–])"
    return left + re.escape(phrase) + right


def check_section(section: str, raw: str, first_line: int, phrases: list[str]) -> list[str]:
    # Keep positions, not a bag of expected numbers. A valid mention
    # cannot pay for another occurrence, even in the same sentence.
    lines = [" ".join(line.split()) for line in raw.splitlines()]
    text = " ".join(line for line in lines if line)
    errors = []
    covered = bytearray(len(text))
    for phrase in phrases:
        matches = list(re.finditer(bounded(phrase), text))
        if len(matches) != 1:
            errors.append(f"{section}: expected once, found {len(matches)}: {phrase!r}")
        else:
            match = matches[0]
            covered[match.start():match.end()] = b"\1" * len(match.group())
    offset = 0
    for line_no, line in enumerate(lines, first_line):
        if not line:
            continue
        for token in TOKEN.finditer(line):
            if not all(covered[offset + token.start():offset + token.end()]):
                errors.append(f"line {line_no}: unpinned {token.group()!r} in {section}")
        offset += len(line) + 1
    return errors


def check_figures(source: str, pins: dict[str, list[str]], cited: CitedFigures) -> list[str]:
    def check_passage(title: str, raw: str, first_line: int) -> list[str]:
        required = cited.get(title, {})
        phrases = [*pins.get(title, []), *required]
        errors = check_section(title, CITATION.sub(blank, raw), first_line, phrases)
        if required:
            paragraphs = [
                (" ".join(CITATION.sub(blank, p).split()), set(CITATION.findall(p)))
                for p in re.split(r"\n\s*\n", raw)
            ]
            for phrase, citations in required.items():
                for key in citations:
                    if not any(key in keys and re.search(bounded(phrase), text) for text, keys in paragraphs):
                        errors.append(f"{title}: missing @{key} in paragraph with {phrase!r}")
        return errors

    problem = block_problem(source, "abstract")
    if problem:
        return [f"cannot read abstract: {problem}"]
    start, end = block_scalar_span(source, "abstract")
    abstract = source[start:end]
    errors = check_passage("abstract", abstract, 1 + source.count("\n", 0, start))
    body_start = re.search(r"(?m)^(?:---|\.\.\.)[ \t]*$", source[end:])
    if not body_start:
        return ["cannot find end of front matter"]
    start = end + body_start.end()
    body = prose(without_code(source[start:]))
    headings = list(re.finditer(r"(?m)^#+[ \t]+(.+)$", body))
    seen = set()
    # No numeric prose may hide before the first heading, in a new
    # section, or in a subsection with a similar title.
    first = 1 + source.count("\n", 0, start)
    preamble = body[:headings[0].start()] if headings else body
    errors += check_section("preamble", CITATION.sub(blank, preamble), first, [])
    sections = pins.keys() | cited.keys()
    for i, heading in enumerate(headings):
        title = " ".join(CITATION.sub(blank, heading[1]).split())
        if title in seen:
            errors.append(f"duplicate section {title}")
        seen.add(title)
        stop = headings[i + 1].start() if i + 1 < len(headings) else len(body)
        errors += check_passage(title, body[heading.end():stop], first + body.count("\n", 0, heading.end()))
        if title not in pins and TOKEN.search(title):
            errors.append(f"unpinned heading {title}")
    errors += [f"missing section {key}" for key in sorted(sections - seen - {"abstract"})]
    return errors


def check_text(source: str, bib: str, pins: dict[str, list[str]], cited: CitedFigures,
               allow_markers: bool = False) -> list[str]:
    errors = []
    if not allow_markers:
        for match in MARKER.finditer(source):
            line = 1 + source.count("\n", 0, match.start())
            errors.append(f"line {line}: unresolved marker {match.group()}")
    words = " ".join(source.casefold().split())
    errors.extend(f"prohibited phrase {p!r}" for p in BANNED if p.casefold() in words)
    errors += check_references(without_code(source), bib)
    errors += check_figures(source, pins, cited)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-markers", action="store_true", help="permit drafting markers only")
    args = parser.parse_args()
    allow = args.allow_markers or os.getenv("FORECASTING_ALLOW_MARKERS") == "1"
    errors = []
    try:
        source = (REPO / "forecasting/index.qmd").read_bytes().decode("utf-8-sig")
        bib = (REPO / "forecasting/references.bib").read_text(encoding="utf-8")
        cited = cited_figures(json.loads((REPO / "forecasting/data/cited_figures.json").read_bytes()), bib)
        errors += verify_commitments(REPO)
        outputs = regenerate(REPO)
        errors += check_artifacts(REPO, without_code(source), outputs)
        pins = claims(REPO)
        errors += check_text(source, bib, pins, cited, allow)
        print(f"Checked {len(INCLUDE.findall(source))} table includes, {len(JSON_OUTPUTS)} JSON files "
              f"and {sum(map(len, pins.values()))} computed and {sum(map(len, cited.values()))} cited figures.")
    except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
        errors.append(f"cannot check forecasting evidence: {exc}")
    for error in errors:
        print(f"FAIL {error}")
    print(f"Forecasting manuscript: {len(errors)} failure(s).")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
