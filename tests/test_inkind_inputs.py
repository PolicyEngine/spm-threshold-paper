"""Properties of the in-kind recomputation in scripts/inkind_inputs.py.

The paper rebuilds BLS's imputed terms from the component shares BLS
publishes. These tests state what that rebuild must satisfy for every band,
not only the committed ones, and compare it with a direct evaluation of the
threshold identity. A seeded generator draws the bands, which keeps CI
deterministic without a property-testing dependency.
"""

import hashlib
import importlib.util
import json
import math
import random
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
DRAWS = 2000


def load_inkind_module():
    spec = importlib.util.spec_from_file_location(
        "paper_inkind_inputs", REPO / "scripts/inkind_inputs.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


INKIND = load_inkind_module()
TENURES = INKIND.TENURES
# The classification the paper states ("We add every benefit to FCSUti and
# add LIHEAP and rental assistance to shelter and utilities as well"),
# declared here rather than read from the module, so that a
# misclassified benefit cannot pass the properties below.
SHARED = ("nslp", "wic", "broadband")
SHELTER_UTILITY = ("liheap", "rental_assistance")
ALL_IMPUTED = SHARED + SHELTER_UTILITY


def random_band(rng):
    """A band with a tenure mix on the simplex and nonnegative means."""
    weights = [rng.random() + 1e-6 for _ in TENURES]
    mix = {tenure: weight / sum(weights) for tenure, weight in zip(TENURES, weights)}
    return {
        "tenure_mix": mix,
        "pooled": {name: rng.uniform(0, 1500) for name in SHARED},
        "by_tenure": {
            tenure: {name: rng.uniform(0, 3000) for name in SHELTER_UTILITY}
            for tenure in TENURES
        },
    }


def thresholds(band, shared_out_of_pocket, su_out_of_pocket, components):
    """BLS's identity evaluated directly: T_h = 0.82 (C + SU_h + 0.2 F), with
    F = C + sum_h P_h SU_h, after adding the named imputed means to C and SU_h."""
    shared = shared_out_of_pocket + sum(
        band["pooled"][name] for name in SHARED if name in components
    )
    su = {
        tenure: su_out_of_pocket[tenure]
        + sum(
            band["by_tenure"][tenure][name]
            for name in SHELTER_UTILITY
            if name in components
        )
        for tenure in TENURES
    }
    fcsu = shared + sum(band["tenure_mix"][tenure] * su[tenure] for tenure in TENURES)
    return {tenure: 0.82 * (shared + su[tenure] + 0.2 * fcsu) for tenure in TENURES}


class ImputedTermProperties(unittest.TestCase):
    def assertClose(self, actual, expected, label=""):
        self.assertTrue(
            math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-9),
            f"{label}: {actual!r} != {expected!r}",
        )

    def test_terms_equal_the_threshold_change_from_adding_the_benefits(self):
        """Differential: the rebuild matches a direct evaluation of the
        identity, whatever the out-of-pocket means."""
        rng = random.Random(20261106)
        for _ in range(DRAWS):
            band = random_band(rng)
            shared_oop = rng.uniform(5000, 20000)
            su_oop = {tenure: rng.uniform(5000, 25000) for tenure in TENURES}
            subset = tuple(name for name in ALL_IMPUTED if rng.random() < 0.6)
            terms = INKIND._imputed_terms(band, subset)
            with_benefits = thresholds(band, shared_oop, su_oop, subset)
            without = thresholds(band, shared_oop, su_oop, ())
            for tenure in TENURES:
                self.assertClose(
                    terms[tenure], with_benefits[tenure] - without[tenure], tenure
                )

    def test_terms_add_over_disjoint_components(self):
        rng = random.Random(1)
        for _ in range(DRAWS):
            band = random_band(rng)
            first = tuple(name for name in ALL_IMPUTED if rng.random() < 0.5)
            second = tuple(name for name in ALL_IMPUTED if name not in first)
            together = INKIND._imputed_terms(band, ALL_IMPUTED)
            apart = (
                INKIND._imputed_terms(band, first),
                INKIND._imputed_terms(band, second),
            )
            for tenure in TENURES:
                self.assertClose(together[tenure], apart[0][tenure] + apart[1][tenure])

    def test_no_components_add_nothing(self):
        rng = random.Random(2)
        for _ in range(DRAWS):
            terms = INKIND._imputed_terms(random_band(rng), ())
            self.assertEqual(set(terms), set(TENURES))
            self.assertTrue(all(value == 0 for value in terms.values()))

    def test_module_classifies_the_benefits_as_the_paper_states(self):
        self.assertEqual(set(INKIND.SHARED_IMPUTED), set(SHARED))
        self.assertEqual(set(INKIND.SHELTER_UTILITY_IMPUTED), set(SHELTER_UTILITY))

    def test_broadband_alone_adds_the_same_dollars_to_every_tenure(self):
        rng = random.Random(8)
        for _ in range(DRAWS):
            band = random_band(rng)
            terms = INKIND._imputed_terms(band, ("broadband",))
            expected = 0.82 * 1.2 * band["pooled"]["broadband"]
            for tenure in TENURES:
                self.assertClose(terms[tenure], expected, tenure)

    def test_shared_benefits_add_the_same_dollars_to_every_tenure(self):
        rng = random.Random(3)
        for _ in range(DRAWS):
            band = random_band(rng)
            terms = INKIND._imputed_terms(band, SHARED)
            expected = 0.82 * 1.2 * sum(band["pooled"].values())
            for tenure in TENURES:
                self.assertClose(terms[tenure], expected, tenure)

    def test_mix_weighted_terms_scale_the_pooled_benefits(self):
        """With tenure shares summing to one, the mix-weighted mean term is
        0.82 x 1.2 times the band's pooled imputed benefits."""
        rng = random.Random(4)
        for _ in range(DRAWS):
            band = random_band(rng)
            mix = band["tenure_mix"]
            terms = INKIND._imputed_terms(band, ALL_IMPUTED)
            pooled = sum(band["pooled"].values()) + sum(
                mix[tenure] * sum(band["by_tenure"][tenure].values())
                for tenure in TENURES
            )
            self.assertClose(
                sum(mix[tenure] * terms[tenure] for tenure in TENURES),
                0.82 * 1.2 * pooled,
            )

    def test_a_tenures_own_rental_assistance_moves_its_threshold_most(self):
        """Raising one tenure's rental assistance by a dollar adds
        0.82 (1 + 0.2 P_h) to its term and 0.82 x 0.2 P_h to each other's."""
        rng = random.Random(5)
        for _ in range(DRAWS):
            band = random_band(rng)
            tenure = rng.choice(TENURES)
            before = INKIND._imputed_terms(band, ALL_IMPUTED)
            band["by_tenure"][tenure]["rental_assistance"] += 1
            after = INKIND._imputed_terms(band, ALL_IMPUTED)
            share = band["tenure_mix"][tenure]
            for other in TENURES:
                expected = 0.82 * ((other == tenure) + 0.2 * share)
                self.assertClose(after[other] - before[other], expected, other)
            self.assertTrue(
                all(
                    after[tenure] - before[tenure] > after[other] - before[other]
                    for other in TENURES
                    if other != tenure
                )
            )

    def test_nonnegative_benefits_never_lower_a_threshold(self):
        rng = random.Random(6)
        for _ in range(DRAWS):
            terms = INKIND._imputed_terms(random_band(rng), ALL_IMPUTED)
            self.assertTrue(all(value >= 0 for value in terms.values()))


class GrowthAndToleranceProperties(unittest.TestCase):
    def test_growth_round_trips(self):
        rng = random.Random(7)
        for _ in range(DRAWS):
            start = rng.uniform(1000, 60000)
            rate = rng.uniform(-50, 100)
            self.assertTrue(
                math.isclose(
                    INKIND._growth(start, start * (1 + rate / 100)),
                    rate,
                    rel_tol=1e-9,
                    abs_tol=1e-9,
                )
            )

    def test_close_rejects_values_that_are_not_finite(self):
        """math.isclose(inf, inf) is true, so _close must check finiteness
        itself; a receipt with an infinite or missing value fails."""
        for actual, expected in (
            (math.inf, math.inf),
            (-math.inf, -math.inf),
            (math.nan, math.nan),
            (math.nan, 1.0),
        ):
            with self.subTest(actual=actual, expected=expected):
                with self.assertRaises(ValueError):
                    INKIND._close(actual, expected, "non-finite")

    def test_close_accepts_rounding_and_rejects_a_cent(self):
        INKIND._close(35000.0, 35000.0 * (1 + 5e-10), "dollars within 1e-9")
        INKIND._close(4.85, 4.85 + 5e-7, "points within 1e-6")
        with self.assertRaises(ValueError):
            INKIND._close(35000.0, 35000.01, "a cent")


def random_implicates(rng, implicates=None):
    """Implicates of [full sample, 44 replicates] around a common level."""
    count = implicates or rng.randint(2, 8)
    level = rng.uniform(-50, 50000)
    spread = 10 ** rng.uniform(-3, 3)
    return [
        [value := level + rng.gauss(0, spread)]
        + [value + rng.gauss(0, spread * rng.uniform(0.1, 3)) for _ in range(INKIND.REPLICATES)]
        for _ in range(count)
    ]


def direct_rubin(series):
    """Rubin's rules written out from the definitions, as a differential
    reference for inkind_inputs._rubin."""
    m, r = len(series), INKIND.REPLICATES
    thetas = [values[0] for values in series]
    theta_bar = sum(thetas) / m
    within = sum(sum((x - values[0]) ** 2 for x in values[1:]) / r for values in series) / m
    between = sum((t - theta_bar) ** 2 for t in thetas) / (m - 1)
    total = within + (1 + 1 / m) * between
    lam = (1 + 1 / m) * between / total
    nu_com = INKIND.COMPLETE_DATA_DF
    nu_obs = nu_com * (nu_com + 1) * (1 - lam) / (nu_com + 3)
    nu_m = (m - 1) / lam**2 if lam > 0 else math.inf
    return theta_bar, within, between, total, lam, 1 / (1 / nu_m + 1 / nu_obs)


class ReplicateVarianceProperties(unittest.TestCase):
    """Standard BRR and Rubin's rules, as the paper recomputes the receipt's
    standard errors from its stored replicate thresholds."""

    def setUp(self):
        self.rng = random.Random(20261107)

    def test_replicate_variance_is_a_nonnegative_mean_square(self):
        for _ in range(DRAWS):
            full = self.rng.uniform(-1000, 1000)
            replicates = [full + self.rng.gauss(0, 10) for _ in range(INKIND.REPLICATES)]
            value = INKIND._replicate_variance(full, replicates)
            self.assertGreaterEqual(value, 0)
            shift = self.rng.uniform(-1e4, 1e4)
            self.assertTrue(
                math.isclose(
                    INKIND._replicate_variance(full + shift, [x + shift for x in replicates]),
                    value,
                    rel_tol=1e-6,
                    abs_tol=1e-9,
                )
            )
            shuffled = replicates[:]
            self.rng.shuffle(shuffled)
            self.assertTrue(math.isclose(INKIND._replicate_variance(full, shuffled), value, rel_tol=1e-12))
        self.assertEqual(INKIND._replicate_variance(5.0, [5.0] * INKIND.REPLICATES), 0.0)

    def test_replicate_variance_requires_every_replicate(self):
        with self.assertRaises(ValueError):
            INKIND._replicate_variance(1.0, [1.0] * (INKIND.REPLICATES - 1))

    def test_rubin_matches_the_definitions(self):
        for _ in range(DRAWS):
            series = random_implicates(self.rng)
            combined = INKIND._rubin(series)
            theta_bar, within, between, total, lam, df = direct_rubin(series)
            for key, expected in (
                ("estimate", theta_bar),
                ("within_variance", within),
                ("between_variance", between),
                ("total_variance", total),
                ("fraction_missing_information", lam),
                ("df", df),
            ):
                self.assertTrue(
                    math.isclose(combined[key], expected, rel_tol=1e-9, abs_tol=1e-12),
                    f"{key}: {combined[key]!r} != {expected!r}",
                )

    def test_rubin_bounds(self):
        for _ in range(DRAWS):
            series = random_implicates(self.rng)
            m = len(series)
            combined = INKIND._rubin(series)
            total = combined["total_variance"]
            self.assertGreaterEqual(total, combined["within_variance"] * (1 - 1e-12))
            self.assertGreaterEqual(total, (1 + 1 / m) * combined["between_variance"] * (1 - 1e-12))
            self.assertTrue(0 <= combined["fraction_missing_information"] <= 1)
            self.assertTrue(0 <= combined["df"] <= INKIND.COMPLETE_DATA_DF)
            self.assertTrue(math.isclose(combined["standard_error"] ** 2, total, rel_tol=1e-12))

    def test_reflecting_replicates_around_the_full_sample_keeps_every_variance(self):
        """Replicates mirrored around the full-sample estimate keep every
        squared deviation, so no variance check can tell them from the
        originals. The receipt pins exist for this case."""
        for _ in range(DRAWS):
            series = random_implicates(self.rng)
            mirrored = [[values[0]] + [2 * values[0] - x for x in values[1:]] for values in series]
            self.assertNotEqual(mirrored, series)
            for values, mirror in zip(series, mirrored):
                self.assertTrue(
                    math.isclose(
                        INKIND._replicate_variance(mirror[0], mirror[1:]),
                        INKIND._replicate_variance(values[0], values[1:]),
                        rel_tol=1e-9,
                        abs_tol=1e-12,
                    )
                )
            original, reflected = INKIND._rubin(series), INKIND._rubin(mirrored)
            for key in ("estimate", "within_variance", "between_variance", "total_variance", "df"):
                self.assertTrue(math.isclose(reflected[key], original[key], rel_tol=1e-9, abs_tol=1e-12), key)

    def test_identical_implicates_leave_only_sampling_variance(self):
        for _ in range(200):
            first = random_implicates(self.rng, implicates=1)[0]
            combined = INKIND._rubin([first[:] for _ in range(5)])
            self.assertEqual(combined["between_variance"], 0)
            self.assertEqual(combined["fraction_missing_information"], 0)
            nu = INKIND.COMPLETE_DATA_DF
            self.assertTrue(math.isclose(combined["df"], nu * (nu + 1) / (nu + 3), rel_tol=1e-12))


class UncertaintyReceiptTests(unittest.TestCase):
    """The committed receipt, recomputed in memory."""

    @classmethod
    def setUpClass(cls):
        cls.inputs = INKIND.load_inkind(REPO / "data/inkind", REPO / "data/current")
        cls.published = INKIND.published_standard_errors(REPO / "data")

    def fresh_inputs(self):
        return {**self.inputs, "uncertainty": json.loads(json.dumps(self.inputs["uncertainty"]))}

    def test_committed_receipt_recomputes(self):
        figures = INKIND.uncertainty_figures(self.inputs, self.published)
        for run in INKIND.UNCERTAINTY_RUNS:
            for tenure in TENURES:
                stage = figures["runs"][run]["stage_change"][tenure]
                self.assertGreater(stage["standard_error"], 0)
                self.assertTrue(0 < stage["implicate_variance_share"] < 1)

    def test_one_moved_replicate_fails(self):
        inputs = self.fresh_inputs()
        years = inputs["uncertainty"]["runs"]["fcsuti"]["years"]
        years["2022"]["replicates"]["with_in_kind"]["owner_with_mortgage"][3][11] += 25
        with self.assertRaisesRegex(ValueError, "fcsuti 2022 owner_with_mortgage"):
            INKIND.uncertainty_figures(inputs, self.published)

    def test_committed_receipts_match_their_pins(self):
        INKIND.check_receipt_pins(REPO / "data/inkind")
        self.assertEqual(set(INKIND.RECEIPT_PINS), set(INKIND.INKIND_FILES) - {INKIND.PROVENANCE})

    def test_reflected_receipt_passes_every_consistency_check_but_not_the_pins(self):
        """Mirror the 2019 replicates, reseal the receipt with every hash that
        records it, and only check_receipt_pins rejects the copy."""
        with tempfile.TemporaryDirectory(prefix="inkind-pins-") as temp:
            data = Path(temp)
            for name in (*INKIND.INKIND_FILES, "SHA256SUMS"):
                shutil.copyfile(REPO / "data/inkind" / name, data / name)
            uncertainty = json.loads((data / INKIND.UNCERTAINTY).read_text())
            for run in uncertainty["runs"].values():
                replicates = run["years"]["2019"]["replicates"]
                series = list(replicates["without_in_kind"].values())
                series += [draw for draws in replicates["with_in_kind"].values() for draw in draws]
                for values in series:
                    values[1:] = [2 * values[0] - value for value in values[1:]]
                # The lift is a ratio of thresholds, so reflection moves its
                # variance; reseal the recorded lift as a forger would.
                for tenure, without in replicates["without_in_kind"].items():
                    lifts = [
                        [INKIND._growth(w, v) for w, v in zip(without, draw)]
                        for draw in replicates["with_in_kind"][tenure]
                    ]
                    run["years"]["2019"]["in_kind_lift_percent"][tenure].update(INKIND._rubin(lifts))
            (data / INKIND.UNCERTAINTY).write_text(json.dumps(uncertainty))
            digest = hashlib.sha256((data / INKIND.UNCERTAINTY).read_bytes()).hexdigest()
            provenance = json.loads((data / INKIND.PROVENANCE).read_text())
            provenance["artifacts"][f"data/inkind/{INKIND.UNCERTAINTY}"]["sha256"] = digest
            (data / INKIND.PROVENANCE).write_text(json.dumps(provenance))
            (data / "SHA256SUMS").write_text(
                "".join(
                    f"{hashlib.sha256((data / name).read_bytes()).hexdigest()}  data/inkind/{name}\n"
                    for name in INKIND.INKIND_FILES
                )
            )
            inputs = INKIND.load_inkind(data, REPO / "data/current")
            INKIND.uncertainty_figures(inputs, self.published)
            with self.assertRaisesRegex(ValueError, f"{INKIND.UNCERTAINTY} matches the SHA-256 pinned"):
                INKIND.check_receipt_pins(data)

    def test_reflected_replicates_without_a_resealed_lift_fail(self):
        inputs = self.fresh_inputs()
        replicates = inputs["uncertainty"]["runs"]["package"]["years"]["2019"]["replicates"]
        series = list(replicates["without_in_kind"].values())
        series += [draw for draws in replicates["with_in_kind"].values() for draw in draws]
        for values in series:
            values[1:] = [2 * values[0] - value for value in values[1:]]
        with self.assertRaisesRegex(ValueError, "lift package 2019"):
            INKIND.uncertainty_figures(inputs, self.published)

    def test_growth_replicates_pair_the_same_replicate_weight(self):
        """Pairing replicate r of 2022 with replicate r + 1 of 2025 changes
        the growth standard error, so the recorded value pins the pairing."""
        inputs = self.fresh_inputs()
        years = inputs["uncertainty"]["runs"]["package"]["years"]
        for draws in years["2025"]["replicates"]["with_in_kind"]["renter"]:
            draws[1:] = draws[2:] + draws[1:2]
        unshifted = years["2025"]["replicates"]["without_in_kind"]["renter"]
        unshifted[1:] = unshifted[2:] + unshifted[1:2]
        # Rotating a window's replicates keeps its own variance, so only the
        # growth pairing changes.
        with self.assertRaisesRegex(ValueError, "stage change package 2022-2025 renter"):
            INKIND.uncertainty_figures(inputs, self.published)


class ComponentReceiptChecks(unittest.TestCase):
    """load_inkind's checks on the component receipt's schema and on its
    Other-separate terms, run on copies of the committed receipts that
    reseal the edited component receipt with every hash that records it."""

    SCHEMA_LABEL = re.escape("component receipt schema 5 with both accountings of the Other share")

    @staticmethod
    def load_edited(edit):
        """Load a copy of data/inkind whose component receipt ``edit`` has
        changed, with the manifest, the provenance record and the
        uncertainty receipt's input hash updated to match."""
        with tempfile.TemporaryDirectory(prefix="inkind-components-") as temp:
            data = Path(temp)
            for name in (*INKIND.INKIND_FILES, "SHA256SUMS"):
                shutil.copyfile(REPO / "data/inkind" / name, data / name)
            components = json.loads((data / INKIND.COMPONENTS).read_text())
            edit(components)
            (data / INKIND.COMPONENTS).write_text(json.dumps(components))
            uncertainty = json.loads((data / INKIND.UNCERTAINTY).read_text())
            uncertainty["inputs"]["components_receipt"]["sha256"] = hashlib.sha256(
                (data / INKIND.COMPONENTS).read_bytes()
            ).hexdigest()
            (data / INKIND.UNCERTAINTY).write_text(json.dumps(uncertainty))
            provenance = json.loads((data / INKIND.PROVENANCE).read_text())
            for name in (INKIND.COMPONENTS, INKIND.UNCERTAINTY):
                provenance["artifacts"][f"data/inkind/{name}"]["sha256"] = hashlib.sha256(
                    (data / name).read_bytes()
                ).hexdigest()
            (data / INKIND.PROVENANCE).write_text(json.dumps(provenance))
            (data / "SHA256SUMS").write_text(
                "".join(
                    f"{hashlib.sha256((data / name).read_bytes()).hexdigest()}  data/inkind/{name}\n"
                    for name in INKIND.INKIND_FILES
                )
            )
            return INKIND.load_inkind(data, REPO / "data/current")

    @staticmethod
    def share_error(dollars):
        """The share gap that ``dollars`` of band mean makes in the largest
        of BLS's 2024 thresholds: dollars times s over the threshold."""
        components = json.loads((REPO / "data/inkind" / INKIND.COMPONENTS).read_text())
        return dollars * 0.82 / max(components["bls"]["years"]["2024"]["published_thresholds"].values())

    @staticmethod
    def set_internet_share_error(error):
        def edit(components):
            components["bls"]["years"]["2024"]["checks"]["other_separate_share_error"]["internet"] = error

        return edit

    def test_module_reads_schema_5_with_both_accountings(self):
        self.assertEqual(INKIND.COMPONENTS_SCHEMA, 5)
        self.assertEqual(set(INKIND.ACCOUNTINGS), {"other_spread", "other_separate"})

    def test_earlier_schemas_are_rejected(self):
        for version in range(1, 5):
            with self.subTest(version=version):

                def edit(components):
                    components["schema_version"] = version

                with self.assertRaisesRegex(ValueError, self.SCHEMA_LABEL):
                    self.load_edited(edit)

    def test_a_run_year_missing_a_stage_or_an_internet_accounting_is_rejected(self):
        """A run year without the stage without home internet, or without one
        accounting of its home internet record, fails with the schema
        message, not a KeyError from a later reader."""
        for run in ("package", "fcsuti_bls_definition"):
            with self.subTest(run=run, missing="without_home_internet"):

                def edit(components):
                    del components["runs"][run]["years"]["2024"]["without_home_internet"]

                with self.assertRaisesRegex(ValueError, self.SCHEMA_LABEL):
                    self.load_edited(edit)
            for accounting in INKIND.ACCOUNTINGS:
                with self.subTest(run=run, missing=accounting):

                    def edit(components):
                        del components["runs"][run]["years"]["2024"]["home_internet"][accounting]

                    with self.assertRaisesRegex(ValueError, self.SCHEMA_LABEL):
                        self.load_edited(edit)

    def test_a_missing_accounting_is_rejected(self):
        for accounting in ("other_spread", "other_separate"):
            with self.subTest(accounting=accounting):

                def edit(components):
                    del components["accountings"][accounting]

                with self.assertRaisesRegex(ValueError, self.SCHEMA_LABEL):
                    self.load_edited(edit)

    def test_a_row_missing_an_accounting_is_rejected(self):
        """A growth row or level gap without one accounting fails with the
        schema message, not a KeyError from a later reader."""
        rows = {
            "BLS growth row": lambda c: c["bls"]["growth_2022_2025"]["by_tenure"]["renter"],
            "run growth row": lambda c: c["runs"]["package"]["growth_2022_2025"]["by_tenure"]["renter"],
            "run level gaps": lambda c: c["runs"]["package_bls_definition"]["years"]["2024"]["level_gap_percent_of_bls"],
        }
        for name, row in rows.items():
            for accounting in ("other_spread", "other_separate"):
                with self.subTest(row=name, accounting=accounting):

                    def edit(components):
                        del row(components)[accounting]

                    with self.assertRaisesRegex(ValueError, self.SCHEMA_LABEL):
                        self.load_edited(edit)

    def test_a_level_gap_missing_a_tenure_is_rejected(self):
        """A level gap that lacks a tenure under one accounting fails with the
        schema message, not a KeyError from the reader that prints the gaps."""
        for run in INKIND.RUNS:
            for accounting in ("other_spread", "other_separate"):
                for tenure in INKIND.TENURES:
                    with self.subTest(run=run, accounting=accounting, tenure=tenure):

                        def edit(components):
                            del components["runs"][run]["years"]["2024"]["level_gap_percent_of_bls"][accounting][tenure]

                        with self.assertRaisesRegex(ValueError, self.SCHEMA_LABEL):
                            self.load_edited(edit)

    def test_an_other_separate_share_error_over_tolerance_is_rejected(self):
        for sign in (1, -1):
            with self.subTest(sign=sign):
                error = self.share_error(sign * 1.01 * INKIND.BLS_IDENTITY_TOLERANCE_DOLLARS)
                with self.assertRaisesRegex(
                    ValueError,
                    re.escape("the Other-separate terms reproduce each share BLS publishes within $0.00001 in 2024"),
                ):
                    self.load_edited(self.set_internet_share_error(error))

    def test_an_other_separate_share_error_under_tolerance_is_accepted(self):
        """An error just inside the bound, and larger than every other row's,
        passes, so the bound and not some other check decides."""
        error = self.share_error(0.99 * INKIND.BLS_IDENTITY_TOLERANCE_DOLLARS)
        inputs = self.load_edited(self.set_internet_share_error(error))
        errors = inputs["components"]["bls"]["years"]["2024"]["checks"]["other_separate_share_error"]
        self.assertEqual(errors["internet"], error)
        self.assertTrue(all(abs(value) < error for name, value in errors.items() if name != "internet"))


def load_resealed(edits):
    """Load a copy of data/inkind after ``edits``, a map from receipt name to
    a function that edits that receipt's parsed JSON, with every hash that
    records a receipt updated: the receipts that name it, the provenance
    record and the manifest."""
    with tempfile.TemporaryDirectory(prefix="inkind-resealed-") as temp:
        data = Path(temp)
        for name in (*INKIND.INKIND_FILES, "SHA256SUMS"):
            shutil.copyfile(REPO / "data/inkind" / name, data / name)
        receipts = {
            name: json.loads((data / name).read_text())
            for name in (INKIND.REPLICATION, INKIND.COMPONENTS, INKIND.UNCERTAINTY)
        }
        for name, edit in edits.items():
            edit(receipts[name])

        def write(name):
            (data / name).write_text(json.dumps(receipts[name]))
            return hashlib.sha256((data / name).read_bytes()).hexdigest()

        replication = write(INKIND.REPLICATION)
        receipts[INKIND.COMPONENTS]["inputs"]["replication_receipt"]["sha256"] = replication
        components = write(INKIND.COMPONENTS)
        receipts[INKIND.UNCERTAINTY]["inputs"]["replication_receipt"]["sha256"] = replication
        receipts[INKIND.UNCERTAINTY]["inputs"]["components_receipt"]["sha256"] = components
        write(INKIND.UNCERTAINTY)
        provenance = json.loads((data / INKIND.PROVENANCE).read_text())
        for name in receipts:
            provenance["artifacts"][f"data/inkind/{name}"]["sha256"] = hashlib.sha256(
                (data / name).read_bytes()
            ).hexdigest()
        (data / INKIND.PROVENANCE).write_text(json.dumps(provenance))
        (data / "SHA256SUMS").write_text(
            "".join(
                f"{hashlib.sha256((data / name).read_bytes()).hexdigest()}  data/inkind/{name}\n"
                for name in INKIND.INKIND_FILES
            )
        )
        return INKIND.load_inkind(data, REPO / "data/current")


class HomeInternetReceiptChecks(unittest.TestCase):
    """load_inkind's checks on the receipts' schemas, stages and home
    internet settings, run on resealed copies so that only the check under
    test can fail."""

    REPLICATION_LABEL = re.escape("replication receipt schema 2 with its three stages")
    UNCERTAINTY_LABEL = re.escape("replicate receipt schema 5 with home internet")
    INTERNET_LABEL = re.escape("home internet from UCC 690114, priced with CUUR0000SEEE03, in FCSUti")

    def test_module_reads_the_three_stage_schemas(self):
        self.assertEqual(
            (INKIND.REPLICATION_SCHEMA, INKIND.COMPONENTS_SCHEMA, INKIND.UNCERTAINTY_SCHEMA), (2, 5, 5)
        )
        self.assertEqual(INKIND.STAGES, ("without_home_internet", "without_in_kind", "with_in_kind"))
        self.assertEqual((INKIND.INTERNET_UCC, INKIND.INTERNET_CPI_SERIES), (690114, "CUUR0000SEEE03"))

    def test_resealed_copy_loads(self):
        """The helper alone changes nothing a check reads."""
        inputs = load_resealed({})
        self.assertEqual(inputs["replication"]["schema_version"], INKIND.REPLICATION_SCHEMA)

    def test_replication_schema_1_is_rejected(self):
        def edit(replication):
            replication["schema_version"] = 1

        with self.assertRaisesRegex(ValueError, self.REPLICATION_LABEL):
            load_resealed({INKIND.REPLICATION: edit})

    def test_our_imputed_terms_must_leave_home_internet_out(self):
        """Count the FCSUti run's home internet, with its part of the Other
        share, among its renter terms, and restate every figure the receipt
        derives from those terms, so only their rebuild from the band means
        can fail."""
        ratio = 1 + INKIND.inkind_figures(load_resealed({}))["cpi_u_growth"] / 100

        def edit(components):
            run = components["runs"]["fcsuti"]
            spread = run["growth_2022_2025"]["by_tenure"]["renter"]["other_spread"]
            terms = spread["imputed_term_dollars"]
            for year in terms:
                internet = run["years"][year]["with_in_kind"]["band"]["pooled"]["internet"]
                terms[year] += INKIND.ANCHOR_SHARE * 1.2 * internet
            with22, with25 = (run["years"][year]["with_in_kind"]["thresholds"]["renter"] for year in ("2022", "2025"))
            spread["imputed_share_of_growth_beyond_cpi_u_percent"] = (
                100 * (terms["2025"] - ratio * terms["2022"]) / (with25 - ratio * with22)
            )
            without = 100 * ((with25 - terms["2025"]) / (with22 - terms["2022"]) - 1)
            spread["growth_without_imputed_terms_less_bls_points"] += without - spread["growth_without_imputed_terms"]
            spread["growth_without_imputed_terms"] = without

        with self.assertRaisesRegex(
            ValueError, re.escape("our imputed terms rebuild from the band means 2022 fcsuti renter")
        ):
            INKIND.inkind_figures(load_resealed({INKIND.COMPONENTS: edit}))

    def test_a_replication_year_missing_a_stage_is_rejected(self):
        for stage in INKIND.STAGES:
            with self.subTest(stage=stage):

                def edit(replication):
                    del replication["results"]["2024"][stage]

                with self.assertRaisesRegex(ValueError, self.REPLICATION_LABEL):
                    load_resealed({INKIND.REPLICATION: edit})

    def test_earlier_replicate_schemas_are_rejected(self):
        for version in range(1, 5):
            with self.subTest(version=version):

                def edit(uncertainty, version=version):
                    uncertainty["schema_version"] = version

                with self.assertRaisesRegex(ValueError, self.UNCERTAINTY_LABEL):
                    load_resealed({INKIND.UNCERTAINTY: edit})

    def test_changed_internet_settings_are_rejected(self):
        """Another item code, price series, target, or CPI input in any
        receipt breaks the home internet check."""
        cases = {
            "receipt UCC": (INKIND.REPLICATION, lambda r: r["home_internet"].update(ucc=690116)),
            "year UCC": (INKIND.REPLICATION, lambda r: r["results"]["2023"]["home_internet"].update(ucc=690116)),
            "year series": (
                INKIND.REPLICATION,
                lambda r: r["results"]["2023"]["home_internet"].update(cpi_series="CUUR0000SEEE01"),
            ),
            "year target": (INKIND.REPLICATION, lambda r: r["results"]["2023"]["home_internet"].update(enters="su")),
            "component CPI input": (
                INKIND.COMPONENTS,
                lambda c: c["inputs"]["internet_cpi"].update(sha256="0" * 64),
            ),
        }
        for name, (receipt, edit) in cases.items():
            with self.subTest(case=name):
                with self.assertRaisesRegex(ValueError, self.INTERNET_LABEL):
                    load_resealed({receipt: edit})

    def test_replicate_receipt_must_price_internet_with_the_same_input(self):
        def edit(uncertainty):
            uncertainty["inputs"]["internet_cpi"]["sha256"] = "0" * 64

        with self.assertRaisesRegex(ValueError, "uncertainty receipt reads the replication receipt's raw inputs"):
            load_resealed({INKIND.UNCERTAINTY: edit})

    def test_out_of_pocket_stage_must_match_the_retrospective_replication(self):
        """The stage without home internet or benefits must equal data/current
        to the bit: a cent's difference fails."""

        def edit(replication):
            replication["results"]["2022"]["without_home_internet"]["renter"] += 0.01

        with self.assertRaisesRegex(ValueError, "out-of-pocket threshold 2022 renter"):
            load_resealed({INKIND.REPLICATION: edit})

    def test_stage_effects_must_follow_from_the_thresholds(self):
        cases = {
            "home_internet_dollars": "home internet stage 2023 owner_without_mortgage",
            "home_internet_percent": "home internet lift 2023 owner_without_mortgage",
            "in_kind_dollars": "in-kind stage 2023 owner_without_mortgage",
            "in_kind_percent": "in-kind stage lift 2023 owner_without_mortgage",
        }
        for field, label in cases.items():
            with self.subTest(field=field):

                def edit(replication):
                    replication["results"]["2023"]["stage_effects"][field]["owner_without_mortgage"] += 0.01

                with self.assertRaisesRegex(ValueError, re.escape(label)):
                    load_resealed({INKIND.REPLICATION: edit})


class MethodEvidenceTests(unittest.TestCase):
    """Change the parsed receipts directly, bypassing the independent byte pins."""

    @classmethod
    def setUpClass(cls):
        data = REPO / "data/inkind"
        inputs = INKIND.load_inkind(data, REPO / "data/current")
        cls.components = inputs["components"]
        cls.replication = inputs["replication"]
        cls.uncertainty = inputs["uncertainty"]
        cls.manifest = {name: sha for sha, name in map(str.split, (data / "SHA256SUMS").read_text().splitlines())}

    def check_rules(self):
        INKIND._check_item_level(self.components, self.replication, self.uncertainty)

    def test_internet_and_share_sources_are_pinned_even_when_receipts_agree(self):
        from contextlib import ExitStack

        for path in (
            "spm_calculator/ce_internet.py", "spm_calculator/ce_bls_shares.py",
            "spm_calculator/equivalence_scale.py", "scripts/compare_ce_inkind_bls_shares.py",
        ):
            with self.subTest(path=path), ExitStack() as stack:
                for receipt in (self.replication, self.components, self.uncertainty):
                    if path in receipt["code_sha256"]:
                        stack.enter_context(patch.dict(receipt["code_sha256"], {path: "0" * 64}))
                with self.assertRaisesRegex(ValueError, "source " + re.escape(path)):
                    self.check_rules()

    def test_internet_source_and_annualization(self):
        internet = self.replication["home_internet"]
        for key, value in (("mtbi", "different quarter"), ("annualization", "six-month cost times two")):
            with self.subTest(key=key), patch.dict(internet, {key: value}):
                with self.assertRaisesRegex(ValueError, "MTBI source and annualization"):
                    self.check_rules()

    def test_bls_row_selection_and_equal_dollars(self):
        for year, wrong in (("2024", "internet_total_row"), ("2025", "internet_oop_row")):
            checks = self.components["bls"]["years"][year]["checks"]
            with self.subTest(year=year), patch.dict(checks, internet_row=wrong):
                with self.assertRaisesRegex(ValueError, f"BLS shared internet row {year}"):
                    self.check_rules()
        with patch.dict(checks["shared_component_spread_dollars"], internet=0.01):
            with self.assertRaisesRegex(ValueError, "BLS shared internet row 2025"):
                self.check_rules()

    def test_published_definition_removals(self):
        check = self.components["definition_check"]["2023"]
        for field, key, value in (
            ("units_with_amount_removed", "vacation_utilities", 0),
            ("units_with_amount_removed", "vacation_home_principal", 0),
            ("units_with_negative_amount", "vacation_utilities", 1),
            ("units_with_negative_amount", "vacation_home_principal", 1),
            ("units_with_negative_amount", "meals_as_pay", 1),
            ("units_with_utilities_below_zero", "after", 1),
        ):
            with self.subTest(field=field, key=key), patch.dict(check[field], {key: value}):
                with self.assertRaisesRegex(ValueError, "vacation-home removals 2023"):
                    self.check_rules()

    def test_published_definition_limitations(self):
        original = self.components["limitations"]
        for old, new, message in (
            ("250913 and 250914", "250912 and 250914", "retained vacation-home fuels"),
            ("250913 and 250914", "250913 and 250915", "retained vacation-home fuels"),
            ("250914 stays for renters too)", "250914 stays for renters too), plus 250915",
             "retained vacation-home fuels"),
            ("they keep whatever shelter", "they drop whatever shelter", "retained vacation-home fuels"),
            ("vacation-home utility summaries leave out", "vacation-home utility summaries include",
             "retained vacation-home fuels"),
            ("250914 stays for renters", "250914 leaves for renters", "retained vacation-home fuels"),
            ("hold 190904 in FMLI", "hold 190905 in FMLI", "summary and item-level food"),
            ("80 percent, inside GROCER", "90 percent, inside GROCER", "summary and item-level food"),
            ("inside GROCER, from 2024Q2", "inside GROCER, from 2024Q1", "summary and item-level food"),
            ("stay for every tenure", "leave for every tenure", "cross-tenure rule"),
        ):
            edited = [line.replace(old, new) for line in original]
            with self.subTest(old=old, new=new), patch.dict(self.components, limitations=edited):
                self.assertNotEqual(edited, original)
                with self.assertRaisesRegex(ValueError, message):
                    self.check_rules()

    def test_every_cumulative_stage_uses_its_reported_food_and_utility_rules(self):
        stages = self.components["item_level"]["cumulative"]["stages"]
        with patch.dict(stages, broad="the fcsuti_item_level run"):
            with self.assertRaisesRegex(ValueError, "cumulative stage settings"):
                self.check_rules()
        for name, stage in stages.items():
            if name == "broad":
                continue
            steps = stage["item_steps"]
            wrong = "fmli" if name == "food_at_home" else "from_2024q2"
            with self.subTest(stage=name, rule="food"), patch.dict(steps, food_at_home=wrong):
                with self.assertRaisesRegex(ValueError, f"cumulative food at home {name}"):
                    self.check_rules()
            wrong = "garner2021" if steps["renter_utilities"] == "current_only" else "current_only"
            with self.subTest(stage=name, rule="utilities"), patch.dict(steps, renter_utilities=wrong):
                with self.assertRaisesRegex(ValueError, f"cumulative renters' utilities {name}"):
                    self.check_rules()
            for field in ("former_home", "other_property"):
                with self.subTest(stage=name, rule=field), patch.dict(steps, {field: not steps[field]}):
                    with self.assertRaisesRegex(ValueError, f"cumulative current residence {name}"):
                        self.check_rules()

    def test_joint_steps_precede_the_final_food_change(self):
        stages = self.components["item_level"]["cumulative"]["stages"]
        for name, group, field, wrong in (
            ("home_equity", "item_steps", "cross_tenure", True),
            ("cross_tenure", "item_steps", "cross_tenure", False),
            ("current_residence", "sample_policy", "tenure5", "owner_without_mortgage"),
            ("sample", "sample_policy", "unit_rule", "fmli"),
            ("sample", "sample_policy", "tenure5", "exclude"),
        ):
            with self.subTest(stage=name, field=field), patch.dict(stages[name][group], {field: wrong}):
                with self.assertRaisesRegex(ValueError, "cumulative"):
                    self.check_rules()

    def test_cross_tenure_current_home_exception_in_documented_rules(self):
        rule = "Owners' rent and renter utilities; renters' owned-home items"
        row, = [r for r in INKIND.replication_text.TABLE1_ROWS if r["rule"] == rule]
        self.assertEqual(row["main"], "Excluded unless coded as the current home")
        with patch.dict(row, main="Excluded"):
            with self.assertRaisesRegex(ValueError, "item rules at spm_calculator/ce_detailed_items"):
                self.check_rules()
        steps = self.components["item_level"]["item_steps"]
        for field, value in (
            ("cross_tenure", False), ("current_residence", False), ("no_property_code", "cross_tenure"),
            ("rent_free_unowned", "other_property"),
        ):
            with self.subTest(field=field), patch.dict(steps, {field: value}):
                with self.assertRaisesRegex(ValueError, "cross-tenure rule and current-home exception"):
                    INKIND._check_definitions(self.components, self.replication, self.uncertainty)

    def test_package_draws_match_even_if_imputation_mean_is_unchanged(self):
        row = self.replication["results"]["2025"]
        draws = row["with_in_kind_by_implicate"]
        self.assertNotEqual(draws[0], draws[1])
        swapped = [draws[1], draws[0], *draws[2:]]
        with patch.dict(row, with_in_kind_by_implicate=swapped):
            with self.assertRaisesRegex(ValueError, "imputation receipt implicate 0, package 2025"):
                INKIND._check_uncertainty_receipt(
                    self.uncertainty, self.replication, self.components, self.manifest
                )

    def test_written_maximum_with_zero_residual_and_unchanged_excess(self):
        check = self.components["item_level"]["written_stage_check"]["2025"]
        for part in ("clothing", "internet", "telephone", "utilities"):
            self.assertEqual(check["largest_unit_residual_dollars"][part], 0)
            self.assertLessEqual(check["largest_unit_excess_over_bound_dollars"][part], 0)
            with self.subTest(part=part), patch.dict(check["largest_unit_error_dollars"], {part: 1.0}):
                with self.assertRaisesRegex(ValueError, f"written stage {part} 2025"):
                    self.check_rules()

    def test_method_claims_reject_changed_rules_in_their_sections(self):
        from test_paper_guard import guard_function

        stated = guard_function(
            "stated", has_number=guard_function("has_number", bounded=guard_function("bounded")),
            normalized=guard_function("normalized"), phrase_misses=[],
        )
        claims = INKIND.method_claims(self.components)
        paper = (REPO / "paper/index.qmd").read_text()
        sections = dict(re.findall(r"^#+ .*?\{#sec-([\w-]+)[^}]*\}\n([\s\S]*?)(?=^#+ |\Z)", paper, re.M))
        for section, original, wrong in (
            ("definitions", "since April 2023", "since April 2024"),
            ("definitions", "BLS derives food at home as 80", "BLS derives food at home as 90"),
            ("unit", "q(1,2)=2.3", "q(1,2)=2.4"),
            ("unit", "1.41, & A=2", "1.42, & A=2"),
            ("unit", "$e(2,0)=1.41$", "$e(2,0)=1.42$"),
            ("unit", "$e(2,0)=1.41$", "$q(2,0)=1.41$"),
            ("items", "For every unit but rent-free ones", "For every unit"),
            ("items", "Unless a record's property code", "If a record's property code"),
            ("items", "we also remove what owners", "we also keep what owners"),
            ("items", "neither to rent-free units nor", "both to rent-free units and"),
            ("items", "four housing items", "five housing items"),
            ("items", "the CE added in 2024Q2", "the CE added in 2024Q1"),
            ("items", "as 80 percent of UCC", "as 99999 percent of UCC"),
            ("items", "190904 at full value", "190904 at half value"),
            ("items", "UCC 360110", "UCC 360120"),
            ("items", "From 2021Q2", "From 2021Q3"),
            ("items", "2025Q1 with the 2024 groupings", "2025Q1 with the 2025 groupings"),
            ("benefits", "UCC 690114", "UCC 690116"),
            ("benefits", "three-month total", "six-month total"),
            ("benefits", "total by four", "total by two"),
            ("benefits", "outside shelter", "inside shelter"),
            ("benefits", "expenditures to FCSUti", "expenditures to utilities"),
            ("terms", '"OOP Internet" through 2024', '"OOP Internet" through 2023'),
            ("terms", '"Total Internet Share" in 2025', '"OOP Internet" in 2025'),
            ("terms", "subtract them", "add them"),
            ("terms", "row less the tenure's", "row plus the tenure's"),
            ("terms", "subsidy less the tenure's", "subsidy plus the tenure's"),
            ("terms", r"\$0.00001", r"\$0.001"),
            ("published-run", "we remove rent", "we keep rent"),
            ("published-run", "mortgage principal and utilities", "mortgage principal alone"),
            ("published-run", "owners' summaries for owned and rented", "owners' summaries for rented"),
            ("published-run", "renters' summaries for rented ones alone", "renters' summaries for both"),
            ("published-run", "250913", "250912"),
            ("published-run", "250914", "250915"),
            ("published-run", "utility summaries omit", "utility summaries include"),
            ("published-run", "we also keep those fuels", "we also drop those fuels"),
            ("published-run", "From 2024Q2, we take", "From 2024Q1, we take"),
            ("published-run", "80 percent of FMLI", "90 percent of FMLI"),
            ("published-run", "which includes UCC 190904", "which excludes UCC 190904"),
            ("path", "From the written-definition stage", "From the broad stage"),
            ("path", "we restrict them to", "we exclude them from"),
            ("path", "At every stage before the last", "At every stage including the last"),
            ("path", "from 2024Q2 as 80", "from 2024Q1 as 80"),
            ("path", "80 percent of FMLI", "90 percent of FMLI"),
            ("path", "which includes UCC 190904", "which includes UCC 190905"),
        ):
            with self.subTest(original=original):
                text = " ".join(sections[section].split())
                self.assertEqual(text.count(original), 1)
                self.assertTrue(all(stated(token, text, phrase) for token, phrase in claims[section]))
                edited = text.replace(original, wrong)
                self.assertFalse(all(stated(token, edited, phrase) for token, phrase in claims[section]))


class GrowthAccountingProperties(unittest.TestCase):
    """The split of BLS's 2022-2025 growth beyond CPI-U into the FCSUti
    index's part, the imputed benefits' part and out-of-pocket spending's
    part, checked on random thresholds and on the committed receipts."""

    @staticmethod
    def synthetic(rng, cpi=None, price=None):
        cpi = rng.uniform(1.0, 1.2) if cpi is None else cpi
        price = cpi + rng.uniform(0.001, 0.1) if price is None else price
        b22, b25, i22, i25 = {}, {}, {}, {}
        for tenure in TENURES:
            b22[tenure] = rng.uniform(20_000, 50_000)
            i22[tenure] = rng.uniform(0, 0.1 * b22[tenure])
            i25[tenure] = cpi * i22[tenure] + rng.uniform(1, 800)
            b25[tenure] = price * (b22[tenure] - i22[tenure]) + rng.uniform(1, 6000) + i25[tenure]
        share = {t: 100 * (i25[t] - cpi * i22[t]) / (b25[t] - cpi * b22[t]) for t in TENURES}
        components = {
            "bls": {
                "years": {"2022": {"published_thresholds": b22}, "2025": {"published_thresholds": b25}},
                "growth_2022_2025": {
                    "by_tenure": {
                        t: {
                            "other_spread": {
                                "imputed_term_dollars": {"2022": i22[t], "2025": i25[t]},
                                "imputed_share_of_growth_beyond_cpi_u_percent": share[t],
                            }
                        }
                        for t in TENURES
                    }
                },
            }
        }
        figures = {"bls": {t: {"imputed_share_beyond_cpi_u": share[t]} for t in TENURES}}
        return figures, components, cpi, price

    def test_parts_sum_to_growth_beyond_cpi(self):
        rng = random.Random(20261111)
        for _ in range(DRAWS):
            figures, components, cpi, price = self.synthetic(rng)
            split = INKIND._growth_accounting(figures, components, cpi, price)
            for tenure in TENURES:
                part = split[tenure]
                b22 = components["bls"]["years"]["2022"]["published_thresholds"][tenure]
                b25 = components["bls"]["years"]["2025"]["published_thresholds"][tenure]
                self.assertTrue(math.isclose(part["excess"], 100 * (b25 / b22 - cpi), rel_tol=1e-9))
                self.assertTrue(
                    math.isclose(
                        part["prices"] + part["benefits"] + part["out_of_pocket"], part["excess"], rel_tol=1e-9
                    )
                )
                self.assertTrue(math.isclose(sum(part["shares"].values()), 100, rel_tol=1e-9))
                self.assertTrue(all(value > 0 for value in part["shares"].values()))

    def test_index_on_the_benefits_moves_only_the_index_lead_on_their_terms(self):
        """Applying the index's lead to the benefits' terms too keeps the
        sum and the out-of-pocket part, and moves exactly
        (phi - pi) I22 / B22 from the benefits' part to the prices' part."""
        rng = random.Random(20261112)
        for _ in range(DRAWS):
            figures, components, cpi, price = self.synthetic(rng)
            split = INKIND._growth_accounting(figures, components, cpi, price)
            for tenure in TENURES:
                part = split[tenure]
                alt = part["index_on_benefits_shares"]
                b22 = components["bls"]["years"]["2022"]["published_thresholds"][tenure]
                spread = components["bls"]["growth_2022_2025"]["by_tenure"][tenure]["other_spread"]
                i22 = spread["imputed_term_dollars"]["2022"]
                moved = 100 * 100 * (price - cpi) * i22 / b22 / part["excess"]
                self.assertTrue(math.isclose(sum(alt.values()), 100, rel_tol=1e-9))
                self.assertTrue(
                    math.isclose(alt["out_of_pocket"], part["shares"]["out_of_pocket"], rel_tol=1e-9, abs_tol=1e-9)
                )
                self.assertTrue(math.isclose(part["shares"]["benefits"] - alt["benefits"], moved, abs_tol=1e-9))
                self.assertTrue(math.isclose(alt["prices"] - part["shares"]["prices"], moved, abs_tol=1e-9))
                self.assertTrue(
                    math.isclose(alt["prices"], 100 * 100 * (price - cpi) / part["excess"], rel_tol=1e-9)
                )

    def test_split_does_not_depend_on_the_dollar_unit(self):
        rng = random.Random(7)
        for _ in range(200):
            figures, components, cpi, price = self.synthetic(rng)
            scale = rng.uniform(0.01, 100)
            scaled = json.loads(json.dumps(components))
            for year in ("2022", "2025"):
                for tenure in TENURES:
                    scaled["bls"]["years"][year]["published_thresholds"][tenure] *= scale
                    spread = scaled["bls"]["growth_2022_2025"]["by_tenure"][tenure]["other_spread"]
                    spread["imputed_term_dollars"][year] *= scale
            base = INKIND._growth_accounting(figures, components, cpi, price)
            other = INKIND._growth_accounting(figures, scaled, cpi, price)
            for tenure in TENURES:
                for name in ("excess", "prices", "benefits", "out_of_pocket"):
                    self.assertTrue(math.isclose(base[tenure][name], other[tenure][name], rel_tol=1e-9))

    def test_a_misstated_share_is_rejected(self):
        figures, components, cpi, price = self.synthetic(random.Random(3))
        figures["bls"]["renter"]["imputed_share_beyond_cpi_u"] += 0.01
        with self.assertRaisesRegex(ValueError, "accounting's benefit share renter"):
            INKIND._growth_accounting(figures, components, cpi, price)

    def test_a_misstated_receipt_share_is_rejected(self):
        """The benefits' share must also match the one the component receipt
        records under ``other_spread``."""
        figures, components, cpi, price = self.synthetic(random.Random(3))
        components["bls"]["growth_2022_2025"]["by_tenure"]["renter"]["other_spread"][
            "imputed_share_of_growth_beyond_cpi_u_percent"
        ] += 0.01
        with self.assertRaisesRegex(
            ValueError, "accounting's benefit share matches the receipt's, Other spread renter"
        ):
            INKIND._growth_accounting(figures, components, cpi, price)

    def test_a_part_below_zero_is_rejected(self):
        figures, components, cpi, price = self.synthetic(random.Random(4))
        spread = components["bls"]["growth_2022_2025"]["by_tenure"]["renter"]["other_spread"]
        terms = spread["imputed_term_dollars"]
        terms["2025"] = 0.5 * cpi * terms["2022"]
        b22 = components["bls"]["years"]["2022"]["published_thresholds"]["renter"]
        b25 = components["bls"]["years"]["2025"]["published_thresholds"]["renter"]
        share = 100 * (terms["2025"] - cpi * terms["2022"]) / (b25 - cpi * b22)
        figures["bls"]["renter"]["imputed_share_beyond_cpi_u"] = share
        spread["imputed_share_of_growth_beyond_cpi_u_percent"] = share
        with self.assertRaisesRegex(ValueError, "accounting parts positive renter"):
            INKIND._growth_accounting(figures, components, cpi, price)

    def test_committed_split_matches_the_receipts_directly(self):
        """A second reading of the receipts, with no code shared with the
        module beyond loading them, gives the same parts."""
        inputs = INKIND.load_inkind(REPO / "data/inkind", REPO / "data/current")
        figures = INKIND.inkind_figures(inputs)
        components = inputs["components"]
        cpi = components["inputs"]["cpi"]["cpi_u_ratio_2022_2025"]
        price = inputs["replication"]["decompositions"]["2022-2025"]["bls_price_factor"]
        for tenure in TENURES:
            b22 = components["bls"]["years"]["2022"]["published_thresholds"][tenure]
            b25 = components["bls"]["years"]["2025"]["published_thresholds"][tenure]
            terms = components["bls"]["growth_2022_2025"]["by_tenure"][tenure]["other_spread"]["imputed_term_dollars"]
            out_of_pocket_growth = (b25 - terms["2025"]) / (b22 - terms["2022"])
            part = figures["accounting"][tenure]
            self.assertTrue(
                math.isclose(part["out_of_pocket"], 100 * (out_of_pocket_growth - price) * (1 - terms["2022"] / b22))
            )
            self.assertTrue(math.isclose(part["prices"] / (1 - terms["2022"] / b22), 100 * (price - cpi)))
            self.assertTrue(
                math.isclose(part["shares"]["benefits"], figures["bls"][tenure]["imputed_share_beyond_cpi_u"])
            )


class OtherSeparateAccountingProperties(unittest.TestCase):
    """The split with BLS's Other share kept separate: the benefits' part
    counts their five share rows, s times school lunch and WIC at equal
    dollars and s times each tenure's LIHEAP, rental assistance and
    broadband subsidy, and the Other share joins the rest."""

    CPI, PRICE = 1.10, 1.14

    def synthetic(self, rng):
        """Bands for 2022 and 2025 with the tenure-specific benefits pooled
        under the tenure mix, as BLS's workbook gives them, and thresholds
        from BLS's identity. Out-of-pocket spending grows 25 percent and
        each benefit 15 to 60 percent, so every part of either split is
        positive. The receipt block records both accountings: the terms
        with the Other share spread, and the five rows with it kept
        separate, each with its share of growth beyond CPI-U."""
        weights = [rng.random() + 1e-6 for _ in TENURES]
        mix = {tenure: weight / sum(weights) for tenure, weight in zip(TENURES, weights)}
        shared_oop = rng.uniform(5000, 20000)
        su_oop = {tenure: rng.uniform(5000, 25000) for tenure in TENURES}
        by_tenure = {
            tenure: {name: rng.uniform(0, 3000) for name in ("liheap", "rental_assistance")} | {
                "broadband": rng.uniform(0, 30)
            }
            for tenure in TENURES
        }
        shared = {name: rng.uniform(0, 1500) for name in ("nslp", "wic")}
        years, terms, rows = {}, {tenure: {} for tenure in TENURES}, {tenure: {} for tenure in TENURES}
        for year, oop_growth in (("2022", 1.0), ("2025", 1.25)):
            growth = {name: 1.0 if year == "2022" else rng.uniform(1.15, 1.6) for name in ALL_IMPUTED}
            tenure_means = {
                tenure: {name: value * growth[name] for name, value in means.items()}
                for tenure, means in by_tenure.items()
            }
            pooled = {name: value * growth[name] for name, value in shared.items()}
            for name in ("liheap", "rental_assistance", "broadband"):
                pooled[name] = sum(mix[tenure] * tenure_means[tenure][name] for tenure in TENURES)
            band = {"tenure_mix": mix, "pooled": pooled, "by_tenure": tenure_means}
            published = thresholds(
                band, oop_growth * shared_oop, {t: oop_growth * v for t, v in su_oop.items()}, ALL_IMPUTED
            )
            for tenure, value in INKIND._imputed_terms(band, ALL_IMPUTED).items():
                terms[tenure][year] = value
                # BLS's five rows: s times school lunch and WIC at equal
                # dollars and the tenure's own LIHEAP, rental assistance and
                # broadband subsidy.
                rows[tenure][year] = 0.82 * (
                    pooled["nslp"]
                    + pooled["wic"]
                    + sum(tenure_means[tenure][name] for name in ("liheap", "rental_assistance", "broadband"))
                )
            years[year] = {
                "band": band,
                "published_thresholds": published,
                "imputed_total": sum(pooled[name] for name in ALL_IMPUTED),
            }

        def accounting(dollars, tenure):
            b22 = years["2022"]["published_thresholds"][tenure]
            b25 = years["2025"]["published_thresholds"][tenure]
            return {
                "imputed_term_dollars": dollars,
                "imputed_share_of_growth_beyond_cpi_u_percent": 100
                * (dollars["2025"] - self.CPI * dollars["2022"])
                / (b25 - self.CPI * b22),
            }

        return {
            "bls": {
                "years": years,
                "growth_2022_2025": {
                    "by_tenure": {
                        tenure: {
                            "other_spread": accounting(terms[tenure], tenure),
                            "other_separate": accounting(rows[tenure], tenure),
                        }
                        for tenure in TENURES
                    }
                },
            }
        }

    def test_parts_sum_to_the_same_growth_beyond_cpi(self):
        rng = random.Random(20261113)
        for _ in range(DRAWS // 4):
            components = self.synthetic(rng)
            separate = INKIND._growth_accounting_other_separate(components, self.CPI, self.PRICE)
            for tenure in TENURES:
                part = separate[tenure]
                years = components["bls"]["years"]
                b22 = years["2022"]["published_thresholds"][tenure]
                b25 = years["2025"]["published_thresholds"][tenure]
                self.assertTrue(math.isclose(part["excess"], 100 * (b25 / b22 - self.CPI), rel_tol=1e-9))
                self.assertTrue(
                    math.isclose(part["prices"] + part["benefits"] + part["out_of_pocket"], part["excess"], rel_tol=1e-9)
                )
                self.assertTrue(math.isclose(sum(part["shares"].values()), 100, rel_tol=1e-9))

    def test_rows_equal_the_identity_without_the_other_row(self):
        """Differential: a tenure's benefit rows are the threshold change from
        adding the benefits, less their 0.2 share of FCSUti, with that
        tenure's broadband subsidy in place of the band's."""
        rng = random.Random(20261114)
        for _ in range(DRAWS // 4):
            components = self.synthetic(rng)
            for year in ("2022", "2025"):
                band = components["bls"]["years"][year]["band"]
                rows = INKIND._benefit_rows(band)
                shared_oop, su_oop = 10_000.0, {tenure: 12_000.0 for tenure in TENURES}
                change = {
                    tenure: thresholds(band, shared_oop, su_oop, ALL_IMPUTED)[tenure]
                    - thresholds(band, shared_oop, su_oop, ())[tenure]
                    for tenure in TENURES
                }
                total = components["bls"]["years"][year]["imputed_total"]
                for tenure in TENURES:
                    expected = change[tenure] - 0.82 * (
                        0.2 * total + band["pooled"]["broadband"] - band["by_tenure"][tenure]["broadband"]
                    )
                    self.assertTrue(math.isclose(rows[tenure], expected, rel_tol=1e-9, abs_tol=1e-9), tenure)

    def test_rows_fall_short_of_the_terms(self):
        """Keeping the Other share separate lowers each tenure's benefits'
        part, since the rows leave out their 0.2 share of FCSUti."""
        rng = random.Random(20261115)
        for _ in range(DRAWS // 4):
            components = self.synthetic(rng)
            by_tenure = components["bls"]["growth_2022_2025"]["by_tenure"]
            terms = {tenure: by_tenure[tenure]["other_spread"]["imputed_term_dollars"] for tenure in TENURES}
            figures = {
                "bls": {
                    tenure: {
                        "imputed_share_beyond_cpi_u": INKIND._three_parts(
                            components["bls"]["years"]["2022"]["published_thresholds"][tenure],
                            components["bls"]["years"]["2025"]["published_thresholds"][tenure],
                            terms[tenure]["2022"],
                            terms[tenure]["2025"],
                            self.CPI,
                            self.PRICE,
                            tenure,
                        )["shares"]["benefits"]
                    }
                    for tenure in TENURES
                }
            }
            spread = INKIND._growth_accounting(figures, components, self.CPI, self.PRICE)
            separate = INKIND._growth_accounting_other_separate(components, self.CPI, self.PRICE)
            for tenure in TENURES:
                self.assertLess(separate[tenure]["benefits"], spread[tenure]["benefits"])
                self.assertGreater(separate[tenure]["prices"], spread[tenure]["prices"])

    def test_a_changed_tenure_row_is_rejected(self):
        components = self.synthetic(random.Random(5))
        components["bls"]["years"]["2025"]["band"]["by_tenure"]["renter"]["broadband"] += 1
        with self.assertRaisesRegex(ValueError, "band mean of broadband pools the tenures' means 2025"):
            INKIND._growth_accounting_other_separate(components, self.CPI, self.PRICE)

    def test_a_changed_shared_row_is_rejected(self):
        """A shared row moved in the band and in the receipt's
        ``other_separate`` dollars alike, but not in its ``other_spread``
        terms or imputed total, breaks the shortfall tie."""
        components = self.synthetic(random.Random(6))
        components["bls"]["years"]["2022"]["band"]["pooled"]["nslp"] += 1
        for tenure in TENURES:
            separate = components["bls"]["growth_2022_2025"]["by_tenure"][tenure]["other_separate"]
            separate["imputed_term_dollars"]["2022"] += 0.82
        with self.assertRaisesRegex(ValueError, "benefit rows fall short of the benefits' terms by their Other share 2022"):
            INKIND._growth_accounting_other_separate(components, self.CPI, self.PRICE)

    def test_a_changed_shared_row_in_the_band_alone_is_rejected(self):
        components = self.synthetic(random.Random(6))
        components["bls"]["years"]["2022"]["band"]["pooled"]["nslp"] += 1
        with self.assertRaisesRegex(ValueError, "benefit rows match the receipt's 2022 owner_with_mortgage"):
            INKIND._growth_accounting_other_separate(components, self.CPI, self.PRICE)

    def test_changed_receipt_rows_are_rejected(self):
        """The ``other_separate`` dollars the receipt records must equal the
        five rows rebuilt from its band."""
        for year in ("2022", "2025"):
            with self.subTest(year=year):
                components = self.synthetic(random.Random(7))
                separate = components["bls"]["growth_2022_2025"]["by_tenure"]["renter"]["other_separate"]
                separate["imputed_term_dollars"][year] += 0.01
                with self.assertRaisesRegex(ValueError, f"benefit rows match the receipt's {year} renter"):
                    INKIND._growth_accounting_other_separate(components, self.CPI, self.PRICE)

    def test_a_misstated_receipt_share_is_rejected(self):
        components = self.synthetic(random.Random(8))
        components["bls"]["growth_2022_2025"]["by_tenure"]["renter"]["other_separate"][
            "imputed_share_of_growth_beyond_cpi_u_percent"
        ] += 0.01
        with self.assertRaisesRegex(
            ValueError, "accounting's benefit share matches the receipt's, Other separate renter"
        ):
            INKIND._growth_accounting_other_separate(components, self.CPI, self.PRICE)

    def test_committed_split_matches_the_receipt_directly(self):
        """A second reading of the component receipt, with no code shared
        with the module beyond loading it."""
        inputs = INKIND.load_inkind(REPO / "data/inkind", REPO / "data/current")
        figures = INKIND.inkind_figures(inputs)
        components = inputs["components"]
        cpi = components["inputs"]["cpi"]["cpi_u_ratio_2022_2025"]
        price = inputs["replication"]["decompositions"]["2022-2025"]["bls_price_factor"]
        years = components["bls"]["years"]
        for tenure in TENURES:
            rows = {}
            for year in ("2022", "2025"):
                band = years[year]["band"]
                rows[year] = 0.82 * (
                    band["pooled"]["nslp"]
                    + band["pooled"]["wic"]
                    + band["by_tenure"][tenure]["broadband"]
                    + band["by_tenure"][tenure]["liheap"]
                    + band["by_tenure"][tenure]["rental_assistance"]
                )
                recorded = components["bls"]["growth_2022_2025"]["by_tenure"][tenure]["other_separate"]
                self.assertTrue(math.isclose(rows[year], recorded["imputed_term_dollars"][year]), f"{year} {tenure}")
            b22 = years["2022"]["published_thresholds"][tenure]
            b25 = years["2025"]["published_thresholds"][tenure]
            part = figures["accounting_other_separate"][tenure]
            excess = b25 / b22 - cpi
            self.assertTrue(math.isclose(part["shares"]["benefits"], 100 * (rows["2025"] / b22 - cpi * rows["2022"] / b22) / excess))
            self.assertTrue(math.isclose(part["prices"], 100 * (price - cpi) * (1 - rows["2022"] / b22)))
            self.assertTrue(
                math.isclose(
                    part["index_on_benefits_shares"]["benefits"],
                    100 * (rows["2025"] / b22 - price * rows["2022"] / b22) / excess,
                )
            )

    def test_internet_row_is_its_term_without_the_other_share(self):
        """BLS's internet row for a tenure is its term without internet's
        part of 0.2 F, s I / T rather than 1.2 s I / T, plus s times the
        band's broadband subsidy less the tenure's own over T, since the
        row with the Other share kept separate gives broadband each
        tenure's own mean."""
        inputs = INKIND.load_inkind(REPO / "data/inkind", REPO / "data/current")
        components = inputs["components"]
        levels = INKIND._internet_and_levels(components)
        years = components["bls"]["years"]
        terms, rows = [], []
        for year in INKIND.YEARS:
            band = years[year]["band"]
            for tenure in TENURES:
                threshold = years[year]["published_thresholds"][tenure]
                term = 100 * 0.82 * 1.2 * band["pooled"]["internet"] / threshold
                moved = 100 * 0.82 * (band["pooled"]["broadband"] - band["by_tenure"][tenure]["broadband"]) / threshold
                terms.append(term)
                rows.append(term / 1.2 + moved)
        for recorded, cells in (
            (levels["bls_internet_share_range"], terms),
            (levels["bls_internet_row_share_range"], rows),
        ):
            for value, expected in zip(recorded, (min(cells), max(cells)), strict=True):
                self.assertTrue(math.isclose(value, expected, rel_tol=1e-12))


class ReceiptTieProperties(unittest.TestCase):
    """The new figures tie to other fields of the same receipts, and a
    changed field breaks the tie."""

    @classmethod
    def setUpClass(cls):
        cls.inputs = INKIND.load_inkind(REPO / "data/inkind", REPO / "data/current")
        cls.published = INKIND.published_standard_errors(REPO / "data")

    def components_copy(self):
        return json.loads(json.dumps(self.inputs["components"]))

    def test_rank_shift_is_the_stage_change_less_the_band_fixed_effect(self):
        components = self.components_copy()
        shifts = INKIND._rank_shift(components)
        for tenure in TENURES:
            row = components["runs"]["package"]["growth_2022_2025"]["by_tenure"][tenure]
            spread = row["other_spread"]
            self.assertTrue(
                math.isclose(
                    shifts[tenure],
                    row["stage_change_points"] - (row["growth_with_stage"] - spread["growth_without_imputed_terms"]),
                    abs_tol=1e-9,
                )
            )
        renter = components["runs"]["package"]["growth_2022_2025"]["by_tenure"]["renter"]
        renter["other_spread"]["rank_shift_points"] += 0.01
        with self.assertRaisesRegex(ValueError, "rank shift renter"):
            INKIND._rank_shift(components)

    def test_internet_records_tie_to_bands_thresholds_and_level_terms(self):
        """Each home_internet record's dollars follow from its band, its
        percents from the thresholds, and the level gap's internet term from
        both sides' dollars; moving any one field breaks its tie."""
        components = self.components_copy()
        levels = INKIND._internet_and_levels(components)
        for key in (
            "bls_internet_share_range",
            "bls_internet_row_share_range",
            "our_internet_share_range",
            "our_internet_row_share_range",
        ):
            low, high = levels[key]
            self.assertTrue(0 < low < high < 5, key)
        low, high = levels["internet_ratio_range"]
        self.assertTrue(0.9 < low < high < 1.1)
        fields = {
            "ours_dollars": "our internet term",
            "bls_dollars": "BLS internet term",
            "ours_percent_of_threshold": "our internet share",
            "bls_percent_of_threshold": "BLS internet share",
        }
        for run in INKIND.RUNS:
            for accounting in INKIND.ACCOUNTINGS:
                for field, label in fields.items():
                    with self.subTest(run=run, accounting=accounting, field=field):
                        moved = self.components_copy()
                        moved["runs"][run]["years"]["2023"]["home_internet"][accounting]["renter"][field] += 0.01
                        with self.assertRaisesRegex(ValueError, re.escape(f"{label}, {accounting} {run} 2023 renter")):
                            INKIND._internet_and_levels(moved)
                with self.subTest(run=run, accounting=accounting, field="level term"):
                    moved = self.components_copy()
                    gaps = moved["runs"][run]["years"]["2023"]["level_gap_percent_of_bls"]
                    gaps[accounting]["renter"]["terms"]["internet"] += 0.01
                    with self.assertRaisesRegex(
                        ValueError, re.escape(f"internet level term, {accounting} {run} 2023 renter")
                    ):
                        INKIND._internet_and_levels(moved)

    def test_internet_terms_rebuild_from_raw_band_means(self):
        """Rebuilt here from the band means alone: with the Other share
        spread, each side's term is s * 1.2 * I; kept separate, it is
        s (I + b - b_h), as BLS's row reads. Our band now holds home
        internet, and each level gap's internet term is our term less
        BLS's over BLS's threshold. The reported ranges follow."""
        components = self.components_copy()
        levels = INKIND._internet_and_levels(components)
        years = components["bls"]["years"]

        def term(band, tenure, accounting):
            pooled = band["pooled"]
            if accounting == "other_spread":
                return 0.82 * 1.2 * pooled["internet"]
            return 0.82 * (pooled["internet"] + pooled["broadband"] - band["by_tenure"][tenure]["broadband"])

        ours = {accounting: [] for accounting in INKIND.ACCOUNTINGS}
        for year in INKIND.YEARS:
            published = years[year]["published_thresholds"]
            for run in INKIND.RUNS:
                entry = components["runs"][run]["years"][year]
                band = entry["with_in_kind"]["band"]
                self.assertGreater(band["pooled"]["internet"], 0, f"{run} {year}")
                for tenure in TENURES:
                    for accounting in INKIND.ACCOUNTINGS:
                        mine = term(band, tenure, accounting)
                        theirs = term(years[year]["band"], tenure, accounting)
                        gap = entry["level_gap_percent_of_bls"][accounting][tenure]["terms"]["internet"]
                        self.assertTrue(
                            math.isclose(gap, 100 * (mine - theirs) / published[tenure], rel_tol=1e-9, abs_tol=1e-9),
                            f"{run} {year} {tenure} {accounting}",
                        )
                        if run == "package":
                            ours[accounting].append(100 * mine / entry["with_in_kind"]["thresholds"][tenure])
        for accounting, key in (("other_spread", "our_internet_share_range"), ("other_separate", "our_internet_row_share_range")):
            low, high = levels[key]
            self.assertTrue(math.isclose(low, min(ours[accounting]), rel_tol=1e-9), key)
            self.assertTrue(math.isclose(high, max(ours[accounting]), rel_tol=1e-9), key)

    def test_level_gap_totals_tie_in_both_accountings(self):
        for accounting in INKIND.ACCOUNTINGS:
            with self.subTest(accounting=accounting):
                components = self.components_copy()
                gaps = components["runs"]["package"]["years"]["2023"]["level_gap_percent_of_bls"]
                gaps[accounting]["renter"]["total"] += 0.01
                with self.assertRaisesRegex(ValueError, f"level terms total, {accounting} package 2023 renter"):
                    INKIND._internet_and_levels(components)

    def test_benefit_rows_in_each_run_tie_to_its_band(self):
        """Each run's ``other_separate`` dollars must equal the five benefit
        rows rebuilt from that run's band, and its share of growth beyond
        CPI-U must follow from them."""
        cpi = self.inputs["components"]["inputs"]["cpi"]["cpi_u_ratio_2022_2025"]
        for run, entry in self.inputs["components"]["runs"].items():
            years = entry["years"]
            for tenure in TENURES:
                recorded = entry["growth_2022_2025"]["by_tenure"][tenure]["other_separate"]
                rows = {}
                for year in ("2022", "2025"):
                    band = years[year]["with_in_kind"]["band"]
                    own = band["by_tenure"][tenure]
                    rows[year] = 0.82 * (
                        band["pooled"]["nslp"]
                        + band["pooled"]["wic"]
                        + own["broadband"]
                        + own["liheap"]
                        + own["rental_assistance"]
                    )
                    self.assertTrue(
                        math.isclose(rows[year], recorded["imputed_term_dollars"][year]), f"{run} {year} {tenure}"
                    )
                t22 = years["2022"]["with_in_kind"]["thresholds"][tenure]
                t25 = years["2025"]["with_in_kind"]["thresholds"][tenure]
                self.assertTrue(
                    math.isclose(
                        100 * (rows["2025"] - cpi * rows["2022"]) / (t25 - cpi * t22),
                        recorded["imputed_share_of_growth_beyond_cpi_u_percent"],
                        rel_tol=1e-9,
                    ),
                    f"{run} {tenure}",
                )
        for year in ("2022", "2025"):
            with self.subTest(year=year):
                components = self.components_copy()
                separate = components["runs"]["package"]["growth_2022_2025"]["by_tenure"]["renter"]["other_separate"]
                separate["imputed_term_dollars"][year] += 1
                with self.assertRaisesRegex(ValueError, f"benefit rows {year} package renter"):
                    INKIND.inkind_figures({**self.inputs, "components": components})
        components = self.components_copy()
        separate = components["runs"]["package"]["growth_2022_2025"]["by_tenure"]["renter"]["other_separate"]
        separate["imputed_share_of_growth_beyond_cpi_u_percent"] += 0.01
        with self.assertRaisesRegex(ValueError, "imputed share, Other separate package renter"):
            INKIND.inkind_figures({**self.inputs, "components": components})

    def test_amount_rises_pair_the_same_replicate_weight(self):
        """Rotating 2025's replicates keeps that year's own standard error
        but changes the rise's, so the recorded rise pins the pairing."""
        inputs = {**self.inputs, "uncertainty": json.loads(json.dumps(self.inputs["uncertainty"]))}
        years = inputs["uncertainty"]["runs"]["package"]["years"]
        for draws in years["2025"]["replicates"]["amounts"]["rental_assistance_per_renter"]:
            draws[1:] = draws[2:] + draws[1:2]
        with self.assertRaisesRegex(ValueError, "rental_assistance_per_renter rise package"):
            INKIND.uncertainty_figures(inputs, self.published)

    def test_lifts_and_rises_have_positive_standard_errors(self):
        figures = INKIND.uncertainty_figures(self.inputs, self.published)
        for run in INKIND.UNCERTAINTY_RUNS:
            entry = figures["runs"][run]
            for name, rise in entry["amount_rises"].items():
                self.assertGreater(rise["standard_error"], 0, f"{run} {name}")
            for tenure in TENURES:
                for year, lift in entry["lifts"][tenure].items():
                    self.assertGreater(lift["standard_error"], 0, f"{run} {tenure} {year}")
                    # Re-estimating the band can move a threshold down.
                    row = self.inputs["components"]["runs"][run]["years"][year]
                    base = row["without_in_kind"]["thresholds"][tenure]
                    expected = 100 * (row["with_in_kind"]["thresholds"][tenure] / base - 1)
                    self.assertAlmostEqual(lift["estimate"], expected, places=9)

    def test_cpi_vintage_matches_bls_page(self):
        INKIND.check_cpi_vintage(2.699)
        with self.assertRaisesRegex(ValueError, "BLS's page growth for 2025 CPI-U"):
            INKIND.check_cpi_vintage(2.70)


if __name__ == "__main__":
    unittest.main()
