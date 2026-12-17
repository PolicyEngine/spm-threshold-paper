"""Mutation tests for the item-level portions of the schema-5 receipts."""

import unittest
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import patch

from test_inkind_inputs import INKIND, REPO, load_resealed


class ItemLevelChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inputs = INKIND.load_inkind(REPO / "data/inkind", REPO / "data/current")
        cls.components = inputs["components"]
        cls.replication = inputs["replication"]
        cls.uncertainty = inputs["uncertainty"]

    def reject(self, components, uncertainty):
        with self.assertRaises(ValueError):
            INKIND._check_item_level(components, self.replication, uncertainty)

    @contextmanager
    def invalid_items(self):
        """Edit a fresh item block. Only the subsequent check may raise."""
        items = deepcopy(self.components["item_level"])
        yield items
        self.reject(dict(self.components, item_level=items), self.uncertainty)

    def test_loader_checks_resealed_receipts(self):
        cases = (
            (INKIND.COMPONENTS, lambda c: c["item_level"].update(main_run="package_item_level")),
            (INKIND.COMPONENTS, lambda c: c["inputs"].update(ce_bundles={})),
            (INKIND.UNCERTAINTY, lambda u: u["checks"]["item_level_runs"]["runs"].pop()),
        )
        for receipt, edit in cases:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                load_resealed({receipt: edit})

    def test_main_settings_match_the_run(self):
        with self.invalid_items() as item:
            item["item_steps"]["apparel"] = "groupings"
        with self.invalid_items() as item:
            item["sample_policy"]["tenure5"] = "exclude"

    def test_main_thresholds_average_the_implicates(self):
        components = deepcopy(self.components)
        row = components["runs"]["fcsuti_item_level"]["years"]["2024"]
        row["with_in_kind"]["thresholds_by_implicate"][0]["renter"] += 0.01
        self.reject(components, self.uncertainty)

    def test_switch_inventory_matches_the_receipt_and_table_text(self):
        with self.invalid_items() as item:
            del item["leave_one_out"]["pay_kept"]
        with self.invalid_items() as item:
            switches = item["leave_one_out"]
            switches["extra"] = switches["pay_kept"]

        text = INKIND.replication_text
        rows = tuple(r for r in text.ALTERNATIVES if r["key"] != ("leave_one_out", "pay_kept"))
        with patch.object(text, "ALTERNATIVES", rows):
            self.reject(self.components, self.uncertainty)
            # Even a matching omission in the receipt and the table is invalid.
            with self.invalid_items() as item:
                del item["leave_one_out"]["pay_kept"]
                item["leave_one_out_ranking"].remove("pay_kept")

    def test_switch_changes_exactly_one_field_across_both_settings(self):
        with self.invalid_items() as item:
            item["leave_one_out"]["pay_kept"]["item_steps"]["pay"] = True
        with self.invalid_items() as item:
            item["leave_one_out"]["pay_kept"]["sample_policy"]["tenure5"] = "renter"
        with self.invalid_items() as item:
            del item["leave_one_out"]["tenure5_renter"]["sample_policy"]["tenure5"]

    def test_switch_must_change_the_named_field_to_the_named_value(self):
        with self.invalid_items() as item:
            item["leave_one_out"]["tenure5_excluded"]["sample_policy"]["tenure5"] = "renter"
        with self.invalid_items() as item:
            item["leave_one_out"]["pay_kept"]["item_steps"].update(pay=True, vacation=False)
        with self.invalid_items() as item:
            item["leave_one_out"]["pay_kept"]["item_steps"]["pay"] = 0
        with self.invalid_items() as item:
            item["leave_one_out"]["food_fmli"]["item_steps"]["food_at_home"] = "all_quarters"
        with self.invalid_items() as item:
            item["definition_run_apparel"]["variants"]["apparel_ten_codes"]["apparel"] = "groupings"

    def test_deflator_comparison_holds_item_and_sample_settings_fixed(self):
        package = self.components["runs"]["package_item_level"]
        for group, field, value in (
            ("item_steps", "pay", False),
            ("item_steps", "pay", 1),
            ("sample_policy", "tenure5", "exclude"),
        ):
            with self.subTest(group=group, value=value), patch.dict(package[group], {field: value}):
                self.reject(self.components, self.uncertainty)

    def test_matching_omissions_from_both_alternative_registries_fail(self):
        text = INKIND.replication_text
        for key in (
            ("leave_one_out", "pay_kept"),
            ("definition_run_apparel", "apparel_ten_codes"),
            ("run", "package_item_level"),
        ):
            rows = tuple(r for r in text.ALTERNATIVES if r["key"] != key)
            rule = next(r for r in text.TABLE1_ROWS if key in r["alternatives"])
            remaining = [k for k in rule["alternatives"] if k != key]
            with self.subTest(key=key), patch.object(text, "ALTERNATIVES", rows), patch.dict(rule, alternatives=remaining):
                self.reject(self.components, self.uncertainty)
                with self.assertRaisesRegex(ValueError, "alternative coverage against receipt"):
                    INKIND.switch_figures(self.components, {})

    def test_switch_has_seven_years_and_all_stages(self):
        with self.invalid_items() as item:
            del item["leave_one_out"]["food_all_quarters"]["years"]["2019"]
        for stage in INKIND.STAGES:
            with self.subTest(stage=stage), self.invalid_items() as item:
                del item["leave_one_out"]["unit_rule_fmli"]["years"]["2024"][stage]

    def test_switch_and_apparel_thresholds_average_five_implicates(self):
        for source in ("leave_one_out", "definition_run_apparel"):
            for edit in ("count", "mean"):
                with self.subTest(source=source, edit=edit), self.invalid_items() as item:
                    variants = item[source] if source == "leave_one_out" else item[source]["variants"]
                    row = variants["apparel_groupings"]["years"]["2023"]
                    if edit == "count":
                        # Doubling the draws preserves the mean.
                        row["with_in_kind_by_implicate"] *= 2
                    else:
                        row["with_in_kind_by_implicate"][2]["renter"] += 1

    def test_effects_use_their_own_base_run_in_every_stage(self):
        for stage in INKIND.STAGES:
            with self.subTest(stage=stage, run="main"), self.invalid_items() as item:
                row = item["leave_one_out"]["other_lodging_kept"]["years"]["2024"]
                row["main_effect_percent"][stage]["owner_without_mortgage"] *= -1
            with self.subTest(stage=stage, run="definition"), self.invalid_items() as item:
                variants = item["definition_run_apparel"]["variants"]
                row = variants["apparel_groupings"]["years"]["2024"]
                main = self.components["runs"]["fcsuti_item_level"]["years"]["2024"]
                row["run_effect_percent"][stage]["renter"] = 100 * (
                    main[stage]["thresholds"]["renter"] / row[stage]["renter"] - 1
                )

    def test_ranking_uses_the_receipts_effects(self):
        with self.invalid_items() as item:
            order = item["leave_one_out_ranking"]
            order[0], order[1] = order[1], order[0]

    def test_published_definition_apparel_run_and_variant_names(self):
        with self.invalid_items() as item:
            item["definition_run_apparel"]["run"] = "fcsuti_item_level"
        with self.invalid_items() as item:
            variants = item["definition_run_apparel"]["variants"]
            variants["apparel_other"] = variants.pop("apparel_ten_codes")

    def test_no_property_code_switch_retags_nothing_and_changes_no_threshold(self):
        key = "no_property_code_cross_tenure"
        with self.invalid_items() as item:
            item["leave_one_out"][key]["years"]["2020"]["records_tagged_unlike_main"] = 1
        with self.invalid_items() as item:
            # Keep the effect internally consistent so only the no-change check fails.
            row = item["leave_one_out"][key]["years"]["2025"]
            before = row["with_in_kind"]["renter"]
            row["with_in_kind"]["renter"] += 0.01
            for draw in row["with_in_kind_by_implicate"]:
                draw["renter"] += 0.01
            row["main_effect_percent"]["with_in_kind"]["renter"] = 100 * (before / (before + 0.01) - 1)

    def test_utility_counts_cover_each_split(self):
        with self.invalid_items() as item:
            del item["utility_code_42_counts"]
        for name in (
            "unit_quarters",
            "unit_quarters_with_utility_records",
            "unit_quarters_with_a_utility_record_coded_42",
            "utility_records_coded_42",
        ):
            with self.subTest(name=name), self.invalid_items() as item:
                item["utility_code_42_counts"][name]["owners_and_renters"] += 1
        with self.invalid_items() as item:
            split = item["utility_code_42_counts"]["rent_free_unit_quarters_with_a_utility_record_coded_42"]
            split["no_utility_coded_43_or_40"] += 1
        with self.invalid_items() as item:
            split = item["utility_code_42_counts"]["rent_free_unit_quarters_with_a_utility_record_coded_42"]
            split["utilities_coded_43_and_40"] += 1

    def test_utility_split_counts_a_unit_with_both_codes_once(self):
        items = deepcopy(self.components["item_level"])
        split = items["utility_code_42_counts"]["rent_free_unit_quarters_with_a_utility_record_coded_42"]
        split["utilities_coded_43_and_40"] += 1
        split["a_utility_coded_40"] += 1
        INKIND._check_item_level(dict(self.components, item_level=items), self.replication, self.uncertainty)

    def test_cumulative_order_and_stage_effects(self):
        with self.invalid_items() as item:
            order = item["cumulative"]["order"]
            order[1], order[2] = order[2], order[1]
        for stage in INKIND.STAGES:
            with self.subTest(stage=stage), self.invalid_items() as item:
                row = item["cumulative"]["years"]["2021"]["current_residence"]
                row["effect_percent"][stage]["owner_with_mortgage"] += 0.01

    def test_cumulative_anchors_and_recorded_home_equity_differences(self):
        for anchor in ("broad", "home_equity", "food_at_home"):
            with self.subTest(anchor=anchor), self.invalid_items() as item:
                # Keep the path internally consistent, including the stored
                # difference from the published-definitions run.
                path = item["cumulative"]
                rows = path["years"]["2019"]
                rows[anchor]["with_in_kind"]["renter"] += 1
                for draw in rows[anchor]["with_in_kind_by_implicate"]:
                    draw["renter"] += 1
                for before, after in zip(path["order"], path["order"][1:]):
                    rows[after]["effect_percent"]["with_in_kind"]["renter"] = 100 * (
                        rows[after]["with_in_kind"]["renter"] / rows[before]["with_in_kind"]["renter"] - 1
                    )
                if anchor == "home_equity":
                    reference = self.components["runs"]["fcsuti_bls_definition"]["years"]["2019"]
                    delta = item["home_equity_stage_less_fcsuti_bls_definition_percent"]
                    delta["2019"]["with_in_kind"]["renter"] = 100 * (
                        rows[anchor]["with_in_kind"]["renter"] / reference["with_in_kind"]["thresholds"]["renter"] - 1
                    )
        with self.invalid_items() as item:
            delta = item["home_equity_stage_less_fcsuti_bls_definition_percent"]
            delta["2024"]["with_in_kind"]["renter"] += 0.01

    def test_all_rules_off_written_stage_and_grocery_bounds(self):
        with self.invalid_items() as item:
            check = item["all_rules_off_check"]
            check["largest_relative_difference_from_fcsuti"]["2022"] = 2 * check["tolerance"]
        with self.invalid_items() as item:
            check = item["written_stage_check"]["2023"]
            check["largest_unit_excess_over_bound_dollars"]["shelter"] = 1e-7
        with self.invalid_items() as item:
            check = item["written_stage_check"]["2024"]
            check["largest_unit_residual_dollars"]["food"] = 2 * check["reproduction_tolerance_dollars"]
        with self.invalid_items() as item:
            del item["written_stage_check"]["2024"]["largest_unit_error_dollars"]["shelter"]
        with self.invalid_items() as item:
            item["written_stage_check"]["2024"]["tolerance_dollars"] *= 2
        with self.invalid_items() as item:
            check = item["grocery_allocation_check"]
            check["largest_unit_gap_dollars"] = 2 * check["tolerance_dollars"]

    def test_uncertainty_run_names_and_diagnostics(self):
        for group in ("bls_definition_runs", "item_level_runs"):
            checks = self.uncertainty["checks"]
            for field in checks[group]:
                if field.endswith("_tolerance"):
                    continue
                with self.subTest(group=group, field=field):
                    edited = deepcopy(checks)
                    if field == "runs":
                        edited[group][field][0] = "package"
                    elif field == "with_home_internet_matches_components_receipt":
                        edited[group][field] = False
                    else:
                        edited[group][field] = 0.1
                    self.reject(self.components, dict(self.uncertainty, checks=edited))

    def test_item_source_fingerprints_are_pinned_independently_of_receipt_agreement(self):
        for path in ("spm_calculator/ce_detailed_items.py", "spm_calculator/ce_item_sample.py"):
            with self.subTest(path=path):
                components = dict(self.components, code_sha256=self.components["code_sha256"].copy())
                uncertainty = dict(self.uncertainty, code_sha256=self.uncertainty["code_sha256"].copy())
                components["code_sha256"][path] = uncertainty["code_sha256"][path] = "0" * 64
                self.reject(components, uncertainty)

    def test_documented_treatments_match_both_fingerprints(self):
        text = INKIND.replication_text
        for rule in ("Clothing", "Adults and children"):
            row = next(r for r in text.TABLE1_ROWS if r["rule"] == rule)
            with self.subTest(rule=rule), patch.dict(row, main=""):
                self.reject(self.components, self.uncertainty)
