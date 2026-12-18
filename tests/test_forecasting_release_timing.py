"""Rebuild the release table and test the date checks on altered copies."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = Path("forecasting/scripts/build_release_timing.py")
SOURCE = Path("forecasting/data/release_dates.json")
TABLE = Path("forecasting/tables/release_timing.md")


def generate(root, output):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(SCRIPT), "--output-root", str(output)],
        cwd=root, capture_output=True, text=True, check=False,
    )


class ReleaseTimingTests(unittest.TestCase):
    def test_regenerate_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            result = generate(REPO, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([p.relative_to(output) for p in output.rglob("*") if p.is_file()], [TABLE])
            self.assertEqual((output / TABLE).read_bytes(), (REPO / TABLE).read_bytes())

    def test_dates_verbs_and_elapsed_days(self):
        data = json.loads((REPO / SOURCE).read_bytes())
        rows = (REPO / TABLE).read_text().splitlines()[2:]
        self.assertEqual(len(rows), 6)
        for year, line in enumerate(rows, 2020):
            entry = next(r for r in data["current_method"] if r["target_year"] == year)
            cpi = entry["december_cpi"]["date"]
            thresholds = entry["thresholds"]
            label, days = thresholds["verb"], ""
            if year != 2020:
                released = date.fromisoformat(thresholds["date"])
                label += f" {released}"
                days = str((released - date.fromisoformat(cpi)).days)
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            self.assertEqual(cells, [
                str(year), cpi, str(year - 1), entry["ce_release"]["date"], label, days,
            ])

    def reject(self, keys, value, problem):
        doc = node = json.loads((REPO / SOURCE).read_bytes())
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = value
        with tempfile.TemporaryDirectory() as tmp:
            root, output = Path(tmp) / "repo", Path(tmp) / "out"
            (root / SCRIPT).parent.mkdir(parents=True)
            shutil.copyfile(REPO / SCRIPT, root / SCRIPT)
            (root / SOURCE).parent.mkdir(parents=True)
            (root / SOURCE).write_text(json.dumps(doc))
            result = generate(root, output)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(problem, result.stderr)
            self.assertFalse(output.exists())

    def test_reject_invalid_dates_and_month(self):
        for keys, value in (
            (("retrieved",), "2026-13-01"),
            (("current_method", 0, "thresholds", "date"), "2021-13"),
            (("current_method", 1, "thresholds", "date"), "2022-06"),
            (("current_method", 2, "december_cpi", "date"), "2023-02-29"),
            (("current_method", 6, "ce_release", "date"), "no date"),
            (("earlier_method", 1, "thresholds", "date"), "2020-09-31"),
        ):
            with self.subTest(keys=keys):
                self.reject(keys, value, "Cannot build release timing")
        self.reject(("current_method", 0, "thresholds", "date"), "2021-08", "month disagrees")
        self.reject(("current_method", 4, "thresholds", "verb"), "", "threshold verb")

    def test_reject_non_bls_sources(self):
        for keys, url in (
            (("current_method", 0, "thresholds", "url"), "https://www.bls.gov.example.org/"),
            (("current_method", 1, "december_cpi", "url"), "https://www.bls.gov@example.org/"),
            (("current_method", 6, "ce_release", "url"), "https://notbls.gov/"),
            (("earlier_method", 0, "ce_release", "url"), "https://example.org/www.bls.gov/"),
            (("earlier_method", 1, "thresholds", "url"), ""),
            (("notes", 0), "Guide (https://example.org/)."),
        ):
            with self.subTest(keys=keys):
                self.reject(keys, url, "bls.gov URL")

    def test_reject_wrong_ce_year_and_duplicate_target(self):
        for method, index, wrong in (
            ("current_method", 0, 2020), ("current_method", 6, 2026), ("earlier_method", 0, 2017)
        ):
            with self.subTest(method=method, index=index):
                self.reject((method, index, "ce_files_year"), wrong, "CE files year")
        self.reject(("current_method", 1, "target_year"), 2020, "target years")


if __name__ == "__main__":
    unittest.main()
