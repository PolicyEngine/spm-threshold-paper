"""Rebuild the forecast's text figures and challenge the source identities."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from statistics import mean

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from forecasting_generator import assert_rejected
sys.path.pop(0)

SCRIPT = Path("forecasting/scripts/build_text_figures.py")
OUTPUT = Path("forecasting/data/text_figures.json")
COMPONENTS = Path("data/inkind/ce_inkind_bls_components_2019_2025.json")
REPLICATION = Path("data/inkind/ce_inkind_replication_2019_2025.json")
MANIFEST = COMPONENTS.with_name("SHA256SUMS")


def read(path):
    return json.loads((REPO / path).read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(root, output):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(SCRIPT), "--output-root", str(output)],
        cwd=root, capture_output=True, text=True, check=False,
    )


class TextFigureTests(unittest.TestCase):
    def test_regenerate_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            result = generate(REPO, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([p.relative_to(output) for p in output.rglob("*") if p.is_file()], [OUTPUT])
            self.assertEqual((output / OUTPUT).read_bytes(), (REPO / OUTPUT).read_bytes())

    def test_hashes_and_source_paths(self):
        figures = read(OUTPUT)
        self.assertEqual(figures["inputs"], {
            str(path): {"sha256": digest(REPO / path)} for path in (COMPONENTS, REPLICATION, MANIFEST)
        })
        receipts = {str(path): read(path) for path in (COMPONENTS, REPLICATION)}

        def resolve(source):
            path, pointer = source.split("#/")
            node = receipts[path]
            for key in pointer.split("/"):
                node = node[key]
            return node

        def verify(value, sources):
            if isinstance(value, dict):
                self.assertEqual(set(value), set(sources))
                for name in value:
                    verify(value[name], sources[name])
            else:
                self.assertTrue(sources)
                for ref in sources:
                    self.assertIsNotNone(resolve(ref))

        values = {k: v for k, v in figures.items() if k not in ("inputs", "accounting", "sources")}
        verify(values, figures["sources"])
        self.assertIn("0.2 FCSUti", resolve(figures["accounting"]["definition"]))
        self.assertEqual(set(resolve(figures["accounting"]["combined_terms_check"])), {"2022", "2025"})

    def test_renter_growth_at_published_threshold_dollars(self):
        bls = read(COMPONENTS)["bls"]
        published, without_benefits, without_rental = [], [], []
        for year in ("2024", "2025"):
            row = bls["years"][year]
            base = row["published_thresholds"]["renter"]
            band = row["band"]
            renter = band["by_tenure"]["renter"]
            rental = renter["rental_assistance"]
            # Only renters receive rental assistance. Recover the pooled amount
            # by weighting, and use the receipt's pooled total for all five.
            rental_term = 0.82 * rental * (1 + 0.2 * band["tenure_mix"]["renter"])
            shared = sum(band["pooled"][k] for k in ("broadband", "nslp", "wic"))
            benefit_term = 0.82 * (shared + rental + renter["liheap"] + 0.2 * row["imputed_total"])
            if year == "2025":
                spread = bls["growth_2022_2025"]["by_tenure"]["renter"]["other_spread"]
                self.assertAlmostEqual(benefit_term, spread["imputed_term_dollars"][year])
            published.append(base)
            without_benefits.append(base - benefit_term)
            without_rental.append(base - rental_term)

        actual = read(OUTPUT)["renter_growth_2024_2025"]
        for name, levels in (
            ("published", published), ("without_benefits", without_benefits),
            ("without_rental_assistance", without_rental),
        ):
            expected = 100 * (levels[1] - levels[0]) / levels[0]
            self.assertAlmostEqual(actual[f"{name}_percent"], expected, places=11)
            if name != "published":
                key = name.removeprefix("without_")
                self.assertAlmostEqual(actual[f"{key}_points"], actual["published_percent"] - expected)

    def test_rental_assistance_per_renter(self):
        amounts = read(OUTPUT)["rental_assistance_per_renter"]
        components = read(COMPONENTS)
        for year in ("2024", "2025"):
            band = components["bls"]["years"][year]["band"]
            self.assertEqual(amounts["bls"][year], band["by_tenure"]["renter"]["rental_assistance"])
            for run in ("package", "package_item_level"):
                entry = components["runs"][run]["years"][year]["with_in_kind"]
                draws = entry["rental_assistance_per_renter_by_implicate"]
                self.assertEqual(len(draws), 5)
                self.assertEqual(amounts[run][year], mean(draws))

    def test_growth_2022_2025_against_independent_series_and_decomposition(self):
        result = read(OUTPUT)["growth_2022_2025"]
        cpi = read("data/bls_cpi_series.json")["CUUR0000SA0"]
        self.assertAlmostEqual(result["cpi_u_percent"], 100 * (cpi["2025"] / cpi["2022"] - 1))
        recorded = read(REPLICATION)["decompositions"]["2022-2025"]
        self.assertAlmostEqual(result["fcsuti_percent"], 100 * (recorded["bls_price_factor"] - 1))
        self.assertEqual(result["thresholds_percent"], recorded["published_growth_percent"])

    def test_whole_threshold_rule_against_dollar_gaps(self):
        result = read(OUTPUT)["growth_2022_2025"]
        cpi = read("data/bls_cpi_series.json")["CUUR0000SA0"]
        replication = read(REPLICATION)
        price = replication["decompositions"]["2022-2025"]["bls_price_factor"]
        published = replication["results"]
        captured = result["whole_threshold_captured_percent"]
        left = result["whole_threshold_left_percent"]
        self.assertEqual(set(captured), set(published["2022"]["published"]))
        self.assertEqual(set(left), set(captured))
        for tenure, start in published["2022"]["published"].items():
            with self.subTest(tenure=tenure):
                end = published["2025"]["published"][tenure]
                baseline = start * cpi["2025"] / cpi["2022"]
                projected = start * price
                gap = end - baseline
                self.assertAlmostEqual(captured[tenure], 100 * (projected - baseline) / gap, places=11)
                self.assertAlmostEqual(left[tenure], 100 * (end - projected) / gap, places=11)


class TextFigureMutationTests(unittest.TestCase):
    def reject(self, components, problem, replication=None, rehash=True):
        with tempfile.TemporaryDirectory() as tmp:
            root, output = Path(tmp) / "repo", Path(tmp) / "out"
            (root / SCRIPT).parent.mkdir(parents=True)
            shutil.copyfile(REPO / SCRIPT, root / SCRIPT)
            (root / MANIFEST).parent.mkdir(parents=True)
            if replication is None:
                shutil.copyfile(REPO / REPLICATION, root / REPLICATION)
            else:
                (root / REPLICATION).write_text(json.dumps(replication))
                components["inputs"]["replication_receipt"]["sha256"] = digest(root / REPLICATION)
            (root / COMPONENTS).write_text(json.dumps(components))
            # Reseal altered copies to reach the semantic checks.
            lines = []
            for line in (REPO / MANIFEST).read_text().splitlines():
                checksum, name = line.split()
                if rehash and Path(name) in (COMPONENTS, REPLICATION):
                    checksum = digest(root / name)
                lines.append(f"{checksum}  {name}")
            (root / MANIFEST).write_text("\n".join(lines) + "\n")
            assert_rejected(self, root / SCRIPT, output, problem)

    def test_stale_hashes(self):
        self.reject({}, "SHA-256 mismatch", rehash=False)
        doc = read(COMPONENTS)
        doc["inputs"]["replication_receipt"]["sha256"] = "0" * 64
        self.reject(doc, "replication receipt hashes disagree")

    def test_threshold_and_band_changes(self):
        doc = read(COMPONENTS)
        doc["bls"]["years"]["2024"]["published_thresholds"]["renter"] += 1
        self.reject(doc, "BLS threshold 2024 renter")
        doc = read(COMPONENTS)
        doc["bls"]["years"]["2025"]["band"]["pooled"]["rental_assistance"] += 1
        self.reject(doc, "pooled rental_assistance")
        doc = read(COMPONENTS)
        row = doc["bls"]["years"]["2024"]
        row["band"]["pooled"]["nslp"] += 1
        row["imputed_total"] += 1
        self.reject(doc, "2024 renter threshold")

    def test_other_separate_does_not_replace_other_spread(self):
        doc = read(COMPONENTS)
        renter = doc["bls"]["growth_2022_2025"]["by_tenure"]["renter"]
        renter["other_spread"] = renter["other_separate"]
        self.reject(doc, "other_spread terms")

    def test_wrong_run_or_inconsistent_implicates(self):
        doc = read(COMPONENTS)
        doc["runs"]["package_item_level"]["deflator"] = "fcsuti"
        self.reject(doc, "deflator for package_item_level")
        for value, problem in ((None, "five implicates"), (0, "mean rental assistance"), (float("nan"), "finite")):
            with self.subTest(problem=problem):
                doc = read(COMPONENTS)
                stage = doc["runs"]["package"]["years"]["2024"]["with_in_kind"]
                draws = stage["rental_assistance_per_renter_by_implicate"]
                if value is None:
                    draws.pop()
                else:
                    draws[0] = value
                self.reject(doc, problem)

    def test_price_indexes(self):
        doc = read(COMPONENTS)
        doc["inputs"]["cpi"]["cpi_u_ratio_2022_2025"] += 0.01
        self.reject(doc, "share beyond CPI-U")
        replication = read(REPLICATION)
        replication["bls_fcsuti_index"]["levels_2013_100"]["2022"] += 1
        self.reject(read(COMPONENTS), "FCSUti factor", replication)


if __name__ == "__main__":
    unittest.main()
