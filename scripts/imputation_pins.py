"""Receipt, source and wording checks for Appendix C."""

# Method constants the section quotes from the calculator's code rather
# than from a receipt. We read each from spm_calculator/ce_inkind.py at
# this fingerprint (calculator commit 83afa0c). Since 4778dfa, the file has
# changed three rules: the 2020 WIC cutoff, quoted below, the broadband
# start (reference year 2022), which the receipt records and a pin below
# reads, and, since 948c6e1, the WIC food cost, which now comes from the
# Census SPM team's state table, with a cell mean where the CE withholds
# the state, both quoted below. A receipt rebuilt from changed code fails
# the pin until someone rereads them.
INKIND_METHOD_SOURCE = (
    "spm_calculator/ce_inkind.py",
    "1240e2707e666a42b2b46932cd23b259f1be43c03588c4c57dbd16e87553a729",
)
# build_household_donors sums SPM_SCHLUNCH once per SPM_ID within PH_SEQ.
INKIND_DONOR_SOURCE = (
    "spm_calculator/cps_asec.py",
    "ac4a1ae3b28d34fa3dfbbe5879c88d0274a0e6e46423694bb48808d4f7cf2cc8",
)
INKIND_METHOD_CONSTANTS = (
    "over an assumed 179 school days",  # NSLP_SCHOOL_DAYS
    "free rate below 150 percent of the poverty line",  # FREE_LUNCH_POVERTY_RATIO
    "split the income groups at 150 percent of the official poverty line",  # the same ratio, for cells
    # per_unit = participants * 12.0 * monthly in the WIC stage;
    # _wic_monthly_cost looks up wic_state_monthly_food_cost() by the unit's
    # state and reference year
    "Where the CE reports the unit's state, we value each participant's WIC at twelve times the average monthly "
    "WIC food cost per person in that state, for the fiscal year that matches the unit's reference year",
    # _wic_known_state_complete: a known state counts as finished when its
    # FNS statewide date is on or before the midpoint of the unit's reference
    # period, 1.5 months before the interview month (ordinal <= midpoint);
    # the FNS table itself is pinned below
    "For earlier reference years, we take each state's statewide date from FNS and add no WIC when the unit's state "
    "had fully implemented WIC EBT by the midpoint of its three-month reference period",
    # _wic_cells: (region, CE year, collection quarter); _wic_ebt_complete
    # draws a withheld-state unit's status from its cell's share of
    # known-state survey weight (FINLWT21) whose state had finished WIC EBT
    "When the CE withholds a unit's state, we draw that status with probability equal to the weighted share of "
    "known-state units in the same region, collection year and collection quarter whose states had done so",
    # _wic_ebt_complete: prob = 1.0 where the cell has no known-state weight
    "Where that cell has no known-state unit, as when the CE also withholds the region, we count the state as "
    "having done so and add no WIC",
    # _wic_monthly_cost: a withheld-state unit takes the survey-weighted
    # mean of the state values of its cell's known-state units whose state had
    # not finished WIC EBT by the midpoint of their own reference periods,
    # each looked up at the unit's reference year, which its cell (CE year
    # and collection quarter) fixes; per_unit then multiplies by 12.0
    "When we impute WIC to a unit whose state the CE withholds, we value each participant's WIC at twelve times a "
    "weighted mean monthly food cost per person",
    "We average over the cell's known-state units whose states had not fully implemented WIC EBT, weighting each "
    "unit by its survey weight and taking its state's cost for the fiscal year that matches the cell's reference year",
    # _wic_participants: n_lt5 children, plus a mother when n_infants > 0
    # and n_women_15_plus >= 1; otherwise one participant. Census's rule
    # has no woman test. Every narrow-universe unit has a woman aged 15 or
    # older, so the test binds only in broad_only units, which take part
    # from the 2025 thresholds on.
    "we count every child under 5 in each participating unit, plus one mother if the unit has a child aged "
    "0 or 1",
    "We count that mother only when the unit has a woman aged 15 or older, so in the units we add to the WIC "
    "universe for 2025, we count the children alone",
    "If the unit has no child under 5, we count one pregnant woman",
    # WIC_BROAD_UNIVERSE_FIRST_TARGET = 2025, and broad = narrow | n_lt5 >= 1
    "For the 2025 thresholds, BLS also includes CE units that have a child under 5 but no woman aged 15 or "
    "older in its WIC universe [@blsspmhome], and we do the same",
    "midpoint of its three-month reference period",  # 1.5 months in _wic_ebt_complete
    # reference_year = year where quarter >= 2, else year - 1
    "We assign first-quarter interviews to the year before and every other interview to its collection year",
    # the same rule with the 1.5-month midpoint: reference year 2020 holds
    # the 2020 Q2-Q4 and 2021 Q1 interviews, April 2020 to March 2021, whose
    # midpoints run from 2020-02-15 to 2021-01-15; WIC_EBT_ALL_STATES_FROM_
    # REFERENCE_YEAR (2020) applies to all of them
    "We assign interviews from April 2020 to March 2021 to reference year 2020, and their reference periods "
    "center on mid-February 2020 to mid-January 2021",
    "So we also drop WIC for reference periods before the deadline",
    # load_ce_unit_inputs: rent_paid_monthly sums the unit's RNT QRT3MCMX and
    # divides by 3; tests/test_ce_inkind.py matches the sum to UCC 210110
    "We take each unit's monthly rent paid as one third of its three-month rent total in the CE's RNT file, "
    "which matches its spending on rent of the dwelling (UCC 210110). That total includes rent for rented units "
    "other than the unit in the CE's sample, which we remove from shelter in our item-level runs",
    # _weighted_logit and the amount and Tobit fits: w = weight / weight.mean(),
    # _penalty puts InKindConfig.ridge (1.0) on every slope and none on the intercept
    "We scale the survey weights to average one and add a ridge penalty of one to every slope",
    # the school lunch hot-deck: n_5_18_cell = clip(n_5_18, 0, 4), and the
    # ladder (state, snap, income, children) -> (region, ...) -> (region,
    # snap, income) -> (snap, income) -> all donors; a CE unit without a
    # state matches no state cell
    "We form cells by state, SNAP receipt, income group and number of school-age children, top-coded at four, "
    "and scale the value to the unit's children aged 5–18",
    "When a cell has fewer than five donors, or the CE withholds the unit's state, we widen it in steps: from "
    "state to region, then across numbers of children, then across regions, and last to all donors",
    "twelve times the difference, so we give every assisted unit a positive benefit",
)
# The calculator's bls_quarter_window(2025) runs from 2020Q2 to 2025Q1.
INKIND_THRESHOLD_SOURCE = (
    "spm_calculator/ce_threshold.py",
    "4efbe2b03f6b1f4eb2911ab0f79f5151bd655cc1e5addf42f5c4540ace1f852f",
)
# The statute behind the 2020 cutoff, 42 U.S.C. 1786(h)(12)(B)(i): every WIC
# state agency had to implement EBT statewide by October 1, 2020, unless the
# Secretary of Agriculture granted an exemption. The calculator's comment on
# WIC_EBT_ALL_STATES_FROM_REFERENCE_YEAR gives the deadline but not the
# exemption, so this pin checks the prose against the statute's text alone.
INKIND_STATUTE_CONSTANTS = (
    "Congress required every WIC state agency to implement EBT throughout the state by October 1, 2020, unless "
    "the Secretary of Agriculture exempted it [@usc1786]",
)
# The statewide WIC EBT dates the section quotes, from the calculator's copy
# of FNS's status report (spm_calculator/data/inkind/usda_wic_ebt_statewide.csv)
# at the hash the imputation receipt records. Its rows for the 50 states and
# DC give six states statewide in 2020 before October 1 (HI 2020-06-15,
# CA 2020-07-22, MO 2020-09-15, PA 2020-09-23, RI 2020-09-29, IL 2020-09-30)
# and six states and DC after it (UT 2020-11-02, ND 2020-12-31,
# MS 2021-06-11, ME 2021-06-22, DC 2022-04-27, NJ 2022-07-22, GA 2022-10-26).
# Those 12 states and DC are the only rows dated June 2020 or later; every
# other state's date is 2019-12-31 or earlier.
INKIND_WIC_DATES_SOURCE = (
    "usda_wic_ebt_statewide.csv",
    "6a61a4e0f1307f0a15e1c0a7c72a65e8be231a0fd1a6cdfb6c468c617a5d40f3",
)
# The Census SPM team's table of state average monthly WIC food costs per
# person, which the paper cites at the replication commit
# (spm_calculator/data/inkind/census_wic_state_monthly_cost.csv).
INKIND_WIC_COST_SOURCE = (
    "census_wic_state_monthly_cost.csv",
    "1fc672d44ffbd6b7b58c26d1d1a44c884a07c85ef1786962b0b23b7812a3c704",
)
INKIND_WIC_DATES_CONSTANTS = (
    "including in six states whose WIC agencies implemented EBT statewide between June and September 2020, "
    "from Hawaii to Illinois [@fnswicebt2022]",
    "The WIC agencies of six more states and the District of Columbia did so after the deadline, from Utah in "
    "November 2020 to Georgia in October 2022 [@fnswicebt2022]",
    "If we applied BLS's rule state by state in every reference year, we would add WIC in the 12 states and the "
    "District whose statewide dates fall in June 2020 or later, each until its date. We have not estimated the "
    "main run's thresholds that way",
)

PARTICIPATION_NAMES = {
    "nslp": "free or reduced-price school lunch",
    "wic": "WIC",
    "liheap": "LIHEAP",
    "broadband": "broadband subsidies",
}


def rental_tests(rent_sensitivity):
    """All rental sensitivity tests, excluding the baseline they compare against."""
    return rent_sensitivity["variants"].keys() - {"base"}


def check_imputation(inputs, rent_sensitivity, section_text, has_number, count_word):
    """Return named checks on the whitespace-normalized imputation section."""

    def states(phrase):
        return has_number(phrase, text=section_text)

    def fingerprint(hashes, source):
        name, digest = source
        return hashes.get(name) == digest

    replication = inputs["replication"]
    method = replication["in_kind_methodology"]
    diagnostics = replication["imputation_diagnostics"]
    parameters = method["parameter_files_sha256"]
    program_keys = [key for key in method["components"] if key != "rental_assistance"]
    programs = [PARTICIPATION_NAMES.get(key) for key in program_keys]
    draws = count_word(method["implicates"])
    lunch = diagnostics["nslp"]
    lunch_years = sorted(lunch)
    sources = [lunch[y]["value_source"] for y in lunch_years]
    census_years = [int(y) for y in lunch_years if lunch[y]["value_source"] == "census_spm_schlunch"]
    wic_years = sorted(
        int(year) for year, row in diagnostics["wic"].items() if row["ce_mean_amount_per_unit"] > 0
    )
    cutoff = method["wic_ebt_all_states_from_reference_year"]
    wic_2025 = replication["results"]["2025"]
    broadband_start = method["broadband_first_reference_year"]
    bls_years = inputs["components"]["bls"]["years"]
    broadband_years = sorted(
        int(year) for year, row in bls_years.items() if row["band"]["pooled"]["broadband"] > 0
    )
    yield (
        "programs the participation models cover",
        method["components"].count("rental_assistance") == 1
        and set(program_keys) == set(PARTICIPATION_NAMES)
        and states(f"assign participation in {', '.join(programs[:-1])} and {programs[-1]} to CE consumer units")
        and states(f"For all {count_word(len(programs))} programs, we use covariates that both surveys measure")
        and any("CE and CPS income concepts differ" in limitation for limitation in replication["limitations"])
        and states(
            "For the CE, we divide before-tax income, which includes SNAP benefits, by the poverty threshold. "
            "The CPS ASEC's money income excludes SNAP [@cepumd; @cpsasec]"
        ),
    )
    yield (
        "implicate, matching-neighbor and cell-donor counts",
        method["parameter_draws"] is True
        and states(f"We draw {draws} implicates, each with a fresh draw of every model's parameters")
        and states(
            f"we give each imputed CE recipient the amount of one of the {count_word(method['pmm_neighbors'])} "
            "recipients nearest it in predicted value"
        )
        and states(f"fewer than {count_word(method['min_cell_donors'])} donors"),
    )
    yield (
        "method constants read from fingerprinted calculator code",
        fingerprint(replication["code_sha256"], INKIND_METHOD_SOURCE)
        and method["ridge"] == 1
        and all(map(states, INKIND_METHOD_CONSTANTS)),
    )
    yield (
        "Census school lunch values from their first reference year",
        bool(census_years)
        and fingerprint(replication["code_sha256"], INKIND_DONOR_SOURCE)
        and sources == ["usda_formula"] * (len(sources) - len(census_years)) + ["census_spm_schlunch"] * len(census_years)
        and states(
            "No public source we found holds those amounts. "
            f"From reference year {census_years[0]}, we use the value Census assigns each SPM unit, which "
            f"every public CPS ASEC person file carries from the {census_years[0] + 1} file onward "
            "[@spmtechnical]. We sum those values over the SPM units in each CPS ASEC household. "
            "In those years, we draw a participating CPS ASEC household from each imputed participant's cell, "
            "with probability proportional to the household's survey weight, and give the participant that "
            "household's sum"
        )
        and states(
            f"For reference years {lunch_years[0]}–{census_years[0] - 1}, Census publishes SPM-unit "
            f"values in research files, and for {census_years[0] - 1} also in the "
            f"{census_years[0]} CPS ASEC Bridge File, while the CPS ASEC family records carry its traditional "
            "valuation, `F_MV_SL` [@spmtechnical]. We do not use these values"
        )
        and states(f"We use Census's SPM-unit values for every reference year from {census_years[0]}"),
    )
    yield (
        "school lunch EBT caveat reaches 2022's summer Pandemic EBT",
        any(
            "For 2022, it counts summer P-EBT (summer EBT in its technical documentation) and excludes "
            "school-year P-EBT" in limitation
            for limitation in replication["limitations"]
        )
        and states(
            "Census accounts for Pandemic EBT in its 2020 and 2021 values and for summer Pandemic EBT in its 2022 "
            "values [@spmtechnical; @shrider2023]. States paid those benefits on EBT cards, so under BLS's "
            "reasoning for SNAP, reported food spending may already include them"
        ),
    )
    yield (
        "WIC food cost from the Census SPM team's state averages",
        fingerprint(parameters, INKIND_WIC_COST_SOURCE)
        and any(
            limitation.startswith("WIC applies the Census SPM team's state averages of the monthly food cost per person")
            for limitation in replication["limitations"]
        )
        and states(
            "The Census Bureau's SPM team compiled these state averages from the WIC program data of USDA's Food "
            "and Nutrition Service (FNS) and provided them to us. We publish their table as received in the "
            "calculator's repository [@spmcalculator2026wictable]"
        ),
    )
    yield (
        "WIC years valued with state averages",
        bool(wic_years)
        and wic_years == list(range(wic_years[0], wic_years[-1] + 1))
        and isinstance(cutoff, int)
        and wic_years[-1] < cutoff
        and states(
            "Census valued WIC at USDA's national average until its September 2021 report, when it adopted state "
            "averages and recomputed its 2019 estimates with them [@burnsfox2021]"
        )
        and states(
            "We apply the state averages in every reference year in which we add WIC, "
            f"{wic_years[0]} to {wic_years[-1]}"
        ),
    )
    yield (
        "WIC EBT deadline quoted from 42 U.S.C. 1786(h)(12)(B)(i)",
        all(map(states, INKIND_STATUTE_CONSTANTS)),
    )
    yield (
        "WIC EBT dates from the calculator's FNS table",
        fingerprint(parameters, INKIND_WIC_DATES_SOURCE)
        and all(map(states, INKIND_WIC_DATES_CONSTANTS)),
    )
    yield (
        "broadband start and WIC cutoff from the imputation receipt",
        broadband_start == 2022
        and cutoff == 2020
        and broadband_years == list(range(broadband_start + 1, int(max(bls_years)) + 1))
        and states(
            f"BLS includes imputed broadband subsidies in its {broadband_years[0]}–{broadband_years[-1]} "
            f"thresholds, from data that start in {broadband_start}"
        )
        and states(
            f"We impute them from reference year {broadband_start} too, so we "
            f"first add them in our {broadband_start + 1} thresholds"
        )
        and states(f"We add no WIC from reference year {cutoff}"),
    )
    yield (
        "2025 WIC window from the threshold and imputation code",
        fingerprint(replication["code_sha256"], INKIND_THRESHOLD_SOURCE)
        and fingerprint(replication["code_sha256"], INKIND_METHOD_SOURCE)
        and wic_2025["sample_mean_in_kind_threshold_year_dollars"]["wic"] == 0
        and wic_2025["component_lift_percent"]["wic"] == dict.fromkeys(bls_years["2025"]["published_thresholds"], 0)
        and states(
            "Every interview in our 2025 window falls in reference year 2020 or later, and we add no WIC "
            f"from reference year {cutoff} on, so we give these units none"
        ),
    )

    # The guard separately checks the rent receipt's bytes, script, data source
    # and percent changes against its amounts.
    tests = rental_tests(rent_sensitivity)
    # scripts/rent_sensitivity.py reports a zero-benefit share only for
    # point predictions. Both the base and next-interview run use draws.
    predictions = {
        name for name, row in rent_sensitivity["variants"].items()
        if row["share_with_zero_benefit"] is not None
    }
    rent_variants = {key: row["percent_vs_base"] for key, row in rent_sensitivity["variants"].items()}
    rent_base = rent_sensitivity["variants"]["base"]["dollars_per_assisted_renter"]
    dollars = f"\\${rent_base:,.0f}"
    sample = rent_sensitivity["sample"]
    low, high = rent_sensitivity["part_period_bounds"]
    yield (
        "rent sensitivities",
        predictions == {"predicted_median", "predicted_mean", "levels_predicted"}
        and tests == predictions | {"next_interview_rent"}
        and states(
            f"For reference year {rent_sensitivity['reference_year']}, we test how we measure rent paid and how "
            f"we predict market rent. For that year, we estimate rental assistance of {dollars} per assisted "
            "renter across the CE"
        )
        and rent_variants["next_interview_rent"] > 0
        and states(
            "If we replace a renter's rent paid with the rent it reports at its next interview, wherever the rent "
            f"paid is {100 * low:.0f} to {100 * high:.0f} percent of that later rent, we estimate that "
            f"rental assistance per assisted renter rises {rent_variants['next_interview_rent']:.1f} percent. Of the "
            f"{sample['renters']:,} renters, {sample['renters_with_next_interview_rent']:,} report rent at a next interview, "
            f"and we replace the rent of {sample['part_period_renters']:,} of those, including "
            f"{sample['part_period_assisted']:,} assisted renters"
        )
        and 0 < sample["part_period_assisted"] <= sample["part_period_renters"]
        <= sample["renters_with_next_interview_rent"] <= sample["renters"]
        and "The point-prediction variants use the fitted parameters, not parameter draws"
        in rent_sensitivity["limitations"]
        and method["parameter_draws"] is True
        and states(
            f"For that test and our base estimate of {dollars}, we average {draws} implicates and draw new "
            f"parameters for each. In {count_word(len(predictions))} more tests, we predict market rent with "
            "each model's parameters fixed at their point estimates"
        )
        and all(rent_variants[name] < 0 for name in predictions)
        and states(
            f"we estimate that rental assistance per assisted renter falls {-rent_variants['predicted_median']:.0f} "
            f"percent at the log model's median and {-rent_variants['predicted_mean']:.0f} percent at its mean. If "
            "we fit the same model to rent in dollars and use its linear prediction, we estimate that it falls "
            f"{-rent_variants['levels_predicted']:.0f} percent"
        ),
    )
