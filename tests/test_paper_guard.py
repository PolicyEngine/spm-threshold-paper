"""Mutation tests run the real guard in independent temporary Git clones."""

import ast
import builtins
import hashlib
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load_paper_text():
    """The guard's own text helpers, so fixtures edit the text the guard reads."""
    spec = importlib.util.spec_from_file_location(
        "paper_guard_text", REPO / "scripts/paper_text.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PAPER_TEXT = load_paper_text()
ROLLING_NAME = "rolling_forecast_2026_09_09.json"
DISCUSSION_HEADING = "# Discussion {#sec-discussion}\n"
INTRO_HEADING = "# Introduction {#sec-intro}\n"
RELEASE_HEADING = "::: {#tbl-current-release}"
METHOD_HEADING = "# Building the thresholds from public files {#sec-method}"
INKIND_NAMES = (
    "ce_inkind_bls_components_2019_2025.json",
    "ce_inkind_replication_2019_2025.json",
    "ce_replicate_uncertainty_2019_2025.json",
    "provenance.json",
)
# The calculator commit the provenance record names for each receipt. The
# fixtures that edit a named commit read it here, so they follow a repin of
# the receipts rather than a literal.
INKIND_COMMITS = {
    Path(path).name: record["calculator_commit"]
    for path, record in json.loads((REPO / "data/inkind/provenance.json").read_text())["artifacts"].items()
}
# The ten tables of the forecasting experiments the paper no longer reports.
# The test lists them here rather than reading the guard's FORECAST_TABLES, so
# a guard edit that moves one back into ARTICLE_TABLES fails the test.
FORECASTING_TABLES = (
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
)

ABSTRACT_UNREAD = "paper's abstract cannot be read:"
ABSTRACT_INVENTORY = "abstract states exactly the numbers the guard lists, each as a bare number"

RELEASE_TIE = "published reference thresholds"
RELEASE_PHRASE = "published 2025 reference-family thresholds"
SECTION_PROSE_MUTATIONS = (
    (
        "release year",
        "release",
        r"published 2025",
        "published 2024",
        (RELEASE_TIE,),
        RELEASE_PHRASE,
    ),
)

# Each multi-word literal read from a raw slice, its section and its tie.
RAW_LITERALS = (
    ("release", "published 2025", RELEASE_TIE),
)


def whitespace_papers():
    """The papers the whitespace test builds for each spacer, as (name,
    rows) pairs. Each row names a section, a literal, its tie and the
    positions, counted from 1, of the literal's spaces that the paper
    respaces. A tie fails when any one of its literals fails, and a literal
    when any one of its spaces does, so when a paper respaces two spaces of
    one tie, the failure at one hides a mapping at the other. One paper
    respaces every space of every literal, for a mapping that needs them
    all. After it, each round takes the k-th literal of each tie whole and
    then one space position at a time. These papers miss a set of a tie's
    spaces when none of them respaces that set and no other space of the
    tie. The last papers take the missed sets, the k-th of them each tie's
    k-th missed set, so that for each nonempty set of a tie's spaces, some
    paper respaces that set and no other space of the tie. A paper that
    repeats an earlier one drops out."""
    ordinals = ("first", "second", "third")
    positions = {literal: tuple(range(1, literal.count(" ") + 1)) for _, literal, _ in RAW_LITERALS}
    rounds = [("every literal", [(where, literal, label, positions[literal]) for where, literal, label in RAW_LITERALS])]
    layers, counts = {}, {}
    for where, literal, label in RAW_LITERALS:
        counts[label] = counts.get(label, 0) + 1
        layers.setdefault(counts[label], []).append((where, literal, label))
    for k, rows in sorted(layers.items()):
        rounds.append((f"{ordinals[k - 1]} literals", [(where, literal, label, positions[literal]) for where, literal, label in rows]))
        for space in range(1, max(len(positions[literal]) for _, literal, _ in rows) + 1):
            rounds.append((
                f"{ordinals[k - 1]} literals, space {space}",
                [(where, literal, label, (space,)) for where, literal, label in rows if len(positions[literal]) >= space],
            ))
    papers, seen = [], set()

    def add(name, rows):
        if rows and frozenset(rows) not in seen:
            seen.add(frozenset(rows))
            papers.append((name, rows))

    for name, rows in rounds:
        add(name, rows)
    # Each tie's spaces as (section, literal, position), and, for each tie,
    # the sets of its spaces that some paper respaces with no other space of
    # the tie.
    spaces = {}
    for where, literal, label in RAW_LITERALS:
        spaces.setdefault(label, []).extend((where, literal, position) for position in positions[literal])
    met = {label: set() for label in spaces}
    for _, rows in papers:
        for label in met:
            chosen = frozenset((where, literal, position) for where, literal, tie, held in rows if tie == label for position in held)
            if chosen:
                met[label].add(chosen)
    missing = {
        label: [
            chosen
            for size in range(1, len(tie) + 1)
            for chosen in map(frozenset, itertools.combinations(tie, size))
            if chosen not in met[label]
        ]
        for label, tie in spaces.items()
    }
    for k in range(max(map(len, missing.values()))):
        rows = []
        for label, sets in missing.items():
            if k < len(sets):
                held = {}
                for where, literal, position in sorted(sets[k]):
                    held.setdefault((where, literal), []).append(position)
                rows.extend((where, literal, label, tuple(chosen)) for (where, literal), chosen in held.items())
        add(f"combinations {k + 1}", rows)
    return papers


# Whitespace that breaks a raw literal's single space and that normalized()
# collapses back to one space: a doubled space, a line break, a no-break
# space, a tab and a line break before an indented line.
SPACINGS = ("  ", "\n", "\u00a0", "\t", "\n ")


def failure_lines(stdout):
    """The labels the guard lists as failures, one per line."""
    return [line[4:] for line in stdout.splitlines() if line.startswith("  - ")]


def reflect_replicates(uncertainty, year):
    """Mirror each of one year's replicate thresholds around its full-sample
    value, with and without the benefits, in every run. Every squared
    deviation, and so every threshold's standard error, stays the same. The
    lift is a ratio of thresholds, so reflection moves its variance; reseal
    the recorded lift as a forger would."""
    inkind = load_inkind_module()
    for run in uncertainty["runs"].values():
        replicates = run["years"][year]["replicates"]
        series = list(replicates["without_in_kind"].values())
        series += [draw for draws in replicates["with_in_kind"].values() for draw in draws]
        for values in series:
            values[1:] = [2 * values[0] - value for value in values[1:]]
        for tenure, without in replicates["without_in_kind"].items():
            lifts = [
                [inkind._growth(w, v) for w, v in zip(without, draw)]
                for draw in replicates["with_in_kind"][tenure]
            ]
            run["years"][year]["in_kind_lift_percent"][tenure].update(inkind._rubin(lifts))


def load_inkind_module():
    """Load scripts/inkind_inputs.py for its growth and Rubin helpers."""
    spec = importlib.util.spec_from_file_location(
        "paper_guard_inkind_inputs", REPO / "scripts/inkind_inputs.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


def excluded_diagnostic(path):
    """Do not read or copy private worker diagnostics into test fixtures."""
    return str(path).endswith((".err", ".lane.log"))


def load_bounded():
    """Extract bounded() from scripts/check_paper.py, which runs its checks
    at import, so the test can call it on text it constructs."""
    tree = ast.parse((REPO / "scripts/check_paper.py").read_text())
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "bounded")
    namespace = {"re": re}
    exec(compile(ast.Module([function], []), "check_paper.bounded", "exec"), namespace)
    return namespace["bounded"]


class BoundedLiteralTests(unittest.TestCase):
    """bounded() keeps a pin's literal from matching inside a longer token."""

    CASES = (
        ("six states whose", "including in six states whose", True),
        ("six states whose", "including in twenty-six states whose", False),
        ("six states whose", "including in twenty\u2010six states whose", False),
        ("six states whose", "including in twenty\u2011six states whose", False),
        ("one of the five recipients", "the amount of one of the five recipients", True),
        ("one of the five recipients", "the amount of none of the five recipients", False),
        ("one of the five recipients", "the amount of twenty-one of the five recipients", False),
        ("five", "twenty\u2011five", False),
        ("five", "\u00e9five", False),
        ("in 2025", "\u00e9in 2025", False),
        ("in 2025", "units in 2025.", True),
        ("Garner", "the Garner–Munoz restrictions", True),
        ("1.9 percent", "an error of 11.9 percent", False),
        ("error of −1.9 percent", "a mean error of +1.9 percent", False),
        ('"Total Internet Share"', 'and "Total Internet Share" in 2025', True),
        ("(@sec-inkind-bls)", "as we report (@sec-inkind-bls).", True),
    )

    def test_literals_match_only_whole_tokens(self):
        bounded = load_bounded()
        for literal, text, expected in self.CASES:
            with self.subTest(literal=literal, text=text):
                self.assertEqual(bool(re.search(bounded(literal), text)), expected)


class LazySlices(Mapping):
    """Named slices, each computed by its function when read."""

    def __init__(self, functions):
        self.functions = functions

    def __getitem__(self, name):
        return self.functions[name]()

    def __iter__(self):
        return iter(self.functions)

    def __len__(self):
        return len(self.functions)


class PaperGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="spm-paper-test-")
        self.repo = Path(self.temp.name) / "paper"
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--shared",
                "--no-checkout",
                str(REPO),
                str(self.repo),
            ],
            check=True,
            capture_output=True,
        )
        names = (
            subprocess.check_output(
                ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                cwd=REPO,
            )
            .decode()
            .split("\0")
        )
        for name in names:
            if name and not excluded_diagnostic(name) and (REPO / name).is_file():
                destination = self.repo / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(REPO / name, destination)
        self.install_article()

    def install_article(self):
        # Restoring the paper from the checkout resets the fixture between
        # mutation subtests.
        text = (REPO / "paper/index.qmd").read_text()
        # Isolate mutations from the availability section's missing links.
        # The integration test below always checks the unmodified manuscript.
        links = [
            f"[{name}](https://github.com/PolicyEngine/spm-calculator/blob/{commit}/spm_calculator/data/current/{name})"
            for name, commit in INKIND_COMMITS.items()
            if f"/{commit}/spm_calculator/data/current/{name})" not in text
        ]
        if links:
            end = "# References {.unnumbered}"
            text = text.replace(end, "\n".join(links) + "\n\n" + end)
        (self.repo / "paper/index.qmd").write_text(text)

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self):
        return {
            str(p.relative_to(self.repo)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in self.repo.rglob("*")
            if (
                not excluded_diagnostic(p)
                and ".git" not in p.relative_to(self.repo).parts
                and p.is_file()
            )
        }

    def run_guard(self):
        before = self.snapshot()
        result = subprocess.run(
            [sys.executable, "-B", "scripts/check_paper.py"],
            cwd=self.repo,
            capture_output=True,
            check=False,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(before, self.snapshot(), "Guard changed checkout bytes")
        return result

    def test_integrated_fixture_guard_leaves_sources_unchanged(self):
        shutil.copyfile(REPO / "paper/index.qmd", self.repo / "paper/index.qmd")
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_corrupt_evaluation_fails_before_generator_without_repair(self):
        (self.repo / "data/evaluation_2025.json").write_text("invalid committed JSON\n")
        (self.repo / "scripts/evaluate_nowcast_2025.py").write_text(
            "from pathlib import Path\nPath('GENERATOR_RAN').write_text('wrong')\n"
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("generators were not run", result.stdout)
        self.assertFalse((self.repo / "GENERATOR_RAN").exists())

    def test_current_corruption_fails_before_generator_without_repair(self):
        (self.repo / "data/current/ce_replication_2019_2025.json").write_text(
            "invalid current JSON\n"
        )
        (self.repo / "scripts/build_current_tables.py").write_text(
            "from pathlib import Path\nPath('GENERATOR_RAN').write_text('wrong')\n"
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("generators were not run", result.stdout)
        self.assertIn("current artifact hash mismatch", result.stdout)
        self.assertFalse((self.repo / "GENERATOR_RAN").exists())

    def test_current_internal_content_hash_is_checked_after_file_hash(self):
        release_path = self.repo / "data/current/spm-release.json"
        release = json.loads(release_path.read_text())
        release["years"]["2025"]["thresholds"]["renter"] += 1
        release_path.write_text(json.dumps(release))
        manifest = self.repo / "data/current/SHA256SUMS"
        lines = manifest.read_text().splitlines()
        lines = [
            (
                f"{hashlib.sha256(release_path.read_bytes()).hexdigest()}  data/current/spm-release.json"
                if line.endswith("data/current/spm-release.json")
                else line
            )
            for line in lines
        ]
        manifest.write_text("\n".join(lines) + "\n")
        # Bypass only the independent frozen-manifest byte pin in this private
        # fixture so this attack reaches the release's inner content seal.
        guard_path = self.repo / "scripts/check_paper.py"
        original_manifest_hash = hashlib.sha256(
            (REPO / "data/current/SHA256SUMS").read_bytes()
        ).hexdigest()
        guard_path.write_text(
            guard_path.read_text().replace(
                original_manifest_hash,
                hashlib.sha256(manifest.read_bytes()).hexdigest(),
            )
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("release canonical content hash", result.stdout)

    def test_retrospective_manifest_history_cannot_be_amended(self):
        manifest = self.repo / "data/current/SHA256SUMS"
        manifest.write_text(manifest.read_text() + "\n")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("retrospective checksum manifest history changed", result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def test_forecasting_tables_must_stay_out_of_the_article(self):
        """The guard still regenerates and checks the forecasting tables, but
        the article reports none of them, so including any one fails. Each
        subtest restores the paper first, and run_guard checks that the guard
        changes no file, so each starts from a clean fixture. The last
        includes all ten, which must fail as one line that names each."""
        path = self.repo / "paper/index.qmd"
        cases = [(name,) for name in FORECASTING_TABLES] + [FORECASTING_TABLES]
        for names in cases:
            with self.subTest(tables=names):
                self.install_article()
                prose = path.read_text()
                for name in names:
                    directive = "{{< include tables/" + name + " >}}"
                    self.assertNotIn(directive, prose)
                    prose += "\n" + directive + "\n"
                path.write_text(prose)
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                lines = [line for line in failure_lines(result.stdout) if line.startswith("qmd includes outside allowlist")]
                self.assertEqual(len(lines), 1, lines)
                for name in names:
                    self.assertIn(f"'{name}'", lines[0])
        self.install_article()

    def refresh_rolling_manifest(self):
        manifest = self.repo / "data/current/ROLLING_SHA256SUMS"
        lines = []
        for line in manifest.read_text().splitlines():
            _, name = line.split()
            digest = hashlib.sha256((self.repo / name).read_bytes()).hexdigest()
            lines.append(f"{digest}  {name}")
        manifest.write_text("\n".join(lines) + "\n")

    def test_rolling_corruption_fails_before_generators_without_repair(self):
        (self.repo / "data/current" / ROLLING_NAME).write_text("invalid JSON\n")
        (self.repo / "scripts/build_current_tables.py").write_text(
            "from pathlib import Path\nPath('GENERATOR_RAN').write_text('wrong')\n"
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rolling artifact hash mismatch", result.stdout)
        self.assertIn("generators were not run", result.stdout)
        self.assertFalse((self.repo / "GENERATOR_RAN").exists())

    def test_rolling_provenance_mismatches_fail_after_manifest_refresh(self):
        path = self.repo / "data/current/rolling_provenance.json"
        original = json.loads(path.read_text())
        cases = (
            ("content_sha256", "rolling canonical content hash"),
            ("source_sha256", "rolling source fingerprints"),
            ("code_sha256", "rolling executed code fingerprints"),
            ("calculator_commit", "rolling calculator commit"),
        )
        for field, label in cases:
            with self.subTest(field=field):
                provenance = json.loads(json.dumps(original))
                if isinstance(provenance[field], dict):
                    provenance[field][next(iter(provenance[field]))] = "0" * 64
                else:
                    provenance[field] = "0" * len(provenance[field])
                path.write_text(json.dumps(provenance))
                self.refresh_rolling_manifest()
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(label, result.stdout)
                self.assertIn("generators were not run", result.stdout)
        path.write_text(json.dumps(original))
        self.refresh_rolling_manifest()

    def test_self_consistently_resealed_rolling_amount_cannot_replace_release(self):
        path = self.repo / "data/current" / ROLLING_NAME
        artifact = json.loads(path.read_text())
        artifact["scenarios"]["ce_trend"]["years"]["2026"]["thresholds"]["renter"] += 1
        artifact["content_sha256"] = hashlib.sha256(
            json.dumps(
                {
                    key: value
                    for key, value in artifact.items()
                    if key != "content_sha256"
                },
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
        ).hexdigest()
        path.write_text(json.dumps(artifact))
        provenance_path = self.repo / "data/current/rolling_provenance.json"
        provenance = json.loads(provenance_path.read_text())
        provenance["content_sha256"] = artifact["content_sha256"]
        provenance["artifact_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        provenance_path.write_text(json.dumps(provenance))
        self.refresh_rolling_manifest()
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rolling artifact hash mismatch", result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def test_rolling_manifest_must_cover_exact_additional_artifacts(self):
        (self.repo / "data/current/ROLLING_SHA256SUMS").write_text("")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rolling", result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def test_rolling_projection_drift_is_detected_without_repair(self):
        table = self.repo / "paper/tables/rolling_projection.md"
        table.write_text(table.read_text() + "unreviewed forecast row\n")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "generated output drifted: paper/tables/rolling_projection.md",
            result.stdout,
        )

    def test_rolling_validation_missing_is_detected_without_repair(self):
        (self.repo / "paper/tables/rolling_validation.md").unlink()
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("generated tables present == expected", result.stdout)
        self.assertIn("rolling_validation.md", result.stdout)

    def test_regenerated_evaluation_json_drift_is_detected(self):
        path = self.repo / "scripts/evaluate_nowcast_2025.py"
        path.write_text(
            path.read_text().replace(
                '(OUTPUT_DATA / "evaluation_2025.json").write_text',
                'summary["unreviewed_change"] = True\n(OUTPUT_DATA / "evaluation_2025.json").write_text',
            )
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "generated output drifted: data/evaluation_2025.json", result.stdout
        )

    def test_missing_and_extra_tables_fail_without_restoring_them(self):
        (self.repo / "paper/tables/evaluation.md").unlink()
        (self.repo / "paper/tables/extra.md").write_text("unexpected table\n")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("generated tables present == expected", result.stdout)

    def test_forecast_record_is_required(self):
        (self.repo / "docs/forecast-record.md").unlink()
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("forecast registration record exists", result.stdout)

    def test_pinned_supporting_documents_match_linked_commit(self):
        for name in (
            "docs/forecast-record.md",
            "data/PROVENANCE.md",
            "docs/reproducing-experiments.md",
        ):
            with self.subTest(path=name):
                path = self.repo / name
                original = path.read_bytes()
                # Retain every guarded literal: altered supporting prose
                # must still fail if the manuscript links unchanged bytes.
                path.write_bytes(original + b"\nUnregistered supporting text.\n")
                result = self.run_guard()
                path.write_bytes(original)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(
                    f"pinned supporting document matches: {name}", result.stdout
                )

    def test_forecast_record_mutation_is_detected(self):
        path = self.repo / "docs/forecast-record.md"
        path.write_text(path.read_text().replace("$41,099.57", "$41,099.58"))
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("forecast record original literal 41,099.57", result.stdout)

    def test_evaluation_archive_tampering_is_detected(self):
        path = self.repo / "paper/tables/evaluation.md"
        path.write_text(path.read_text().replace("0.98%", "0.99%"))
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "generated output drifted: paper/tables/evaluation.md", result.stdout
        )

    def test_evaluation_main_matches_the_four_primary_rules(self):
        archive = (self.repo / "paper/tables/evaluation.md").read_text().splitlines()
        main = (self.repo / "paper/tables/evaluation_main.md").read_text().splitlines()
        self.assertEqual(main[:2], archive[:2])
        self.assertEqual(len(main), 6)
        self.assertEqual(
            main[2:],
            [
                archive[2].replace(
                    "**Amended nowcast (50/50 blend, committed)**",
                    "**Committed equal blend**",
                ),
                archive[4].replace(
                    "CE replication growth ratio alone", "CE replication growth ratio"
                ),
                archive[5].replace(
                    "FCSUti-composite CPI aging alone", "Composite-price adjustment"
                ),
                archive[6].replace(
                    "All-Items CPI-U aging (status quo)", "All-Items CPI-U adjustment"
                ),
            ],
        )
        levels = (self.repo / "paper/tables/evaluation_levels.md").read_text()
        main_levels = (self.repo / "paper/tables/evaluation_levels_main.md").read_text()
        self.assertEqual(
            main_levels, levels.replace("Amended nowcast", "Committed nowcast")
        )

    def test_archived_table_still_checked_when_not_in_article(self):
        qmd = (self.repo / "paper/index.qmd").read_text()
        self.assertNotIn("include tables/package_errors.md", qmd)
        (self.repo / "paper/tables/package_errors.md").write_text("changed archive\n")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "generated output drifted: paper/tables/package_errors.md", result.stdout
        )

    def test_generator_failure_leaves_source_files_unchanged(self):
        (self.repo / "scripts/evaluate_nowcast_2025.py").write_text(
            "raise RuntimeError('fixture failure')\n"
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("evaluate_nowcast_2025.py failed", result.stdout)

    def test_moved_tag_is_rejected_in_independent_clone(self):
        subprocess.run(
            ["git", "update-ref", "refs/tags/v1.1-amended-nowcast", "HEAD"],
            cwd=self.repo,
            check=True,
            capture_output=True,
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tag identity mismatch", result.stdout)

    def test_old_timestamp_never_covers_an_amended_manifest(self):
        path = self.repo / "data/COMMITMENT-MANIFEST.txt"
        path.write_text(path.read_text().replace("85049a018", "19a1f44d1"))
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("preserved commitment/proof bytes changed", result.stdout)

    def refresh_inkind_manifest(self):
        lines = [
            f"{hashlib.sha256((self.repo / 'data/inkind' / name).read_bytes()).hexdigest()}  data/inkind/{name}"
            for name in INKIND_NAMES
        ]
        (self.repo / "data/inkind/SHA256SUMS").write_text("\n".join(lines) + "\n")

    def test_inkind_corruption_fails_before_generators_without_repair(self):
        (self.repo / "data/inkind/ce_inkind_replication_2019_2025.json").write_text(
            "invalid in-kind JSON\n"
        )
        (self.repo / "scripts/build_inkind_tables.py").write_text(
            "from pathlib import Path\nPath('GENERATOR_RAN').write_text('wrong')\n"
        )
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("in-kind input validation", result.stdout)
        self.assertIn("hash of data/inkind/ce_inkind_replication_2019_2025.json", result.stdout)
        self.assertIn("generators were not run", result.stdout)
        self.assertFalse((self.repo / "GENERATOR_RAN").exists())

    def test_inkind_manifest_must_cover_exactly_the_receipts(self):
        (self.repo / "data/inkind/extra.json").write_text("{}\n")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("manifest coverage", result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def reseal_inkind(self, name, receipt):
        """Write an edited receipt and update every hash that records it, so
        only the semantic checks can reject the edit."""
        path = self.repo / "data/inkind" / name
        path.write_text(json.dumps(receipt))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        provenance_path = self.repo / "data/inkind/provenance.json"
        provenance = json.loads(provenance_path.read_text())
        provenance["artifacts"][f"data/inkind/{name}"]["sha256"] = digest
        provenance_path.write_text(json.dumps(provenance))
        self.refresh_inkind_manifest()
        return digest

    def reseal_inkind_replication(self, replication):
        """Reseal an edited replication receipt and repoint the component and
        uncertainty receipts at it."""
        digest = self.reseal_inkind(INKIND_NAMES[1], replication)
        components = json.loads((self.repo / "data/inkind" / INKIND_NAMES[0]).read_text())
        components["inputs"]["replication_receipt"]["sha256"] = digest
        components_digest = self.reseal_inkind(INKIND_NAMES[0], components)
        uncertainty = self.inkind_uncertainty()
        uncertainty["inputs"]["replication_receipt"]["sha256"] = digest
        uncertainty["inputs"]["components_receipt"]["sha256"] = components_digest
        self.reseal_inkind(INKIND_NAMES[2], uncertainty)

    def reseal_and_repin_components(self, edit):
        """Edit the components receipt, reseal it and the uncertainty receipt
        that records it, and pin both new digests in the copy's
        inkind_inputs.py, so only the drift checks can reject the edit."""
        inkind = self.repo / "data/inkind"
        pins = self.repo / "scripts/inkind_inputs.py"
        names = (INKIND_NAMES[0], INKIND_NAMES[2])
        before = {name: hashlib.sha256((inkind / name).read_bytes()).hexdigest() for name in names}
        components = json.loads((inkind / INKIND_NAMES[0]).read_text())
        edit(components)
        digest = self.reseal_inkind(INKIND_NAMES[0], components)
        uncertainty = self.inkind_uncertainty()
        uncertainty["inputs"]["components_receipt"]["sha256"] = digest
        self.reseal_inkind(INKIND_NAMES[2], uncertainty)
        text = pins.read_text()
        for name in names:
            self.assertEqual(text.count(before[name]), 1, f"{name} digest not pinned once")
            text = text.replace(before[name], hashlib.sha256((inkind / name).read_bytes()).hexdigest())
        pins.write_text(text)

    def reseal_and_repin_receipts(self, edit):
        """Edit any of the three receipts, reseal each in turn with the
        digests of the receipts it records, copy their code fingerprints into
        the provenance record, and pin all three new digests in the copy's
        inkind_inputs.py, so only the drift checks can reject the edit. The
        rent sensitivity receipt records the imputation receipt's digest, so
        its pin fails too."""
        inkind = self.repo / "data/inkind"
        pins = self.repo / "scripts/inkind_inputs.py"
        names = INKIND_NAMES[:3]
        before = {name: hashlib.sha256((inkind / name).read_bytes()).hexdigest() for name in names}
        receipts = {name: json.loads((inkind / name).read_text()) for name in names}
        edit(receipts)
        components, replication, uncertainty = (receipts[name] for name in names)
        replication_digest = self.reseal_inkind(INKIND_NAMES[1], replication)
        components["inputs"]["replication_receipt"]["sha256"] = replication_digest
        components_digest = self.reseal_inkind(INKIND_NAMES[0], components)
        uncertainty["inputs"]["replication_receipt"]["sha256"] = replication_digest
        uncertainty["inputs"]["components_receipt"]["sha256"] = components_digest
        self.reseal_inkind(INKIND_NAMES[2], uncertainty)
        provenance_path = inkind / "provenance.json"
        provenance = json.loads(provenance_path.read_text())
        for name in names:
            provenance["artifacts"][f"data/inkind/{name}"]["code_sha256"] = receipts[name]["code_sha256"]
        provenance_path.write_text(json.dumps(provenance))
        self.refresh_inkind_manifest()
        text = pins.read_text()
        for name in names:
            self.assertEqual(text.count(before[name]), 1, f"{name} digest not pinned once")
            text = text.replace(before[name], hashlib.sha256((inkind / name).read_bytes()).hexdigest())
        pins.write_text(text)

    def restore_inkind(self):
        """Put the copy's receipts, provenance, manifest and pins back to the
        checkout's, between subtests that reseal them."""
        for name in (*INKIND_NAMES, "SHA256SUMS"):
            shutil.copyfile(REPO / "data/inkind" / name, self.repo / "data/inkind" / name)
        shutil.copyfile(REPO / "scripts/inkind_inputs.py", self.repo / "scripts/inkind_inputs.py")

    def inkind_uncertainty(self):
        return json.loads((self.repo / "data/inkind" / INKIND_NAMES[2]).read_text())

    def assert_resealed_uncertainty_fails(self, edit, expected):
        """Edit the uncertainty receipt, update every hash that records it,
        and expect the semantic check named ``expected`` to reject it."""
        uncertainty = self.inkind_uncertainty()
        edit(uncertainty)
        self.reseal_inkind(INKIND_NAMES[2], uncertainty)
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(expected, result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def test_resealed_uncertainty_receipt_must_match_its_replicates(self):
        def move_one_replicate(uncertainty):
            uncertainty["runs"]["package"]["years"]["2025"]["replicates"]["with_in_kind"]["renter"][0][7] += 40

        self.assert_resealed_uncertainty_fails(
            move_one_replicate, "within variance level with benefits package 2025 renter"
        )

    def test_uncertainty_receipt_must_name_the_recorded_receipts(self):
        def repoint(uncertainty):
            uncertainty["inputs"]["replication_receipt"]["sha256"] = "0" * 64

        self.assert_resealed_uncertainty_fails(
            repoint, "uncertainty receipt derives from the recorded replication receipt"
        )

    def test_uncertainty_receipt_must_start_from_the_replication(self):
        def shift_full_sample(uncertainty):
            uncertainty["runs"]["package"]["years"]["2023"]["replicates"]["without_in_kind"]["renter"][0] += 1

        self.assert_resealed_uncertainty_fails(
            shift_full_sample, "full-sample threshold without benefits package 2023 renter"
        )

    def test_uncertainty_receipt_must_carry_bls_published_standard_errors(self):
        def shift_bls_se(uncertainty):
            uncertainty["runs"]["fcsuti"]["years"]["2024"]["bls"]["standard_errors"]["renter"] += 1

        self.assert_resealed_uncertainty_fails(shift_bls_se, "BLS standard error fcsuti 2024 renter")

    def test_receipts_must_share_code_fingerprints(self):
        def change_fingerprint(uncertainty):
            uncertainty["code_sha256"]["spm_calculator/ce_inkind.py"] = "0" * 64

        uncertainty = self.inkind_uncertainty()
        change_fingerprint(uncertainty)
        self.reseal_inkind(INKIND_NAMES[2], uncertainty)
        provenance_path = self.repo / "data/inkind/provenance.json"
        provenance = json.loads(provenance_path.read_text())
        provenance["artifacts"][f"data/inkind/{INKIND_NAMES[2]}"]["code_sha256"] = uncertainty["code_sha256"]
        provenance_path.write_text(json.dumps(provenance))
        self.refresh_inkind_manifest()
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("spm_calculator/ce_inkind.py differs across receipts", result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def test_uncertainty_receipt_must_read_the_replication_inputs(self):
        def zero_bundle(uncertainty):
            uncertainty["inputs"]["ce_bundles"]["intrvw24.zip"]["sha256"] = "0" * 64

        self.assert_resealed_uncertainty_fails(
            zero_bundle, "uncertainty receipt reads the replication receipt's raw inputs and seed"
        )

    def test_uncertainty_receipt_must_use_the_replication_seed(self):
        def change_seed(uncertainty):
            uncertainty["inputs"]["imputation_seed"] += 1

        self.assert_resealed_uncertainty_fails(
            change_seed, "uncertainty receipt reads the replication receipt's raw inputs and seed"
        )

    def test_resealed_and_repinned_components_reach_the_drift_checks(self):
        """A resealed, repinned components receipt with unchanged content passes."""
        self.reseal_and_repin_components(lambda components: None)
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def perturb_inkind_figures(self, edit):
        """Append to the copy's inkind_inputs.py a wrapper that runs
        ``edit``, simple statements one per line that change ``figures``, on
        each result of inkind_figures. The guard and the table generators
        both import it, so a perturbed figure that a table prints moves that
        table too."""
        path = self.repo / "scripts/inkind_inputs.py"
        body = "".join(f"    {line.strip()}\n" for line in edit.strip().splitlines())
        path.write_text(
            path.read_text()
            + "\n\n_unperturbed_inkind_figures = inkind_figures\n\n\n"
            + "def inkind_figures(inputs):\n"
            + "    figures = _unperturbed_inkind_figures(inputs)\n"
            + body
            + "    return figures\n"
        )

    def test_each_inkind_data_check_fails_alone(self):
        """Each "in-kind data:" check fails on an edit that reaches it, and
        nothing else fails but the table drift the edit implies. Two checks
        read a receipt directly, so a resealed and repinned receipt edit
        reaches them. One compares the record of BLS's 2025 CPI-U growth in
        inkind_inputs.py with data/bls_2025_thresholds.json, which
        data/SHA256SUMS and its timestamp seal, so the edit changes the
        record. The other six test figures that inkind_figures derives from
        BLS's band means and the receipts' thresholds. load_inkind ties those
        to each other and to BLS's published thresholds within $0.00001, and
        parts of the checks are identities, so no receipt edit that it
        accepts reaches them; the edit changes the figures inkind_figures
        returns instead."""

        def drop_contributions_from_the_internet_limitation(components):
            limitations = components["limitations"]
            matches = [i for i, text in enumerate(limitations) if text.startswith("We count home internet")]
            self.assertEqual(len(matches), 1, limitations)
            edited = limitations[matches[0]].replace(
                "no in-kind total, share or contribution includes it", "no in-kind total or share includes it"
            )
            self.assertNotEqual(edited, limitations[matches[0]])
            limitations[matches[0]] = edited

        def move_the_2022_renter_threshold(components):
            # Well within load_inkind's tolerances, but no longer the
            # corrected threshold BLS reissued in July 2026.
            year = components["bls"]["years"]["2022"]
            year["published_thresholds"]["renter"] += 1e-6
            # Keep the BLS share reconstruction residual consistent.
            year["checks"]["threshold_error_dollars"]["renter"] -= 1e-6

        def misrecord_bls_page_growth():
            path = self.repo / "scripts/inkind_inputs.py"
            record = "BLS_2025_CPI_U_GROWTH = (2.699, 2.631)"
            text = path.read_text()
            self.assertEqual(text.count(record), 1, "BLS page growth not recorded once")
            # Still within 1e-5 of BLS's two index values, but not the page's
            # 2.699 percent that data/bls_2025_thresholds.json records.
            path.write_text(text.replace(record, "BLS_2025_CPI_U_GROWTH = (2.6991, 2.631)"))

        cases = (
            (
                "three-part accounting of BLS's growth beyond CPI-U",
                lambda: self.perturb_inkind_figures('figures["accounting"]["renter"]["out_of_pocket"] += 1e-6'),
                (),
            ),
            (
                "home internet counts with out-of-pocket spending in the accounting",
                lambda: self.reseal_and_repin_components(drop_contributions_from_the_internet_limitation),
                (),
            ),
            (
                # The index's lead takes all of the benefits' growth beyond
                # CPI-U; the shares still sum to 100.
                "accounting with the index's lead on the benefits' terms",
                lambda: self.perturb_inkind_figures(
                    """
                    shares = figures["accounting"]["renter"]["index_on_benefits_shares"]
                    shares["prices"] += shares["benefits"]
                    shares["benefits"] = 0.0
                    """
                ),
                (),
            ),
            (
                "accounting with the Other share kept separate",
                lambda: self.perturb_inkind_figures(
                    'figures["accounting_other_separate"]["renter"]["excess"] += 1e-6'
                ),
                (),
            ),
            (
                # The renters' index share with the Other share kept separate
                # rounds to 34 rather than 33; inkind_accounting.md prints it.
                "both accountings round the index's share alike",
                lambda: self.perturb_inkind_figures(
                    'figures["accounting_other_separate"]["renter"]["shares"]["prices"] += 0.2'
                ),
                ("generated output drifted: paper/tables/inkind_accounting.md",),
            ),
            (
                "growth split from BLS's July 2026 reissue",
                lambda: self.reseal_and_repin_components(move_the_2022_renter_threshold),
                (),
            ),
            ("CPI-U vintage on BLS's 2025 page", misrecord_bls_page_growth, ()),
            (
                # Removing the imputed terms no longer narrows the renters'
                # shortfall.
                "renter shortfall with imputed terms removed",
                lambda: self.perturb_inkind_figures(
                    """
                    growth = figures["runs"]["package"]["growth"]["renter"]
                    growth["less_bls_without_imputed_terms"] = growth["less_bls"]
                    """
                ),
                (),
            ),
            (
                # Rental assistance takes all of the imputed points.
                "BLS 2024-2025 renter growth without its imputed terms",
                lambda: self.perturb_inkind_figures(
                    """
                    recent = figures["bls_2024_2025"]["renter"]
                    recent["rental_assistance_points"] = recent["imputed_points"]
                    """
                ),
                (),
            ),
        )
        for label, edit, drift in cases:
            with self.subTest(check=label):
                self.restore_inkind()
                edit()
                result = self.run_guard()
                self.assertNotIn("Traceback", result.stderr, result.stderr)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("generators were not run", result.stdout)
                self.assertEqual(
                    sorted(failure_lines(result.stdout)),
                    sorted([f"in-kind data: {label}", *drift]),
                    result.stdout,
                )
        self.restore_inkind()

    def test_resealed_and_repinned_receipts_reach_the_drift_checks(self):
        """All three receipts resealed and
        repinned with unchanged content fail no pin but the rent sensitivity
        receipt's, which records the imputation receipt's digest."""
        self.reseal_and_repin_receipts(lambda receipts: None)
        result = self.run_guard()
        self.assertNotIn("generators were not run", result.stdout)
        # A guard that crashes prints no failures at all, so require its verdict.
        self.assertNotIn("Traceback", result.stderr, result.stderr)
        self.assertTrue(
            "PAPER DRIFT CHECK FAILED:" in result.stdout or result.returncode == 0,
            result.stdout + result.stderr,
        )
        failures = {line for line in result.stdout.splitlines() if line.startswith("  - ")}
        self.assertLessEqual(
            failures,
            {"  - in-kind prose: rent sensitivity receipt matches its pin, its script and the imputation receipt"},
            result.stdout + result.stderr,
        )

    def test_reflected_replicates_fail_only_the_pinned_digest(self):
        """A resealed receipt whose 2019 replicates mirror the committed ones
        passes every consistency check; the digest pinned outside data/inkind
        rejects it, and no generator runs."""
        uncertainty = self.inkind_uncertainty()
        reflect_replicates(uncertainty, "2019")
        self.reseal_inkind(INKIND_NAMES[2], uncertainty)
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"{INKIND_NAMES[2]} matches the SHA-256 pinned in inkind_inputs.py", result.stdout)
        self.assertEqual(result.stdout.count("in-kind input validation"), 1, result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def test_provenance_must_name_the_pinned_calculator_commit(self):
        provenance_path = self.repo / "data/inkind/provenance.json"
        provenance = json.loads(provenance_path.read_text())
        provenance["artifacts"][f"data/inkind/{INKIND_NAMES[2]}"]["calculator_commit"] = "1" * 40
        provenance_path.write_text(json.dumps(provenance))
        self.refresh_inkind_manifest()
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            f"{INKIND_NAMES[2]} comes from the calculator commit pinned in inkind_inputs.py", result.stdout
        )
        self.assertIn("generators were not run", result.stdout)

    def test_readme_counts_the_receipts_and_names_their_commits(self):
        readme = self.repo / "README.md"
        original = readme.read_text()
        commit = INKIND_COMMITS[INKIND_NAMES[2]]
        cases = (
            ("receipt count", "uses three receipts", "uses two receipts"),
            ("commit", f"`{commit}`", f"`{commit[:7]}`"),
            ("tag", "uses three receipts", "uses three receipts at inkind-receipts-abcdef0"),
            ("directory", "tree/master/data/inkind", "tree/tag/data/inkind"),
            *(
                (name, f"blob/{revision}/spm_calculator/data/current/{name}", f"blob/main/spm_calculator/data/current/{name}")
                for name, revision in INKIND_COMMITS.items()
            ),
        )
        for name, old, new in cases:
            with self.subTest(name=name):
                self.assertEqual(original.count(old), 1, f"ambiguous README edit: {old!r}")
                readme.write_text(original.replace(old, new))
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(
                    "in-kind prose: README counts the receipts and links their commits", result.stdout
                )
        readme.write_text(original)

    def test_readme_claims_no_more_than_the_pre_render_checks_do(self):
        readme = self.repo / "README.md"
        original = readme.read_text()
        old = "recomputes each\nthreshold gap"
        self.assertEqual(original.count(old), 1, f"ambiguous README edit: {old!r}")
        readme.write_text(original.replace(old, "recomputes every\nin-kind estimate"))
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("in-kind prose: README describes the pre-render checks", result.stdout)
        readme.write_text(original)

    def test_bibliography_cites_the_recorded_calculator_commits(self):
        bib = self.repo / "bibliography/references.bib"
        original = bib.read_text()
        # ReceiptCommitTests names the receipts that share a commit. A swap of
        # two equal commits changes nothing, so the cases edit one entry at a
        # time.
        components, replication, uncertainty = (INKIND_COMMITS[name] for name in INKIND_NAMES[:3])
        one_commit = replication == components
        stale_components = "8f632e31b4e48bbc735161d24665a8182dc0d9d6"
        stale_uncertainty = "a581c113dd4319fc0f6f9ebd6db5c3697f4a94fa"
        stale_replication = "4778dfab2d109515b6a14e63da63011dd7feb884"
        # The note's two forms: one commit for the imputation and the comparison,
        # or one for each. The entry must hold the form the commits call for.
        shared = f"Imputation and comparison with BLS components at commit {components}"
        split = f"Imputation at commit {replication}; comparison with BLS components at commit {components}"
        note, other_note = (shared, split) if one_commit else (split, shared)
        code = original.index("@misc{spmcalculator2026code")
        code = (code, original.index("\n}\n", code) + 3)
        inkind = original.index("@misc{spmcalculator2026inkind")
        inkind = (inkind, original.index("\n}\n", inkind) + 3)
        se = original.index("@misc{spmcalculator2026se")
        se = (se, original.index("\n}\n", se) + 3)
        wic = original.index("@misc{spmcalculator2026wictable")
        wic = (wic, original.index("\n}\n", wic) + 3)

        def in_entry(entry, old, new):
            start, end = entry
            return original[:start] + original[start:end].replace(old, new) + original[end:]

        cases = (
            ("stale calculator code commit", in_entry(code, f"Commit {components}", f"Commit {stale_components}")),
            ("stale calculator code link", in_entry(code, f"tree/{components}", "tree/main")),
            ("stale components commit", in_entry(inkind, components, stale_components)),
            ("stale standard-error commit", in_entry(se, uncertainty, stale_uncertainty)),
            ("stale components link", in_entry(inkind, f"blob/{components}/", f"blob/{stale_components}/")),
            ("stale standard-error link", in_entry(se, f"blob/{uncertainty}/", f"blob/{stale_uncertainty}/")),
            ("stale WIC table commit", in_entry(wic, f"commit {replication},", f"commit {stale_replication},")),
            ("stale WIC table link", in_entry(wic, f"blob/{replication}/", f"blob/{stale_replication}/")),
            ("WIC table link to the main branch", in_entry(wic, f"blob/{replication}/", "blob/main/")),
            (
                "note names the imputation's old commit",
                original.replace(
                    note,
                    f"Imputation at commit {stale_replication}; comparison with BLS components at commit {components}",
                ),
            ),
            ("note in the other form", original.replace(note, other_note)),
            (
                "in-kind link to a fork",
                in_entry(
                    inkind,
                    "https://github.com/PolicyEngine/spm-calculator/blob/",
                    "https://github.com/MaxGhenis/spm-calculator/blob/",
                ),
            ),
        )
        self.assertEqual(original.count(note), 1)
        # The entry names the components commit in its note and its link, and
        # the imputation's in its note alone when that one differs.
        self.assertEqual(original[inkind[0] : inkind[1]].count(components), 2)
        self.assertEqual(original[inkind[0] : inkind[1]].count(replication), 2 if one_commit else 1)
        self.assertEqual(original[se[0] : se[1]].count(uncertainty), 2)
        self.assertEqual(original[wic[0] : wic[1]].count(replication), 2)
        for name, edited in cases:
            with self.subTest(name=name):
                self.assertNotEqual(edited, original)
                bib.write_text(edited)
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("in-kind prose: bibliography cites the recorded calculator commits", result.stdout)
        bib.write_text(original)

    def inkind_replication(self):
        return json.loads((self.repo / "data/inkind" / INKIND_NAMES[1]).read_text())

    def test_resealed_inkind_receipts_must_agree_with_their_sources(self):
        replication = self.inkind_replication()
        replication["results"]["2025"]["without_home_internet"]["renter"] += 1
        with self.subTest(stage="component receipt still names the old replication"):
            self.reseal_inkind(INKIND_NAMES[1], replication)
            result = self.run_guard()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("component receipt derives from the recorded replication receipt", result.stdout)
            self.assertIn("generators were not run", result.stdout)
        with self.subTest(stage="both receipts resealed"):
            self.reseal_inkind_replication(replication)
            result = self.run_guard()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("out-of-pocket threshold 2025 renter", result.stdout)
            self.assertIn("generators were not run", result.stdout)

    def test_internally_consistent_inkind_edit_fails_the_cross_receipt_check(self):
        """Shift one threshold with its implicates, lift and stage effect, so
        the replication receipt agrees with itself; the component receipt
        still disagrees."""
        replication = self.inkind_replication()
        record = replication["results"]["2025"]
        for draw in record["with_in_kind_by_implicate"]:
            draw["renter"] += 5
        record["with_in_kind"]["renter"] += 5
        record["in_kind_lift_percent"]["renter"] = 100 * (
            record["with_in_kind"]["renter"] / record["without_in_kind"]["renter"] - 1
        )
        record["stage_effects"]["in_kind_dollars"]["renter"] += 5
        record["stage_effects"]["in_kind_percent"]["renter"] = record["in_kind_lift_percent"]["renter"]
        self.reseal_inkind_replication(replication)
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("package run with 2025 renter", result.stdout)
        self.assertNotIn("implicate mean", result.stdout)
        self.assertNotIn("in-kind lift 2025", result.stdout)
        self.assertNotIn("in-kind stage 2025", result.stdout)
        self.assertIn("generators were not run", result.stdout)

    def test_archived_inkind_table_drift_is_detected_without_repair(self):
        table = self.repo / "paper/tables/inkind_growth.md"
        table.write_text(table.read_text() + "| unreviewed | row | row | row |\n")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("generated output drifted: paper/tables/inkind_growth.md", result.stdout)

    def test_article_tables_must_be_included(self):
        article = self.repo / "paper/index.qmd"
        expected = {
            "current_release.md", "documented.md", "main_levels.md", "definitions_comparison.md",
            "alternatives.md", "gap_terms.md", "path.md", "standard_errors.md",
        }
        pattern = r"\{\{< include tables/(\w+\.md) >\}\}"
        original = article.read_text()
        self.assertCountEqual(re.findall(pattern, original), expected)
        article.write_text(re.sub(pattern, "", original))
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        missing = next(line for line in failure_lines(result.stdout) if line.startswith("article tables never included: "))
        self.assertEqual(ast.literal_eval(missing.split(": ", 1)[1]), expected)

    def mutate_article(self, where, pattern, replacement, once=False):
        """Apply one regex edit inside a named slice of the paper. With
        once=True the pattern must match exactly once in that slice."""
        article = self.repo / "paper/index.qmd"
        text = article.read_text()
        start, end = self.article_bounds(text)[where]
        if once:
            matches = len(re.findall(pattern, text[start:end], flags=re.S))
            self.assertEqual(matches, 1, f"fixture pattern must match once, found {matches}: {pattern}")
        body, count = re.subn(pattern, replacement, text[start:end], count=1, flags=re.S)
        self.assertEqual(count, 1, f"fixture pattern missing: {pattern}")
        # A replacement that restates the matched text tests nothing.
        self.assertNotEqual(body, text[start:end], f"fixture replacement changes nothing: {pattern}")
        article.write_text(text[:start] + body + text[end:])

    @staticmethod
    def article_bounds(text):
        """Each named slice's start and end offsets in the paper. A slice
        looks for its headings only when a caller reads it, so an edit that
        renames or drops one heading leaves the slices other headings bound
        readable."""
        return LazySlices(
            {
                "release": lambda: (text.index(RELEASE_HEADING), text.index(METHOD_HEADING)),
                "abstract": lambda: PAPER_TEXT.block_scalar_span(text, "abstract") or (0, 0),
            }
        )

    def edit_article(self, edits, host=None, decoy=None):
        """Apply exact single-occurrence prose edits, optionally restating the
        original figure under another heading. A call may add only the decoy,
        so the check that the fixture changed the article runs after both."""
        path = self.repo / "paper/index.qmd"
        prose = original = path.read_text()
        for old, new in edits:
            self.assertEqual(prose.count(old), 1, f"ambiguous fixture edit: {old!r}")
            prose = prose.replace(old, new)
        if host is not None:
            self.assertEqual(prose.count(host), 1, f"ambiguous fixture host: {host!r}")
            prose = prose.replace(host, f"{host}\n{decoy}\n")
        self.assertNotEqual(prose, original, f"fixture edits change nothing: {edits!r}")
        path.write_text(prose)

    def run_section_mutation(self, where, pattern, replacement, decoy=None):
        """Drift a figure in one section and run the guard. With a decoy, the
        original wording also sits under the discussion heading, just before
        the section's start heading and just after its end heading's line."""
        self.install_article()
        self.mutate_article(where, pattern, replacement, once=True)
        if decoy is not None:
            self.edit_article((), DISCUSSION_HEADING, decoy)
            article = self.repo / "paper/index.qmd"
            text = article.read_text()
            start, end = self.article_bounds(text)[where]
            if end < len(text):
                line_end = text.index("\n", end) + 1
                text = f"{text[:line_end]}\n{decoy}\n{text[line_end:]}"
            article.write_text(f"{text[:start]}{decoy}\n\n{text[start:]}")
        return self.run_guard()

    def assert_abstract_unread(self, result, reason):
        """The guard failed every tie that reads the abstract, and its
        inventory, and said once that it cannot read the abstract, with a
        reason that holds `reason`."""
        self.assertNotEqual(result.returncode, 0)
        lines = failure_lines(result.stdout)
        unread = [line for line in lines if line.startswith(ABSTRACT_UNREAD)]
        self.assertEqual(len(unread), 1, lines)
        self.assertIn(reason, unread[0])
        ties = [line for line in lines if line.startswith("abstract figure ")]
        self.assertCountEqual(
            [line.split(" in ", 1)[0] for line in ties],
            [f"abstract figure {value}" for value in ("2019–2025", "2021", "2023", "five", "21", "2.14", "1.44", "0.80")],
        )
        self.assertEqual([line for line in lines if line not in unread + ties], [ABSTRACT_INVENTORY])

    def test_abstract_number_check_counts_each_number(self):
        """Extra tokens count even when repeated, oddly punctuated or unspaced."""
        years = "2022–2025"
        kept_marks = sorted(m for m in PAPER_TEXT.PROSE_MARKS - set("(),.;:") if not m.isspace())
        marked_years = [f"{years}{mark}" for mark in kept_marks]
        for extra, expected in (
            (".85 2,31 2. 31 10,000", ["85", "2,31", "2", "31", "10,000"]),
            ("(3.5): 3.5, 4 4 4", ["3.5", "3.5", "4", "4", "4"]),
            ("2024 2025's", ["2024", "2025's"]),
            ("2019–2025 2.14 +1.44 −2.14 0.80 21", ["2019–2025", "2.14", "+1.44", "−2.14", "0.80", "21"]),
            (" ".join(marked_years), marked_years),
        ):
            with self.subTest(extra=extra):
                self.install_article()
                self.mutate_article("abstract", r"\A", f"  {extra}\n")
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(failure_lines(result.stdout), [ABSTRACT_INVENTORY])
                self.assertIn(
                    f"    the abstract states {sorted(expected)} beyond the lists and lacks []",
                    result.stdout.splitlines(),
                )
        self.install_article()

    def test_abstract_inventory_ignores_numbers_outside_the_block(self):
        """A metadata field, trailing comment and preamble are outside the abstract."""
        self.edit_article((
            ("abstract: |\n", 'keywords: "2025"\nabstract: |\n'),
            (INTRO_HEADING, "Other text 2025.\n\n" + INTRO_HEADING),
        ))
        article = self.repo / "paper/index.qmd"
        text = article.read_text()
        _, end = PAPER_TEXT.block_scalar_span(text, "abstract")
        article.write_text(text[:end] + " # 2025\n" + text[end:])
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.mutate_article("abstract", r"\A", "  2025\n")
        self.assertEqual(failure_lines(self.run_guard().stdout), [ABSTRACT_INVENTORY])
        self.install_article()

    def test_abstract_block_fails_closed_unless_one_key_sets_the_abstract(self):
        """A folded, repeated, nested, hidden or relocated `abstract: |` key, a
        metadata block in the body or in a grid table's cell, or a carriage
        return without a line feed empties the abstract slice. Every tie that
        reads the abstract fails, instead of reading text that the paper may
        not render as its abstract, and the guard says why."""
        prose = (self.repo / "paper/index.qmd").read_text()
        span = PAPER_TEXT.block_scalar_span(prose, "abstract")
        self.assertIsNotNone(span, "fixture has no abstract block")
        block = prose[span[0] : span[1]]
        key = "abstract: |\n"
        other = "other than on a top-level abstract: | line"
        unread = "is YAML the guard does not read"
        lone = "holds a carriage return without a line feed"
        cases = (
            ("folded abstract", ((key, "abstract: >\n"),), other),
            ("key line with a comment", ((key, "abstract: | # summary\n"),), other),
            ("repeated abstract key", ((block, block + key + block),), "the front matter sets abstract on lines"),
            (
                "abstract key only in the body",
                ((key, "summary: |\n"), (INTRO_HEADING, f"{key}{block}\n{INTRO_HEADING}")),
                "the front matter has no top-level abstract: | line",
            ),
            ("quoted abstract key repeated", ((block, f'{block}"abstract": |\n{block}'),), unread),
            (
                "body metadata block sets the abstract",
                ((DISCUSSION_HEADING, f"---\n{key}{block}---\n\n{DISCUSSION_HEADING}"),),
                "in the body, could set abstract",
            ),
            (
                "format-level abstract",
                (("    toc: true\n", "    toc: true\n    abstract: |\n      A copy for the web.\n"),),
                other,
            ),
            (
                "explicit key with a comment in a body block",
                ((DISCUSSION_HEADING, f"---\n? abstract # set here\n: |\n  A copy.\n---\n\n{DISCUSSION_HEADING}"),),
                "in the body, could set abstract",
            ),
            (
                "escaped key in a body block",
                ((DISCUSSION_HEADING, f'---\n"\\x61bstract": A copy.\n---\n\n{DISCUSSION_HEADING}'),),
                "could open a metadata block",
            ),
            (
                "grid table holding a metadata block",
                (
                    (
                        DISCUSSION_HEADING,
                        "+-------------------+\n| ---               |\n| abstract: A copy. |\n"
                        f"| ---               |\n+-------------------+\n\n{DISCUSSION_HEADING}",
                    ),
                ),
                "grid table's border",
            ),
            ("lone carriage return in the front matter", ((key, "toc-title: Contents\r" + key),), lone),
            (
                "lone carriage return before a body metadata block",
                ((DISCUSSION_HEADING, f"Text.\r\r---\rabstract: A copy.\r---\r\r{DISCUSSION_HEADING}"),),
                lone,
            ),
            (
                "tagged format-level abstract",
                (("    toc: true\n", "    toc: true\n    !!str abstract: A copy for the web.\n"),),
                unread,
            ),
            (
                "anchored format-level abstract after an apostrophe",
                (("    toc: true\n", "    toc: true\n    subtitle: Rents in the '90s\n    &k abstract: A copy.\n"),),
                unread,
            ),
            (
                "quote left open over the key line",
                (("    toc: true\n", "    toc: true\n    pagetitle: 'Thresholds\n"),),
                unread,
            ),
            (
                "comment glued to a format-level abstract",
                (("    toc: true\n", "    toc: true\n    <!-- -->abstract: A copy for the web.\n"),),
                "holds an HTML comment or a code fence",
            ),
        )
        for name, edits, reason in cases:
            with self.subTest(case=name):
                self.install_article()
                self.edit_article(edits)
                self.assert_abstract_unread(self.run_guard(), reason)
        self.install_article()

    def test_abstract_markup_fails_the_inventory(self):
        """Quarto renders emphasis, an HTML comment, a code fence, a
        shortcode, raw content, TeX, an entity, a div, a list, a heading's
        underline or a definition in the abstract as other text or none, so
        each fails the inventory, and the guard names the first character
        outside plain prose or the line that opens the other block."""
        decoy = "Public files."
        for name, line, reason in (
            ("emphasis", f"*{decoy}*", "holds '*'"),
            ("underscore emphasis", f"_{decoy}_", "holds '_'"),
            ("HTML comment", f"<!-- {decoy} -->", "holds '<'"),
            ("code fence", f"```\n{decoy}\n```", "holds '`'"),
            ("shortcode", "{{< meta title >}}", "holds '{'"),
            ("raw content", "`\\newpage`{=latex}", "holds '`'"),
            ("TeX command", f"\\phantom{{{decoy}}}", "holds '\\\\'"),
            ("TeX conditional", f"\\iffalse\n{decoy}\n\\fi", "holds '\\\\'"),
            ("HTML entity", "&minus;1.62 points", "holds '&'"),
            ("div", f"::: hidden\n{decoy}\n:::", "holds ':::'"),
            ("list", f"\n- {decoy}", "opens a paragraph with '-'"),
            ("heading underline", "---", "holds only hyphens or plus signs"),
            ("definition", f": {decoy}", "opens with ':'"),
        ):
            with self.subTest(case=name):
                self.install_article()
                path = self.repo / "paper/index.qmd"
                prose = path.read_text()
                span = PAPER_TEXT.block_scalar_span(prose, "abstract")
                self.assertIsNotNone(span, "fixture has no abstract block")
                indent = re.search(r"^( +)\S", prose[span[0] : span[1]], re.M).group(1)
                lines = "".join(f"{indent}{part}\n" for part in line.split("\n"))
                path.write_text(prose[: span[1]] + lines + prose[span[1] :])
                self.assert_abstract_unread(self.run_guard(), reason)
        self.install_article()

    def test_abstract_comes_only_from_the_paper(self):
        """Quarto merges project and directory metadata into the paper's, so
        an abstract or a metadata-files list in any of those files, or a
        metadata-files list in the paper, fails the guard, while the paper's
        own abstract still passes every tie."""
        label = "only paper/index.qmd may set the abstract or name metadata files"
        cases = (
            ("project file", "_quarto.yml", "abstract: A copy.\n"),
            ("project format", "_quarto.yml", "format:\n  html:\n    abstract: A copy.\n"),
            ("project profile", "_quarto-web.yml", "abstract: A copy.\n"),
            ("local project file", "_quarto.yml.local", "abstract: A copy.\n"),
            ("paper folder metadata", "paper/_metadata.yml", "abstract: A copy.\n"),
            ("root metadata", "_metadata.yml", "format: {pdf: {abstract: A copy.}}\n"),
            ("project metadata files", "_quarto.yml", "metadata-files: [extra.yml]\n"),
            ("paper metadata files", "paper/index.qmd", "metadata-files:\n  - extra.yml\n"),
        )
        for name, relative, addition in cases:
            with self.subTest(case=name):
                self.install_article()
                path = self.repo / relative
                original = path.read_text() if path.exists() else None
                if relative == "paper/index.qmd":
                    path.write_text(original.replace("abstract: |\n", addition + "abstract: |\n", 1))
                else:
                    path.write_text((original or "") + addition)
                try:
                    result = self.run_guard()
                finally:
                    if original is None:
                        path.unlink()
                    else:
                        path.write_text(original)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(failure_lines(result.stdout), [label])
        self.install_article()
        # An included file's front matter would set the abstract too.
        (self.repo / "paper/notes.qmd").write_text("---\nabstract: |\n  A copy.\n---\n\nNotes.\n")
        for directive in (
            "{{< include notes.qmd >}}",
            '{{< include "notes.qmd" >}}',
            '{{< include "tables/../notes.qmd" >}}',
            "{{< include tables/../notes.qmd >}}",
            "{{< include 'tables/sub/../../notes.qmd' >}}",
        ):
            with self.subTest(case=directive):
                self.install_article()
                article = self.repo / "paper/index.qmd"
                article.write_text(article.read_text() + "\n" + directive + "\n")
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(
                    failure_lines(result.stdout),
                    ["paper/index.qmd may include only the generated tables, as tables/<name>.md"],
                )
        (self.repo / "paper/notes.qmd").unlink()
        self.install_article()

    def test_cited_keys_must_be_in_the_bibliography(self):
        """A citation of a key the bibliography lacks fails alone in each form
        pandoc reads, and so does a cited entry whose key changes. An email
        address, an escaped @ and a cross-reference name no key."""
        label = "paper cites keys the bibliography lacks: {}"
        for citation in (
            "[@nosuchkey2026]",
            "[@blsspmhome; @nosuchkey2026, p. 3]",
            "[-@nosuchkey2026]",
            "@nosuchkey2026",
            "@{nosuchkey2026}",
        ):
            with self.subTest(citation=citation):
                self.install_article()
                self.edit_article((), DISCUSSION_HEADING, f"We cite a source {citation}.")
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(failure_lines(result.stdout), [label.format(["nosuchkey2026"])])
        self.install_article()
        with self.subTest(case="entry renamed"):
            self.edit_article((), DISCUSSION_HEADING, "[@blsspmhome]")
            bib = self.repo / "bibliography/references.bib"
            original = bib.read_text()
            self.assertEqual(original.count("@misc{blsspmhome,"), 1)
            bib.write_text(original.replace("@misc{blsspmhome,", "@misc{blsspmpage,"))
            result = self.run_guard()
            bib.write_text(original)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(label.format(["blsspmhome"]), failure_lines(result.stdout))
        self.install_article()
        with self.subTest(case="no key"):
            decoy = "Write to us@nosuchkey2026.org or \\@nosuchkey2026 about @sec-replication and @tbl-none."
            self.edit_article((), DISCUSSION_HEADING, decoy)
            result = self.run_guard()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.install_article()

    def test_unresolved_markers_fail(self):
        """Each marker a draft leaves where a source, a figure or a sentence
        is missing fails alone, and the failure names it. The same words in
        lower case or inside a longer word don't."""
        for text, marker in (
            ("[NEEDS CITATION: BLS's methods page]", "[NEEDS CITATION: BLS's methods page"),
            ("[NEEDS\nCITATION]", "[NEEDS"),
            ("[NEEDS NUMBER]", "[NEEDS NUMBER"),
            ("TODO: say why.", "TODO"),
            ("_PENDING_", "PENDING"),
            ("@@ percent", "@@"),
        ):
            with self.subTest(text=text):
                self.install_article()
                self.edit_article((), DISCUSSION_HEADING, f"We find that {text}")
                result = self.run_guard()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(failure_lines(result.stdout), [f"paper holds unresolved markers: {[marker]}"])
        self.install_article()
        with self.subTest(case="no marker"):
            self.edit_article((), DISCUSSION_HEADING, "SPENDING data pending, our todo list needs citations.")
            result = self.run_guard()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.install_article()

    def test_section_figures_drift_alone(self):
        """A figure changed in the section that states it fails its tie, even
        where the paper states the same numeral in another section."""
        for name, where, pattern, replacement, labels, _ in SECTION_PROSE_MUTATIONS:
            with self.subTest(name=name):
                result = self.run_section_mutation(where, pattern, replacement)
                self.assertNotEqual(result.returncode, 0)
                for label in labels:
                    self.assertIn(label, failure_lines(result.stdout))
        self.install_article()

    def test_section_pins_reject_a_figure_restated_elsewhere(self):
        """With the original wording restated under the discussion heading
        and on each side of the section's headings, only the ties that read
        the changed section fail."""
        for name, where, pattern, replacement, labels, decoy in SECTION_PROSE_MUTATIONS:
            with self.subTest(name=name):
                result = self.run_section_mutation(where, pattern, replacement, decoy)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(sorted(failure_lines(result.stdout)), sorted(labels))
        self.install_article()

    def test_phrase_miss_report_names_the_missing_phrase(self):
        """Only a missing phrase beside the correct figure adds a note."""
        result = self.run_section_mutation("release", "reference-family", "reference-unit")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PAPER DRIFT CHECK FAILED:", result.stdout)
        self.assertEqual(failure_lines(result.stdout), [RELEASE_TIE])
        lines = result.stdout.splitlines()
        last = max(index for index, line in enumerate(lines) if line.startswith("  - "))
        self.assertEqual(
            lines[last + 1 :],
            [
                "Phrases missing from sections that hold the pin's figure:",
                f"    'published 2025' occurs in the section; {RELEASE_PHRASE!r} doesn't",
            ],
        )
        result = self.run_section_mutation("release", "published 2025", "published 2024")
        self.assertEqual(failure_lines(result.stdout), [RELEASE_TIE])
        self.assertNotIn("Phrases missing", result.stdout)
        self.install_article()

    def test_section_slices_fail_closed_without_unique_markers(self):
        """A missing or repeated heading empties the slice and fails its tie."""
        for heading in (RELEASE_HEADING, METHOD_HEADING):
            for count in (0, 2):
                with self.subTest(heading=heading, count=count):
                    self.install_article()
                    self.edit_article(((heading, "\n".join([heading] * count)),))
                    result = self.run_guard()
                    self.assertNotEqual(result.returncode, 0)
                    failures = failure_lines(result.stdout)
                    self.assertIn(f"paper section heading not unique: {heading!r} occurs {count} times", failures)
                    self.assertIn(RELEASE_TIE, failures)
        self.install_article()

    def run_respaced(self, where, spacing, literal=None):
        """Put `spacing` in place of each space between two words on the
        section's lines that don't start with '#', or only inside each
        whole-token occurrence of the literal, and run the guard."""
        self.install_article()
        article = self.repo / "paper/index.qmd"
        text = article.read_text()
        start, end = self.article_bounds(text)[where]
        if literal is None:
            body = "".join(
                line if line.startswith(("#", ":::")) else re.sub(r"(?<=\S) (?=\S)", spacing, line)
                for line in text[start:end].splitlines(keepends=True)
            )
        else:
            body = re.sub(
                rf"(?<!\w){re.escape(literal)}(?!\w)",
                lambda match: match.group(0).replace(" ", spacing),
                text[start:end],
            )
        self.assertNotEqual(body, text[start:end], f"nothing to respace in {where}: {literal!r}")
        article.write_text(text[:start] + body + text[end:])
        return self.run_guard()

    def test_each_raw_literal_fails_only_its_tie_when_respaced(self):
        """Each spacing in place of the spaces inside one literal fails the
        tie that searches the raw slice for it, and no other tie. A tie that
        maps that spacing back to a space, as normalized() does, passes the
        paper, whatever code hands it that text."""
        for where, literal, label in RAW_LITERALS:
            for spacing in SPACINGS:
                with self.subTest(where=where, literal=literal, spacing=spacing):
                    result = self.run_respaced(where, spacing, literal)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(failure_lines(result.stdout), [label])
        self.install_article()

    def test_every_whitespace_character_fails_every_raw_literal_tie(self):
        """Each spacer, a whitespace character other than a space or a run
        of whitespace, in place of spaces inside raw literals fails the ties
        that read them, on each paper whitespace_papers() lists. If a guard
        maps the spacer back to a space anywhere between the file and a
        tie's match, and the mapping lets the tie pass one of these papers,
        this test fails, whatever route the code takes, so it doesn't depend
        on the source checks' model of the guard. For each nonempty set of a
        tie's spaces, some paper respaces that set and no other space of the
        tie. A mapping of a spacer this test tries therefore gets past the
        test only if the mapping depends on more than that spacer in the
        tie's own spaces. The mapping can depend on other text in the paper,
        whether that text holds a spacer or not, on a mix of spacers or on
        how or where the guard runs. The test always runs the guard with -B
        in a checkout named paper. The test's papers respace most sets of a
        tie's spaces only beside another tie's respaced literal in the same
        section. A mapping of such a set that fires only when no other copy
        of its spacer sits in the section therefore gets past. A mapping of
        a run the test doesn't try gets past too."""
        for name, rows in whitespace_papers():
            hosts = list(dict.fromkeys(where for where, _, _, _ in rows))
            labels = {label for _, _, label, _ in rows}
            for spacer in SPACERS:
                with self.subTest(paper=name, sections=", ".join(hosts), spacer=spacer):
                    self.install_article()
                    article = self.repo / "paper/index.qmd"
                    text = article.read_text()
                    bounds = self.article_bounds(text)
                    for where in sorted(hosts, key=lambda host: bounds[host][0], reverse=True):
                        start, end = bounds[where]
                        spaces = {literal: held for host, literal, _, held in rows if host == where}
                        pattern = "|".join(rf"(?<!\w){re.escape(literal)}(?!\w)" for literal in sorted(spaces, key=len, reverse=True))

                        def respace(match, spaces=spaces, spacer=spacer):
                            first, *words = match.group(0).split(" ")
                            held = spaces[match.group(0)]
                            return first + "".join(
                                (spacer if position in held else " ") + word for position, word in enumerate(words, 1)
                            )

                        body = re.sub(pattern, respace, text[start:end])
                        self.assertNotEqual(body, text[start:end])
                        text = text[:start] + body + text[end:]
                    article.write_text(text)
                    result = self.run_guard()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertLessEqual(labels, set(failure_lines(result.stdout)))
        self.install_article()

    def test_respaced_sections_fail_exactly_the_raw_literal_ties(self):
        """Each spacing in place of every space between two words in a
        section fails exactly the ties RAW_LITERALS lists for the section, so
        the table names every tie that searches the section's raw slice for a
        literal with a space in it."""
        for where in dict.fromkeys(where for where, _, _ in RAW_LITERALS):
            expected = sorted({label for host, _, label in RAW_LITERALS if host == where})
            for spacing in SPACINGS:
                with self.subTest(where=where, spacing=spacing):
                    result = self.run_respaced(where, spacing)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(sorted(failure_lines(result.stdout)), expected)
        self.install_article()

    def test_appended_quarter_pair_fails_even_beside_a_correct_statement(self):
        self.edit_article((), "# Appendix B: standard errors {#sec-standard-errors .unnumbered}\n", "2015Q1 and 2015Q2.")
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(
            failure_lines(result.stdout),
            ["Appendix B names each changed replicate-weight quarter pair exactly once"],
        )

    def test_availability_pins(self):
        for original, replacement, label in (
            ("[@spmcalculator2026code]", "[@spmcalculator2026]", "availability cites the companion calculator"),
            ("component terms sum to each gap", "component terms match BLS", "availability describes the pre-render checks"),
            ("We keep three receipts", "We keep four receipts", "availability names the receipt count"),
            ("`83afa0c`", "`83afa0d`", "availability identifies the rent"),
            ("imputation receipt's 2022", "imputation receipt's 2021", "availability identifies the rent"),
            ("we use the paper repository's", "we use the calculator repository's", "availability identifies the rent"),
            ("The script writes", "The script reads", "availability identifies the rent"),
            ("we check all four tests", "we check all three tests", "availability identifies the rent"),
            ("[@spmcalculator2026]", "[@spmcalculator2026code]", "rolling reproducibility identity"),
            ("78bae15f76152c6076dd909a09f6b63dc2ec8c34", "obsolete", "rolling reproducibility identity"),
            ("3d86d5c4c0423480e6b69b75d222ffa4a7a2639e4094df5ba2504af01be17173", "changed", "rolling reproducibility identity"),
            ("tree/master/data/inkind", "tree/old/data/inkind", "paper links each receipt"),
            *[(f"blob/{commit}/spm_calculator/data/current/{name}", f"blob/main/{name}", "paper links each receipt")
              for name, commit in INKIND_COMMITS.items()],
            *[(f"blob/20bfbe1abcb83b4f9f60fbe54789144321ff62b0/{path}", f"blob/main/{path}", "manuscript links fixed")
              for path in ("data/PROVENANCE.md", "docs/reproducing-experiments.md")],
        ):
            with self.subTest(original=original):
                self.install_article()
                self.edit_article(((original, replacement),))
                self.assertIn(label, self.run_guard().stdout)

    def test_abstract_reads_past_a_byte_order_mark(self):
        """The guard reads the paper as UTF-8 and drops a byte order mark at
        its start, so an editor that adds one leaves every tie passing."""
        self.install_article()
        path = self.repo / "paper/index.qmd"
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.install_article()


INCLUDE_TARGETS = r"\{\{<\s*include\s+(.*?)\s*>\}\}"
METADATA_SCAN = r"metadata-files?"
CITATION_SCAN = r"(?<![^\W_])(?<!\\)@\{?(\w+(?:[:.#$%&+?<>~/-]\w+)*)"
MARKER_SCAN = r"\[NEEDS\b[^]\n]*|(?<![A-Za-z])(?:TODO|PENDING)|@@"
# The calls that may search the whole paper, each with its exact pattern.
PAPER_SCANS = (
    ("check_article_text", "paper"),
    ("re.findall", INCLUDE_TARGETS),
    ("re.search", METADATA_SCAN),
    ("re.findall", CITATION_SCAN),
    ("re.findall", MARKER_SCAN),
)
PAPER_NAMES = ("QMD", "QMD_RAW")


def whole_paper_reads(source):
    """Each place in a guard's source that reads the paper outside a bounded
    slice: a load of QMD or QMD_RAW other than a slicer's default text and the
    guard's scans for include directives, a metadata-files key, citation keys
    and unresolved markers, each in the exact call that PAPER_SCANS lists; a
    slicer call that reads the paper without a literal end heading; and a
    path-like string, one without whitespace, that names a .qmd file outside
    the assignments of QMD and QMD_RAW."""
    tree = ast.parse(source)
    allowed = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in (
            "section_source",
            "section",
            "front_matter_block",
            "front_matter_source",
        ):
            allowed.update(
                id(default)
                for default in node.args.defaults + node.args.kw_defaults
                if isinstance(default, ast.Name) and default.id in PAPER_NAMES
            )
        elif (
            isinstance(node, ast.Call)
            and len(node.args) == 2
            and not node.keywords
            and isinstance(node.args[0], ast.Constant)
            and (ast.unparse(node.func), node.args[0].value) in PAPER_SCANS
        ):
            allowed.add(id(node.args[1]))
        elif isinstance(node, ast.Assign) and [ast.unparse(target) for target in node.targets] in (
            ["QMD"],
            ["QMD_RAW"],
        ):
            allowed.update(id(part) for part in ast.walk(node.value) if isinstance(part, ast.Constant))
    reads = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Name)
            and node.id in PAPER_NAMES
            and isinstance(node.ctx, ast.Load)
            and id(node) not in allowed
        ):
            reads.append(f"line {node.lineno}: {node.id}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in ("section_source", "section")
        ):
            keywords = {keyword.arg: keyword.value for keyword in node.keywords}
            end = node.args[1] if len(node.args) > 1 else keywords.get("end")
            reads_paper = len(node.args) < 3 and "text" not in keywords
            literal_end = isinstance(end, ast.JoinedStr) or (
                isinstance(end, ast.Constant) and isinstance(end.value, str)
            )
            if reads_paper and not literal_end:
                reads.append(f"line {node.lineno}: {ast.unparse(node)}")
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and re.fullmatch(r"\S*\.qmd", node.value)
            and id(node) not in allowed
        ):
            reads.append(f"line {node.lineno}: {node.value!r} names a .qmd file")
    return reads


def guard_function(name, **namespace):
    """One function from the guard's source, defined in ``namespace``
    without running the guard."""
    tree = ast.parse((REPO / "scripts/check_paper.py").read_text())
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    exec(compile(ast.Module([node], []), "check_paper.py", "exec"), {"re": re, **namespace}, namespace)
    return namespace[name]


# Each slicer that returns raw text, and the position of its text argument.
RAW_SLICERS = {"section_source": 2, "front_matter_source": 1}
# Functions the raw-text check relies on, which the guard must define once.
RAW_TEXT_FUNCTIONS = ("stated", "section_source", "front_matter_source", "normalized")
# Ways to bind a name that the check can't follow.
DYNAMIC_BINDERS = ("globals", "vars", "locals", "exec", "eval", "setattr", "__import__")


def raw_slices(tree):
    """The names a guard binds once in all its source, at module level, to a
    section_source() or front_matter_source() call whose text is the paper or
    another such name, alone or as a conditional whose other branch is an
    empty string; and how many times the source binds each name."""
    bindings = {}

    def bind(name):
        bindings[name] = bindings.get(name, 0) + 1

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bind(node.id)
        elif isinstance(node, ast.arg):
            bind(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bind(node.name)
        elif isinstance(node, ast.alias):
            bind((node.asname or node.name).split(".")[0])
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            bind(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bind(node.rest)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                bind(name)
    once = {
        node.targets[0].id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and bindings[node.targets[0].id] == 1
    }
    paper = {name for name in PAPER_NAMES if name in once}
    raw = set()

    def raw_slice(value):
        if isinstance(value, ast.IfExp):
            return raw_slice(value.body) and isinstance(value.orelse, ast.Constant) and value.orelse.value == ""
        if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in RAW_SLICERS):
            return False
        position = RAW_SLICERS[value.func.id]
        if len(value.args) > position + 1 or any(isinstance(arg, ast.Starred) for arg in value.args):
            return False
        texts = value.args[position:]
        for keyword in value.keywords:
            if keyword.arg is None:
                return False
            if keyword.arg == "text":
                texts.append(keyword.value)
        return all(isinstance(each, ast.Name) and each.id in paper | raw for each in texts)

    while True:
        grown = {name for name, value in once.items() if raw_slice(value)}
        if grown == raw:
            break
        raw = grown
    return raw, bindings


def stated_reads_off_raw_text(source):
    """Each stated() call in a guard's source that reads anything but a raw
    slice of the paper, each use of stated() other than a direct call, each
    second binding of stated, section_source, front_matter_source or
    normalized, and each use of globals, vars, locals, exec, eval, setattr,
    __import__ or __dict__. A raw slice is a name the guard binds once in all
    its source, at module level, to a section_source() or
    front_matter_source() call whose text is the paper or another raw slice,
    alone or as a conditional whose other branch is an empty string."""
    tree = ast.parse(source)
    raw, bindings = raw_slices(tree)
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "stated"
    ]
    direct = {id(node.func) for node in calls}
    return [
        f"line {node.lineno}: {ast.unparse(node)}"
        for node in calls
        if not (len(node.args) > 1 and isinstance(node.args[1], ast.Name) and node.args[1].id in raw)
    ] + [
        f"line {node.lineno}: stated used other than in a direct call"
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id == "stated" and isinstance(node.ctx, ast.Load) and id(node) not in direct
    ] + [
        f"{name} bound {bindings[name]} times"
        for name in RAW_TEXT_FUNCTIONS
        if bindings.get(name, 0) > 1
    ] + [
        f"line {node.lineno}: {ast.unparse(node)} can rebind a name out of the check's sight"
        for node in ast.walk(tree)
        if (isinstance(node, ast.Name) and node.id in DYNAMIC_BINDERS)
        or (isinstance(node, ast.Attribute) and node.attr == "__dict__")
    ]


# Each function that may take a raw slice, with the position and the keyword
# that hand it the text.
RAW_TEXT_READERS = {
    "stated": (1, None),
    "has_number": (None, "text"),
    "has_ordered": (None, "text"),
    "pinned_links": (1, "text"),
    "normalized": (0, "text"),
    "section_source": (2, "text"),
    "front_matter_source": (1, "text"),
}
# How the guard finds the repository and reads the paper: as text, and as
# stored.
PAPER_READS = {
    "REPO": "Path(__file__).resolve().parent.parent",
    "QMD": '(REPO / "paper" / "index.qmd").read_text()',
    "QMD_RAW": '(REPO / "paper" / "index.qmd").read_bytes().decode("utf-8-sig")',
}
# The functions whose bodies may call a raw slicer.
SLICER_BODIES = ("section_source", "section", "front_matter_block", "front_matter_source")
# The functions between the file and a raw tie's match, and what they read.
RAW_TEXT_HELPERS = SLICER_BODIES + ("bounded", "has_number", "has_ordered", "normalized", "stated", "pinned_links")
ONCE_BOUND = RAW_TEXT_HELPERS + PAPER_NAMES + ("REPO", "re", "Path", "failures", "phrase_misses")
# The one attribute the guard may set.
ATTRIBUTE_WRITES = ("sys.dont_write_bytecode",)


def raw_text_detours(source):
    """Each place in a guard's source where text could change between the
    paper and a tie that reads a raw slice: a read of the paper other than
    PAPER_READS; a raw slicer called outside SLICER_BODIES other than to bind
    a raw slice; a raw slice read other than as the text RAW_TEXT_READERS
    names; a string or attribute that names a raw slice, or any use of
    sys.modules, which can reach a slice by name; a second binding of a name
    in ONCE_BOUND, or any binding of a builtin's name; a write to or deletion
    of an attribute other than ATTRIBUTE_WRITES, which can patch a module or
    class the helpers use; any attribute whose name starts with an
    underscore; and any use of the names in DYNAMIC_BINDERS or delattr."""
    tree = ast.parse(source)
    raw, bindings = raw_slices(tree)
    parent = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    reads = {name: [] for name in PAPER_READS}
    binds = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            reads.get(name, []).append(node.value)
            if name in raw:
                binds.update({id(node.value), id(getattr(node.value, "body", node.value))})
    detours = [
        f"{name} read other than as {PAPER_READS[name]}"
        for name, values in reads.items()
        if [ast.dump(value) for value in values] != [ast.dump(ast.parse(PAPER_READS[name], mode="eval").body)]
    ] + [
        f"{name} bound {count} times"
        for name, count in bindings.items()
        if (name in ONCE_BOUND and count > 1) or name in dir(builtins)
    ]
    slicer_bodies = {
        id(part)
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name in SLICER_BODIES
        for part in ast.walk(node)
    }

    def reads_raw_text(name, above):
        if isinstance(above, ast.keyword):
            call, place = parent[id(above)], above.arg
            slot = 1
        elif isinstance(above, ast.Call) and name in above.args:
            call, place = above, above.args.index(name)
            slot = 0
        else:
            return False
        return isinstance(call.func, ast.Name) and RAW_TEXT_READERS.get(call.func.id, (None, None))[slot] == place

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in raw and isinstance(node.ctx, ast.Load):
            above = parent[id(node)]
            if not reads_raw_text(node, above):
                detours.append(f"line {node.lineno}: {node.id} in {ast.unparse(above)}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in RAW_SLICERS
            and id(node) not in binds | slicer_bodies
        ):
            detours.append(f"line {node.lineno}: {ast.unparse(node)} binds no raw slice")
        elif isinstance(node, ast.Constant) and node.value in raw:
            detours.append(f"line {node.lineno}: {node.value!r} names a raw slice")
        elif isinstance(node, ast.Attribute) and (
            node.attr in raw
            or node.attr == "modules"
            or node.attr.startswith("_")
            or (isinstance(node.ctx, (ast.Store, ast.Del)) and ast.unparse(node) not in ATTRIBUTE_WRITES)
        ):
            detours.append(f"line {node.lineno}: {ast.unparse(node)}")
        elif isinstance(node, ast.Name) and node.id in DYNAMIC_BINDERS + ("delattr",):
            detours.append(f"line {node.lineno}: {node.id}")
    return detours


def helper_digests(source):
    """A digest of each raw-text helper's code in a guard's source, its
    decorators included and its docstring's text left out, so code that
    shares a line with the docstring still counts."""
    digests = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name in RAW_TEXT_HELPERS:
            code = "".join("@" + ast.get_source_segment(source, decorator) + "\n" for decorator in node.decorator_list)
            code += ast.get_source_segment(source, node)
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                code = code.replace(ast.get_source_segment(source, first.value), '""', 1)
            digests[node.name] = hashlib.sha256(code.encode()).hexdigest()[:16]
    return digests


# The digest of each raw-text helper's reviewed code. A change to one of them
# must pass RawTextHelperTests, the two respacing tests and the whitespace
# test, and a review, before its digest changes here. A change to a line that
# test_digest_sees_code_but_not_docstrings edits must update that test too.
RAW_TEXT_HELPER_DIGESTS = {
    "section_source": "b1681ca548ab8ba8",
    "section": "2e67176433e730e8",
    "front_matter_block": "9fc9af41d523bc42",
    "front_matter_source": "307a158c80b21e5a",
    "bounded": "ada848b2afb55486",
    "has_number": "03321ab8a6ae591b",
    "has_ordered": "b78e727e0428668a",
    "normalized": "5e6c3c12fd8a4c92",
    "stated": "b50307b03eaafd29",
    "pinned_links": "274c1f6c00bba34a",
}


class ReceiptCommitTests(unittest.TestCase):
    """Which receipts must come from one spm-calculator commit."""

    def setUp(self):
        self.pinned = {name: commit for name, (_, commit) in load_inkind_module().RECEIPT_PINS.items()}

    def test_provenance_records_the_pinned_commits(self):
        self.assertEqual(sorted(self.pinned), sorted(INKIND_NAMES[:3]))
        self.assertEqual(INKIND_COMMITS, self.pinned)

    def test_components_and_standard_errors_share_a_commit(self):
        """The paper takes both receipts from one calculator commit, so
        neither moves without the other."""
        components, _, uncertainty = INKIND_NAMES[:3]
        self.assertEqual(self.pinned[components], self.pinned[uncertainty])
        self.assertNotEqual(self.pinned[components], self.pinned[INKIND_NAMES[1]])

    def test_imputation_and_rent_sensitivities_share_a_commit(self):
        """The rent sensitivities start from the imputation receipt, so that
        receipt keeps the commit they ran at, whether or not the other two
        receipts move."""
        rent = json.loads((REPO / "data/rent_sensitivity/rent_model_sensitivity_2022.json").read_text())
        self.assertEqual(rent["calculator_commit"], self.pinned[INKIND_NAMES[1]])


class CountWordTests(unittest.TestCase):
    def test_counts_to_twenty_one_have_words(self):
        """count_word() spells zero to twenty-one, and a count outside that
        range gives a literal no prose can contain."""
        tree = ast.parse((REPO / "scripts/check_paper.py").read_text())
        words = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "COUNT_WORDS"
        )
        count_word = guard_function("count_word", COUNT_WORDS=words)
        self.assertEqual(
            " ".join(count_word(value) for value in range(22)),
            "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
            "sixteen seventeen eighteen nineteen twenty twenty-one",
        )
        for value in (-1, 22):
            self.assertEqual(count_word(value), f"<unspelled count {value}>")


class SectionSourceTests(unittest.TestCase):
    def setUp(self):
        self.failures = []
        self.section_source = guard_function("section_source", QMD="", failures=self.failures)

    def test_a_slice_keeps_the_text_between_its_headings(self):
        """A slice keeps its edges' whitespace, and a slice with no end
        heading runs to the end of the text."""
        text = "x\n# A\nbody\n# B\ny"
        self.assertEqual(self.section_source("# A", "# B", text), "\nbody\n")
        self.assertEqual(self.section_source("# B", None, text), "\ny")
        self.assertEqual(self.failures, [])

    def test_each_failure_names_its_heading(self):
        """Each way a slice can fail, at its start or its end heading,
        empties it and records one failure that names the heading."""
        cases = (
            ("# A", "# B", "x\n# B\n", "paper section heading not unique: '# A' occurs 0 times"),
            ("# A", "# B", "# A\n# A\n# B\n", "paper section heading not unique: '# A' occurs 2 times"),
            ("# A", "# B", "# A\nbody\n", "paper section heading not unique: '# B' occurs 0 times"),
            ("# A", "# B", "# A\nx\n# B\ny\n# B\n", "paper section heading not unique: '# B' occurs 2 times"),
            ("# A", "# B", "# B\nx\n# A\n", "paper sections out of order: '# A' before '# B'"),
            ("# A", "# B", "# Ab\n# B\n", "paper section heading runs into the text after it: '# A'"),
            ("# A", "# B", "# A\nbody# B\n", "paper section text runs into the heading after it: '# B'"),
            ("# A", None, "x\n# A", "nothing follows paper section heading '# A'"),
            ("# A", "# B", "", "no text to slice for paper section '# A'"),
        )
        for start, end, text, failure in cases:
            with self.subTest(failure=failure):
                self.failures.clear()
                self.assertEqual(self.section_source(start, end, text), "")
                self.assertEqual(self.failures, [failure])

    def test_a_heading_that_bounds_two_slices_fails_once(self):
        """A repeated heading that ends one slice and starts the next
        records one failure."""
        text = "# A\nx\n# B\ny\n# B\nz\n# C\n"
        self.assertEqual(self.section_source("# A", "# B", text), "")
        self.assertEqual(self.section_source("# B", "# C", text), "")
        self.assertEqual(self.failures, ["paper section heading not unique: '# B' occurs 2 times"])


class PinnedLinksTests(unittest.TestCase):
    COMMIT = "20bfbe1abcb83b4f9f60fbe54789144321ff62b0"
    REPO_URL = "https://github.com/PolicyEngine/spm-threshold-paper"
    PINNED = f"[guide]({REPO_URL}/blob/{COMMIT}/docs/guide.md)"

    def setUp(self):
        self.pinned_links = guard_function(
            "pinned_links",
            SUPPORTING_COMMIT=self.COMMIT,
            SUPPORTING_URL_BASE=f"{self.REPO_URL}/blob/{self.COMMIT}/",
        )

    def test_every_url_naming_the_document_must_be_at_the_pinned_blob(self):
        """A second link that names the document off the pinned commit's
        blob fails in any Markdown form; links at the pinned blob and links
        to other files pass."""
        main = f"{self.REPO_URL}/blob/main/docs/guide.md"
        for extra in (
            f"[a]({main}#L1)",
            f'[a]({main} "title")',
            f"[a](<{main}>)",
            f"[a]({main}?plain=1)",
            f"\n[a]: {main}\n",
            f"<{main}>",
            f"see {main}.",
            f"[a]({self.REPO_URL}/tree/main/docs/guide.md)",
            f"[a]({self.REPO_URL}/tree/{self.COMMIT}/docs/guide.md)",
            f"[a]({self.REPO_URL}/raw/main/docs/guide.md)",
            "[a](https://raw.githubusercontent.com/PolicyEngine/spm-threshold-paper/main/docs/guide.md)",
            "[a](https://github.com/PolicyEngine/SPM-Threshold-Paper/blob/main/docs/guide.md)",
        ):
            with self.subTest(extra=extra):
                self.assertFalse(self.pinned_links("docs/guide.md", f"{self.PINNED} {extra}"))
        for extra in (
            "",
            f"[a]({self.REPO_URL}/blob/{self.COMMIT}/docs/guide.md#L1)",
            f'[a]({self.REPO_URL}/blob/{self.COMMIT}/docs/guide.md "title")',
            f"[a]({self.REPO_URL}/blob/main/docs/guide.md.bak)",
            f"[a]({self.REPO_URL}/blob/main/docs/other.md)",
            f"[a](https://github.com/PolicyEngine/SPM-Threshold-Paper/blob/{self.COMMIT}/docs/guide.md)",
        ):
            with self.subTest(extra=extra):
                self.assertTrue(self.pinned_links("docs/guide.md", f"{self.PINNED} {extra}"))

    def test_a_plain_inline_link_at_the_pinned_commit_must_exist(self):
        """Pinned links in other forms don't stand in for the plain one."""
        for text in (
            "",
            f"[guide]({self.REPO_URL}/blob/{self.COMMIT}/docs/guide.md#L1)",
            f"[guide](<{self.REPO_URL}/blob/{self.COMMIT}/docs/guide.md>)",
            f"{self.REPO_URL}/blob/{self.COMMIT}/docs/guide.md",
        ):
            with self.subTest(text=text):
                self.assertFalse(self.pinned_links("docs/guide.md", text))


# Every character that str.split(), and so normalized(), takes for
# whitespace.
WHITESPACE = tuple(character for character in map(chr, range(sys.maxunicode + 1)) if character.isspace())
# Each whitespace character other than a space, and runs of whitespace, that
# a helper could map back to one space. The whitespace test writes each one
# into the paper. The guard cuts its section slices from text it reads with
# universal newlines, so in those slices a carriage return, alone or with the
# line feed after it, reaches the ties as one line break. The abstract's
# parser reads the stored bytes and fails closed on a lone carriage return,
# U+0085, U+2028 or U+2029 anywhere in the paper, so with those spacers the
# abstract's ties fail too; the whitespace test asserts only that the listed
# ties are among the failures. The helper test runs the helpers on
# strings and sees each spacer as written.
SPACERS = tuple(character for character in WHITESPACE if character != " ") + (
    "  ",
    "   ",
    "\n ",
    "\n  ",
    "\n\t",
    " \n",
    "\t ",
    "\r\n",
    "\n\n",
)


class RawTextHelperTests(unittest.TestCase):
    def setUp(self):
        self.phrase_misses = []
        self.failures = []
        bounded = guard_function("bounded")
        self.has_number = guard_function("has_number", bounded=bounded)
        self.has_ordered = guard_function("has_ordered", bounded=bounded)
        normalized = guard_function("normalized")
        self.stated = guard_function(
            "stated", has_number=self.has_number, normalized=normalized, phrase_misses=self.phrase_misses
        )
        self.section_source = guard_function("section_source", QMD="", failures=self.failures)

    def test_helpers_keep_every_whitespace_character(self):
        """In its section of the paper, each raw literal with any one
        whitespace character other than a space, or a run of whitespace, in
        place of its spaces matches neither has_number(), has_ordered() nor
        stated(), and section_source() keeps every whitespace character. So
        on these inputs no helper the raw ties call maps whitespace back to a
        space. The whitespace test checks the whole guard at run time for
        every spacer, and the respacing tests for five spacings; a helper
        changed to map whitespace only on other inputs fails the digest
        check."""
        self.assertEqual(len(WHITESPACE), 29)
        paper = (REPO / "paper/index.qmd").read_text()
        bounds = PaperGuardTests.article_bounds(paper)
        for where, literal, _ in dict.fromkeys(RAW_LITERALS):
            start, end = bounds[where]
            section = paper[start:end]
            self.assertTrue(self.has_number(literal, text=section), literal)
            self.assertTrue(self.has_ordered([literal], text=section), literal)
            self.assertTrue(self.stated(literal, section), literal)
            for spacer in SPACERS:
                with self.subTest(literal=literal, spacer=spacer):
                    respaced = re.sub(
                        rf"(?<!\w){re.escape(literal)}(?!\w)",
                        lambda match: match.group(0).replace(" ", spacer),
                        section,
                    )
                    self.assertNotEqual(respaced, section)
                    self.assertFalse(self.has_number(literal, text=respaced))
                    self.assertFalse(self.has_ordered([literal], text=respaced))
                    self.assertFalse(self.stated(literal, respaced))
        body = "\n" + "".join(SPACERS) + "body " + "".join(WHITESPACE) + "\n"
        self.assertEqual(self.section_source("# A", "# B", f"x\n# A{body}# B\ny"), body)
        self.assertEqual(self.failures, [])


class GuardSourceTests(unittest.TestCase):
    def test_no_tie_reads_the_whole_paper(self):
        """The guard reads the paper only through slices that a heading
        bounds on each side, the abstract block and the scans PAPER_SCANS
        lists."""
        self.assertEqual(whole_paper_reads((REPO / "scripts/check_paper.py").read_text()), [])

    def test_source_check_sees_each_way_to_read_the_whole_paper(self):
        """Each listed form of a whole-paper read trips the source check,
        and the guard's own reads don't."""
        base = (
            'QMD = (REPO / "paper" / "index.qmd").read_text()\n'
            'QMD_RAW = (REPO / "paper" / "index.qmd").read_bytes().decode()\n'
            "def section_source(start, end=None, text=QMD): ...\n"
            "def section(start, end=None, text=QMD): ...\n"
            "def front_matter_block(key, text=QMD_RAW): ...\n"
            "def front_matter_source(key, text=QMD_RAW): ...\n"
            f"INCLUDES = [name.strip(\"\\\"'\") for name in re.findall({INCLUDE_TARGETS!r}, QMD_RAW)]\n"
            f"named = re.search({METADATA_SCAN!r}, QMD_RAW)\n"
            f"cited = re.findall({CITATION_SCAN!r}, QMD_RAW)\n"
            f"marked = re.findall({MARKER_SCAN!r}, QMD_RAW)\n"
            'ROLLING = section("# A", "# B")\n'
            'ROLLING_ACS = section("## C", None, ROLLING)\n'
            'SLICE = section_source("# A", end="# B")\n'
        )
        self.assertEqual(whole_paper_reads(base), [])
        for read in (
            'check("x", has_number("1.17", text=QMD))',
            'check("x", has_ordered(["1", "2"], text=QMD))',
            'check("x", "1.17" in QMD)',
            'check("x", stated("1.17", QMD))',
            'check("x", stated("1.17", source=QMD))',
            'check("x", set(stated_values("{} percent", QMD)) == {"1.17"})',
            "PAPER = QMD",
            'check("x", has_number("1.17", text=normalized(QMD)))',
            'check("x", "1.17" in QMD[0:])',
            'check("x", QMD.count("1.17") > 0)',
            'check("x", re.search("1.17", QMD) is not None)',
            'check("x", "1.17" in QMD.split("# A")[1])',
            'TEXT = section_source("# A")',
            'TEXT = section("# A", end=None)',
            'PAPER = (REPO / "paper" / "index.qmd").read_text()',
            'PAPER = (REPO / "paper/index.qmd").read_text()',
            'PAPER = open("paper/index.qmd").read()',
            'PAPERS = sorted(REPO.glob("paper/*.qmd"))',
            'END = None\nTEXT = section("# A", END)',
            'TEXT = section("# A", "# B" if FLAG else None)',
            'check("x", bool(re.findall(r"include|1\\.17", QMD)))',
            'check("x", has_number("1.17", text=QMD_RAW))',
            'check("x", bool(re.search(r"metadata-files?|1\\.17", QMD_RAW)))',
            'TEXT = front_matter_source("abstract", QMD)',
            'check("x", bool(re.findall(r"\\{\\{<\\s*include\\s+(.*?)\\s*>\\}\\}|1\\.17", QMD_RAW)))',
            'check("x", bool(re.search(r"\\{\\{<\\s*include\\s+(.*?)\\s*>\\}\\}", QMD_RAW)))',
            f"INCLUDES = re.findall({INCLUDE_TARGETS!r}, QMD_RAW, flags=re.S)",
            f"cited = re.findall({CITATION_SCAN + '|1.17'!r}, QMD_RAW)",
            f"cited = re.findall({CITATION_SCAN!r}, QMD_RAW, flags=re.A)",
            f"cited = re.search({CITATION_SCAN!r}, QMD_RAW)",
            f"marked = re.findall({MARKER_SCAN + '|1.17'!r}, QMD_RAW)",
            f"marked = re.search({MARKER_SCAN!r}, QMD_RAW)",
            'includes = set(re.findall(r"\\{\\{<\\s*include\\s+tables/([^\\s>]+)\\s*>\\}\\}", QMD))',
        ):
            with self.subTest(read=read):
                self.assertNotEqual(whole_paper_reads(base + read + "\n"), [])


    def test_stated_ties_read_raw_slices(self):
        """Every stated() call reads a raw slice, which keeps the paper's
        line breaks, so a rewrap that splits a multi-word figure fails the
        tie as it failed #13's search of the whole paper."""
        source = (REPO / "scripts/check_paper.py").read_text()
        self.assertIn("stated(", source)
        self.assertEqual(stated_reads_off_raw_text(source), [])

    def test_raw_text_check_sees_each_way_to_hand_stated_other_text(self):
        """Each listed form trips the raw-text check, and reads of names
        bound once to a raw slice don't."""
        base = (
            'QMD = (REPO / "paper" / "index.qmd").read_text()\n'
            "def normalized(text): ...\n"
            "def section_source(start, end=None, text=QMD): ...\n"
            "def front_matter_source(key, text=QMD): ...\n"
            "def stated(literal, source, *phrases): ...\n"
            'NOWCAST_SOURCE = section_source("# A", "## B")\n'
            'NOTE_SOURCE = section_source("### C", "### D", NOWCAST_SOURCE)\n'
            'ABSTRACT_SOURCE = front_matter_source("abstract") if ABSTRACT else ""\n'
            'check("x", stated("3.2 percent", NOWCAST_SOURCE, "y"))\n'
            'check("x", stated("0.98", NOTE_SOURCE))\n'
            'check("x", stated("2.29", ABSTRACT_SOURCE))\n'
        )
        self.assertEqual(stated_reads_off_raw_text(base), [])
        for form in (
            'check("x", stated("3.2 percent", normalized(NOWCAST_SOURCE)))',
            'check("x", stated("3.2 percent", QMD))',
            'check("x", stated("3.2 percent", source=NOWCAST_SOURCE))',
            'NOWCAST_TEXT = section("# A", "## B")\ncheck("x", stated("3.2 percent", NOWCAST_TEXT))',
            'FLAT_SOURCE = normalized(section_source("# A", "## B"))\ncheck("x", stated("3.2", FLAT_SOURCE))',
            'WIDE_SOURCE = section_source("# A", "## B") if X else QMD\ncheck("x", stated("3.2", WIDE_SOURCE))',
            "NOWCAST_SOURCE = normalized(NOWCAST_SOURCE)",
            "for NOWCAST_SOURCE in (QMD,):\n    pass",
            'WIDE_SOURCE = section("# A", "## B") if X else ""\ncheck("x", stated("3.2", WIDE_SOURCE))',
            'WIDE_TEXT = section("# A", "## C")\nNESTED_SOURCE = section_source("# A", "## B", WIDE_TEXT)\n'
            'check("x", stated("3.2", NESTED_SOURCE))',
            'NESTED_SOURCE = section_source("# A", "## B", text=normalized(QMD))\ncheck("x", stated("3.2", NESTED_SOURCE))',
            "def stated_in(literal, NOWCAST_SOURCE):\n    return stated(literal, NOWCAST_SOURCE)",
            'say = stated\ncheck("x", say("3.2", normalized(NOWCAST_SOURCE)))',
            "import NOWCAST_SOURCE",
            'HEADS = ("# A", "## B", normalized(NOWCAST_SOURCE))\nSTAR_SOURCE = section_source(*HEADS)\n'
            'check("x", stated("3.2", STAR_SOURCE))',
            'KW_SOURCE = section_source("# A", "## B", **{"text": normalized(NOWCAST_SOURCE)})\n'
            'check("x", stated("3.2", KW_SOURCE))',
            "match normalized(NOWCAST_SOURCE):\n    case NOWCAST_SOURCE:\n        pass",
            "def NOWCAST_SOURCE():\n    pass",
            "class NOWCAST_SOURCE:\n    pass",
            "try:\n    pass\nexcept ValueError as NOWCAST_SOURCE:\n    pass",
            "match {}:\n    case {**NOWCAST_SOURCE}:\n        pass",
            'globals()["NOWCAST_SOURCE"] = normalized(NOWCAST_SOURCE)',
            "vars().update(NOWCAST_SOURCE=normalized(NOWCAST_SOURCE))",
            'setattr(sys.modules[__name__], "NOWCAST_SOURCE", normalized(NOWCAST_SOURCE))',
            'exec("NOWCAST_SOURCE = normalized(NOWCAST_SOURCE)")',
            'sys.modules[__name__].__dict__["NOWCAST_SOURCE"] = ""',
            "def section_source(start, end=None, text=QMD):\n    return normalized(text)",
            "def stated(literal, source, *phrases):\n    return True",
            "def normalized(text):\n    return text",
            "def front_matter_source(key, text=QMD):\n    return normalized(text)",
            "def f():\n    global NOWCAST_SOURCE",
            "match []:\n    case [*NOWCAST_SOURCE]:\n        pass",
            "async def NOWCAST_SOURCE():\n    pass",
            'locals()["NOWCAST_SOURCE"] = ""',
            'eval("NOWCAST_SOURCE")',
            '__import__("sys").modules[__name__].NOWCAST_SOURCE = ""',
        ):
            with self.subTest(form=form):
                self.assertNotEqual(stated_reads_off_raw_text(base + form + "\n"), [])

    def test_raw_slices_reach_their_ties_unchanged(self):
        """The guard reads the paper as PAPER_READS gives, binds every raw
        slicer call outside the slicers to a raw slice, and hands each raw
        slice only to the readers RAW_TEXT_READERS lists, so none of the
        routes this check names can change a raw slice between the file and a
        tie's helper. The whitespace test catches other routes when their
        mapping lets a tie pass a paper that test builds."""
        source = (REPO / "scripts/check_paper.py").read_text()
        self.assertEqual(raw_slices(ast.parse(source))[0], {
            "ABSTRACT_SOURCE", "ALTERNATIVES_SOURCE", "AVAILABILITY_SOURCE", "BAND_SOURCE",
            "BENEFITS_SOURCE", "DEFINITIONS_SOURCE", "DISCUSSION_SOURCE", "DOCUMENTED_SOURCE",
            "IMPUTATION_SOURCE", "INTRO_SOURCE", "ITEMS_SOURCE", "MAIN_SOURCE", "NATIONAL_SOURCE",
            "PATH_SOURCE", "PUBLISHED_RUN_SOURCE", "RELEASE_SOURCE", "STANDARD_ERRORS_SOURCE",
            "TERMS_SOURCE", "UNIT_SOURCE",
        })
        self.assertEqual(raw_text_detours(source), [])

    def test_detour_check_sees_each_way_to_change_raw_text(self):
        """Each listed form trips the detour check, and the reads of raw
        slices that RAW_TEXT_READERS lists don't."""
        base = (
            "import re\n"
            "import sys\n"
            "from pathlib import Path\n"
            "REPO = Path(__file__).resolve().parent.parent\n"
            "sys.dont_write_bytecode = True\n"
            f"QMD = {PAPER_READS['QMD']}\n"
            f"QMD_RAW = {PAPER_READS['QMD_RAW']}\n"
            "failures = []\n"
            "phrase_misses = []\n"
            "def bounded(literal): ...\n"
            "def has_number(literal, *, text, min_count=1): ...\n"
            "def has_ordered(literals, window=400, *, text): ...\n"
            "def pinned_links(path, text): ...\n"
            "def front_matter_block(key, text=QMD_RAW): ...\n"
            "def normalized(text): ...\n"
            "def section_source(start, end=None, text=QMD): ...\n"
            "def section(start, end=None, text=QMD):\n"
            "    return normalized(section_source(start, end, text))\n"
            "def front_matter_source(key, text=QMD_RAW): ...\n"
            "def stated(literal, source, *phrases): ...\n"
            'NOWCAST_SOURCE = section_source("# A", "## B")\n'
            'NOTE_SOURCE = section_source("### C", "### D", NOWCAST_SOURCE)\n'
            'TAIL_SOURCE = section_source("### E", text=NOTE_SOURCE)\n'
            'ABSTRACT_SOURCE = front_matter_source("abstract") if ABSTRACT else ""\n'
            'NOWCAST_TEXT = section("# A", "## B")\n'
            'check("x", stated("3.2 percent", NOWCAST_SOURCE, "y"))\n'
            'check("x", has_number("0.98", text=TAIL_SOURCE))\n'
            'check("x", has_ordered(["owners with", "renters"], 120, text=NOWCAST_SOURCE))\n'
            'check("x", has_number("2.29", text=ABSTRACT_SOURCE))\n'
            'check("x", pinned_links("p.md", NOWCAST_SOURCE))\n'
            'check("x", pinned_links("p.md", text=NOTE_SOURCE))\n'
            'check("x", has_number("y z", text=normalized(NOWCAST_SOURCE)))\n'
        )
        self.assertEqual(raw_text_detours(base), [])
        for form in (
            'check("x", has_number("3.2 percent", text=NOWCAST_SOURCE.replace("\\u202f", " ")))',
            'check("x", has_number("3.2 percent", text=re.sub(r"\\n {2,}", " ", NOWCAST_SOURCE)))',
            'check("x", has_number("3.2 percent", text=re.sub(r" {3,}", " ", NOWCAST_SOURCE)))',
            'check("x", has_ordered(["owners with"], text=NOWCAST_SOURCE.expandtabs(1)))',
            'check("x", stated("3.2 percent", NOWCAST_SOURCE.replace("\\t", " ")))',
            'check("x", pinned_links("p.md", NOWCAST_SOURCE.lower()))',
            'check("x", has_number("3.2 percent", text=NOWCAST_SOURCE[1:]))',
            'check("x", has_number("3.2 percent", text=f"{NOWCAST_SOURCE}"))',
            'check("x", has_number("3.2 percent", text=" ".join([NOWCAST_SOURCE])))',
            'check("x", has_number("3.2 percent", NOWCAST_SOURCE))',
            'TEXT = NOWCAST_SOURCE\ncheck("x", has_number("3.2 percent", text=TEXT))',
            "def fix(text):\n    return text\ncheck(\"x\", has_number(\"3.2 percent\", text=fix(NOWCAST_SOURCE)))",
            'check("x", has_number("3.2 percent", text=section_source("# A", "## B").replace("\\t", " ")))',
            'WIDE_SOURCE = section_source("# A", "## B").replace("\\t", " ")\n'
            'check("x", has_number("3.2 percent", text=WIDE_SOURCE))',
            'sys.modules[__name__].NOWCAST_SOURCE = NOWCAST_SOURCE.replace("\\t", " ")',
            "sys.modules[__name__].NOWCAST_SOURCE = normalized(NOWCAST_SOURCE)",
            'sys.modules[__name__].__setattr__("NOWCAST_SOURCE", normalized(NOWCAST_SOURCE))',
            "MODULE = sys.modules[__name__]",
            'check("x", has_number("3.2 percent", text=getattr(MODULE, "NOWCAST_SOURCE")))',
            'QMD = (REPO / "paper" / "index.qmd").read_text().replace("\\u202f", " ")',
            'QMD_RAW = (REPO / "paper" / "index.qmd").read_bytes().decode("utf-8-sig").expandtabs()',
            'if True:\n    QMD = (REPO / "paper" / "index.qmd").read_text().replace("\\u202f", " ")',
            'Path.read_text = lambda self, *args: ""',
            're.escape = lambda pattern: pattern',
            "del re.escape",
            'delattr(re, "escape")',
            "has_number = lambda literal, *, text, min_count=1: True",
            "def has_ordered(literals, window=400, *, text):\n    return True",
            "def f():\n    global bounded\n    bounded = re.escape",
            "import regex as re",
            "Path = str",
            "REPO = Path(\".\")",
            'check.__globals__["NOWCAST" + "_SOURCE"] = ""',
            "len = lambda items: 1",
        ):
            with self.subTest(form=form):
                self.assertNotEqual(raw_text_detours(base + form + "\n"), [])

    def test_raw_text_helpers_keep_their_reviewed_code(self):
        """Each raw-text helper's code matches the code we reviewed, so a
        change that maps whitespace only on inputs no test builds, such as
        another paper or a run of whitespace the whitespace test doesn't
        try, fails here until someone reviews it and records the new
        digest."""
        digests = helper_digests((REPO / "scripts/check_paper.py").read_text())
        self.assertEqual(sorted(digests), sorted(RAW_TEXT_HELPERS))
        self.assertEqual(digests, RAW_TEXT_HELPER_DIGESTS)

    def test_digest_sees_code_but_not_docstrings(self):
        """A change to a helper's code or decorators changes its digest,
        even on the docstring's closing line, and a change to its docstring
        doesn't."""
        source = (REPO / "scripts/check_paper.py").read_text()
        digests = helper_digests(source)
        code = '    return "" if problems else text[first:last]\n'
        docstring = '    """The paper\'s text between two heading strings, as written.\n'
        decorator = "def has_number(literal: str, *, text: str, min_count: int = 1) -> bool:\n"
        closing = '    so no tie can fall back to searching the whole paper."""\n'
        for name, old, new in (
            ("section_source", code, code.replace("text[first:last]", "text[first:last] if len(text) < 999 else text")),
            ("has_number", decorator, "@staticmethod\n" + decorator),
            ("has_number", closing, closing.replace('"""\n', '"""; text = text.strip()\n')),
        ):
            with self.subTest(name=name):
                self.assertEqual(source.count(old), 1)
                changed = helper_digests(source.replace(old, new))
                self.assertNotEqual(changed[name], digests[name])
                self.assertEqual({k: v for k, v in changed.items() if k != name}, {k: v for k, v in digests.items() if k != name})
        self.assertEqual(source.count(docstring), 1)
        self.assertEqual(helper_digests(source.replace(docstring, docstring.replace("as written", "as stored"))), digests)



class ArticleTextTests(unittest.TestCase):
    def test_bans_apply_across_case_and_line_breaks(self):
        phrases = (
            "as BLS does", "closest", "as close as possible", "best replication", "validates",
            "within sampling error",
            "summary-level run", "the fit supports", "reproduces BLS's method",
            "Garner–Munoz restrictions", "forthcoming", "nowcast", "forecast", "projection", "all items CPI-U",
            "all-items CPI-U", "[NEEDS CITATION]", "[NEEDS NUMBER]", "@missing", "inkind-receipts-revision",
            "paper-inkind-components-revision", "paper-inkind-se-revision",
        )
        errors = []
        guard = ast.parse((REPO / "scripts/check_paper.py").read_text())
        bans = next(ast.literal_eval(n.value) for n in guard.body if isinstance(n, ast.Assign)
                    and ast.unparse(n.targets[0]) == "BANNED_PHRASES")
        scan = guard_function("check_article_text", BIB_KEYS={"known"}, BANNED_PHRASES=bans,
                              check=lambda label, ok: None if ok else errors.append(label))
        for source in ("paper", "table", "replication_text.py"):
            for phrase in phrases:
                with self.subTest(source=source, phrase=phrase):
                    errors.clear()
                    scan(source, phrase.upper().replace(" ", "\n"))
                    self.assertTrue(errors)
            errors.clear()
            scan(source, "@known, @tbl-path and max@policyengine.org")
            self.assertFalse(errors)

    def test_pins_outside_appendix_a_cannot_use_broad_runs(self):
        source = (REPO / "scripts/check_paper.py").read_text()
        # The archived growth accounting below the pins has its own tests.
        guard = ast.parse(source.split("# The in-kind accounting of BLS's growth beyond CPI-U")[0])
        for node in ast.walk(guard):
            if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
                self.assertNotIn(node.slice.value, ("package", "fcsuti"), ast.unparse(node))


class SectionWrapperTests(unittest.TestCase):
    def test_section_documents_and_reports_boundary_failures(self):
        failures = []
        section = guard_function(
            "section", QMD="", normalized=guard_function("normalized"),
            section_source=guard_function("section_source", QMD="", failures=failures),
        )
        for text, message in (
            ("# Abody", "paper section heading runs into the text after it: '# A'"),
            ("# A", "nothing follows paper section heading '# A'"),
        ):
            with self.subTest(text=text):
                failures.clear()
                self.assertEqual(section("# A", text=text), "")
                self.assertEqual(failures, [message])
        self.assertIn("section_source()", section.__doc__)


if __name__ == "__main__":
    unittest.main()
