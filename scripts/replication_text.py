"""Reader-facing text for the replication tables (written by the paper's author).

The table generator reads these constants and writes them verbatim. It must not
reword, reorder or drop a row. Every number in the generated tables comes from
the receipts; nothing here holds a number the receipts supply.

TABLE1_ROWS feeds paper/tables/documented.md (Table 1). Each row's
"alternatives" names the receipt entries that test it, by ALTERNATIVES key;
an empty list means no run tests it, and the row's "alternative" text says so.

ALTERNATIVES feeds paper/tables/alternatives.md, in this order. Each key names
one receipt entry:
- ("leave_one_out", name): components item_level.leave_one_out[name], shift
  against the main run (fcsuti_item_level);
- ("run", name): components runs[name], shift against the main run;
- ("definition_run_apparel", name): components
  item_level.definition_run_apparel.variants[name], shift against
  runs.fcsuti_bls_definition.
"cells" is "all" (21 tenure-years) or "2024-2025" (6 cells; the main run's
cells elsewhere are not part of the row).
"""

TENURE_LABELS = {
    "owner_with_mortgage": "Owner with mortgage",
    "owner_without_mortgage": "Owner without mortgage",
    "renter": "Renter",
}

DOCUMENTED = "Documented"
READING = "Our reading"
ASSUMPTION = "Our assumption"
DATA_LIMIT = "Data limit"
CONSTRUCTION = "Construction"

TABLE1_COLUMNS = ("Rule", "Main run", "Class", "Source", "Alternative tested")

TABLE1_ROWS = (
    # Documented
    {
        "rule": "Pooling window",
        "main": "Interview quarters (T−5)Q2 through TQ1",
        "class": DOCUMENTED,
        "source": "@blsspmhome; @blsspmthresholdsxlsx",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Reference unit, scale and band",
        "main": "Units with children; three-parameter scale; 47th–53rd percentile band; 1.2 × FCSUti; 82 percent",
        "class": DOCUMENTED,
        "source": "@blsspmhome",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Price index",
        "main": "BLS's published annual FCSUti index",
        "class": DOCUMENTED,
        "source": "@blsspmhome; @blsspmthresholdsxlsx",
        "alternative": "Composite of component price indexes weighted by CE spending",
        "alternatives": [("run", "package_item_level")],
    },
    {
        "rule": "Meals and rent received as pay",
        "main": "Excluded",
        "class": DOCUMENTED,
        "source": "@garner2021, fn. 1; @garner2020, slide 40",
        "alternative": "Included",
        "alternatives": [("leave_one_out", "pay_kept")],
    },
    {
        "rule": "Other lodging (trips, school housing)",
        "main": "Excluded",
        "class": DOCUMENTED,
        "source": "@garner2021, fn. 1; @garner2020, slide 40",
        "alternative": "Included",
        "alternatives": [("leave_one_out", "other_lodging_kept")],
    },
    {
        "rule": "Vacation homes' shelter, principal and utilities",
        "main": "Excluded",
        "class": DOCUMENTED,
        "source": "@garner2021, fn. 1; @garner2020, slide 40",
        "alternative": "Included",
        "alternatives": [("leave_one_out", "vacation_kept")],
    },
    {
        "rule": "Home-equity loans and lines of credit",
        "main": "Excluded",
        "class": DOCUMENTED,
        "source": "@garner2020, slide 40",
        "alternative": "Included",
        "alternatives": [("leave_one_out", "home_equity_kept")],
    },
    {
        "rule": "Owners' mortgage principal",
        "main": "In shelter",
        "class": DOCUMENTED,
        "source": "@blsspmthresholdsxlsx, fn. 2; @garner2021, fn. 1",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Telephone",
        "main": "In FCSUti, not in shelter and utilities",
        "class": DOCUMENTED,
        "source": "@blsspmshares",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Home internet",
        "main": "In FCSUti, not in shelter and utilities",
        "class": DOCUMENTED,
        "source": "@blsspmhome",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Food at home for the 2024 and 2025 thresholds",
        "main": "80 percent of UCC 790210, total grocery purchases",
        "class": DOCUMENTED,
        "source": "@blsspmhome; @blspumderrata2023food",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Student housing (tenure code 6) and owners with no mortgage status (code 3)",
        "main": "Excluded",
        "class": DOCUMENTED,
        "source": "@schild2023",
        "alternative": "None; no unit in these files has code 3",
        "alternatives": [],
    },
    # Our readings
    {
        "rule": "Quarters the 80 percent rule covers",
        "main": "Files from 2023Q2: FMLI's food at home through 2024Q1, our own from 2024Q2",
        "class": READING,
        "source": "@blsspmhome; @blspumderrata2023food",
        "alternative": "Every quarter of the 2024 and 2025 pools",
        "alternatives": [("leave_one_out", "food_all_quarters")],
    },
    {
        "rule": "Food prepared on trips (UCC 190904)",
        "main": "In food at home, at full value from 2024Q2",
        "class": READING,
        "source": "@cepumddictionary; @blspumderrata2023food",
        "alternative": "Excluded from 2023Q2; scaled by 0.8 from 2024Q2",
        "alternatives": [("leave_one_out", "food_no_190904"), ("leave_one_out", "food_fmli")],
    },
    {
        "rule": "Home internet's item code",
        "main": "UCC 690114, computer information services",
        "class": READING,
        "source": "@cepumddictionary",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Primary residence",
        "main": "Shelter and utilities for the current residence, by the CE's property codes",
        "class": READING,
        "source": "@garner2021, fn. 1; @garner2020, slide 40",
        "alternative": "Property codes ignored, except for rent-free units' own homes",
        "alternatives": [("leave_one_out", "current_residence_off")],
    },
    {
        "rule": "A home the unit left in the reference period",
        "main": "Excluded",
        "class": READING,
        "source": "@cepumddictionary",
        "alternative": "Included",
        "alternatives": [("leave_one_out", "former_home_kept")],
    },
    {
        "rule": "Another rented unit, land or business property",
        "main": "Excluded",
        "class": READING,
        "source": "@cepumddictionary",
        "alternative": "Included",
        "alternatives": [("leave_one_out", "other_property_kept")],
    },
    {
        "rule": "Owners' rent and renter utilities; renters' owned-home items",
        "main": "Excluded unless coded as the current home",
        "class": READING,
        "source": "@garner2021, fn. 1",
        "alternative": "Included",
        "alternatives": [("leave_one_out", "cross_tenure_kept")],
    },
    {
        "rule": "Renters' utilities",
        "main": "Current residence only",
        "class": READING,
        "source": "@garner2021, fn. 1; @garner2020, slide 40",
        "alternative": "Every property but a rented vacation home",
        "alternatives": [("leave_one_out", "renter_utilities_garner2021")],
    },
    {
        "rule": "Index year for each interview quarter",
        "main": "The quarter's collection year",
        "class": READING,
        "source": "@blsspmhome",
        "alternative": "Each quarter's reference period: not tested",
        "alternatives": [],
    },
    {
        "rule": "Slide 40's eight additional refinements",
        "main": "None by rule; from 2021Q2, FMLI's apparel summary omits five of them",
        "class": READING,
        "source": "@garner2020, slide 40",
        "alternative": "The clothing alternatives add those five back",
        "alternatives": [],
    },
    # Our assumptions
    {
        "rule": "Clothing",
        "main": "FMLI's apparel summary",
        "class": ASSUMPTION,
        "source": "Departs from @garner2021, fn. 1; @cestubs",
        "alternative": "Every grouped apparel code the summary omits, with men's suits from 2021Q2; the ten other-apparel codes from 2021Q2; each on the main run and the published-definitions run",
        "alternatives": [
            ("leave_one_out", "apparel_groupings"),
            ("leave_one_out", "apparel_ten_codes"),
            ("definition_run_apparel", "apparel_groupings"),
            ("definition_run_apparel", "apparel_ten_codes"),
        ],
    },
    {
        "rule": "Rent-free units (tenure code 5)",
        "main": "Included, with owners without mortgages",
        "class": ASSUMPTION,
        "source": "Departs from the sample @schild2023 describes; grouping as in @p60-290",
        "alternative": "Excluded; with renters; in the band only",
        "alternatives": [
            ("leave_one_out", "tenure5_excluded"),
            ("leave_one_out", "tenure5_renter"),
            ("leave_one_out", "tenure5_pooled_only"),
        ],
    },
    {
        "rule": "Rent-free units' utilities coded as a rented vacation property (code 42)",
        "main": "The unit's own home",
        "class": ASSUMPTION,
        "source": "Departs from the code's label; @cepumddictionary; @cecapi2015utilities",
        "alternative": "Excluded",
        "alternatives": [("leave_one_out", "rent_free_vacation_code_dropped")],
    },
    {
        "rule": "Rent-free units' records for a property neither owned nor rented",
        "main": "The unit's own home",
        "class": ASSUMPTION,
        "source": "@cepumddictionary; @cecapi2015utilities",
        "alternative": "Another property, so excluded",
        "alternatives": [("leave_one_out", "rent_free_unowned_code_dropped")],
    },
    {
        "rule": "Adults and children",
        "main": "Reference persons, spouses and partners as adults; other members under 18 as children",
        "class": ASSUMPTION,
        "source": "@cepumddictionary",
        "alternative": "FMLI's counts",
        "alternatives": [("leave_one_out", "unit_rule_fmli")],
    },
    {
        "rule": "Insurance covering several properties",
        "main": "First property it names, in the order current home, former home, vacation home, land or business property",
        "class": ASSUMPTION,
        "source": "None",
        "alternative": "The reverse order",
        "alternatives": [("leave_one_out", "insurance_least_current")],
    },
    {
        "rule": "Records whose property reference names no property",
        "main": "Included",
        "class": ASSUMPTION,
        "source": "None",
        "alternative": "Excluded",
        "alternatives": [("leave_one_out", "unresolved_property_dropped")],
    },
    {
        "rule": "Four housing items with no property code, from 2024Q2 (UCCs 230143, 230144, 270906, 270907)",
        "main": "Included for every tenure",
        "class": ASSUMPTION,
        "source": "@cestubs",
        "alternative": "Cross-tenure rule applied",
        "alternatives": [("leave_one_out", "no_property_code_cross_tenure")],
    },
    {
        "rule": "WIC from reference year 2020",
        "main": "None, in every state",
        "class": ASSUMPTION,
        "source": "None",
        "alternative": "Not tested on the main run",
        "alternatives": [],
    },
    # Data limits
    {
        "rule": "Restaurant alcohol, from 2023Q2",
        "main": "In food away from home",
        "class": DATA_LIMIT,
        "source": "@garner2021, fn. 1; @cepumddictionary; @ceimprovements",
        "alternative": "None possible: the files hold no separate amount",
        "alternatives": [],
    },
    # Construction
    {
        "rule": "Five imputation models",
        "main": "As in Appendix C",
        "class": CONSTRUCTION,
        "source": "@blsspmhome",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Percentile convention",
        "main": "Weighted midpoint distribution, band inclusive",
        "class": CONSTRUCTION,
        "source": "None",
        "alternative": "None",
        "alternatives": [],
    },
    {
        "rule": "Records with more than one reason for exclusion",
        "main": "Each removed once",
        "class": CONSTRUCTION,
        "source": "None",
        "alternative": "None needed",
        "alternatives": [],
    },
)

ALTERNATIVES = (
    {"key": ("run", "package_item_level"), "label": "Composite of component price indexes as the deflator", "cells": "all"},
    {"key": ("leave_one_out", "pay_kept"), "label": "Meals and rent as pay included", "cells": "all"},
    {"key": ("leave_one_out", "other_lodging_kept"), "label": "Other lodging included", "cells": "all"},
    {"key": ("leave_one_out", "vacation_kept"), "label": "Vacation homes included", "cells": "all"},
    {"key": ("leave_one_out", "home_equity_kept"), "label": "Home-equity loans and lines included", "cells": "all"},
    {"key": ("leave_one_out", "food_all_quarters"), "label": "80 percent rule on every quarter of the 2024 and 2025 pools", "cells": "2024-2025"},
    {"key": ("leave_one_out", "food_no_190904"), "label": "UCC 190904 excluded from 2023Q2", "cells": "all"},
    {"key": ("leave_one_out", "food_fmli"), "label": "UCC 190904 scaled by 0.8 from 2024Q2", "cells": "all"},
    {"key": ("leave_one_out", "current_residence_off"), "label": "Property codes ignored, except for rent-free units' own homes", "cells": "all"},
    {"key": ("leave_one_out", "former_home_kept"), "label": "Former home included", "cells": "all"},
    {"key": ("leave_one_out", "other_property_kept"), "label": "Other property included", "cells": "all"},
    {"key": ("leave_one_out", "cross_tenure_kept"), "label": "Cross-tenure items included", "cells": "all"},
    {"key": ("leave_one_out", "renter_utilities_garner2021"), "label": "Renters' utilities for every property but a rented vacation home", "cells": "all"},
    {"key": ("leave_one_out", "apparel_groupings"), "label": "Clothing: every grouped apparel code, with men's suits from 2021Q2", "cells": "all"},
    {"key": ("leave_one_out", "apparel_ten_codes"), "label": "Clothing: ten other-apparel codes from 2021Q2", "cells": "all"},
    {"key": ("definition_run_apparel", "apparel_groupings"), "label": "Clothing: every grouped apparel code, with men's suits from 2021Q2, published-definitions run", "cells": "all"},
    {"key": ("definition_run_apparel", "apparel_ten_codes"), "label": "Clothing: ten other-apparel codes from 2021Q2, published-definitions run", "cells": "all"},
    {"key": ("leave_one_out", "tenure5_excluded"), "label": "Rent-free units excluded", "cells": "all"},
    {"key": ("leave_one_out", "tenure5_renter"), "label": "Rent-free units with renters", "cells": "all"},
    {"key": ("leave_one_out", "tenure5_pooled_only"), "label": "Rent-free units in the band only", "cells": "all"},
    {"key": ("leave_one_out", "rent_free_vacation_code_dropped"), "label": "Rent-free units' code-42 utilities excluded", "cells": "all"},
    {"key": ("leave_one_out", "rent_free_unowned_code_dropped"), "label": "Rent-free units' records for a property neither owned nor rented excluded", "cells": "all"},
    {"key": ("leave_one_out", "unit_rule_fmli"), "label": "FMLI's adult and child counts", "cells": "all"},
    {"key": ("leave_one_out", "insurance_least_current"), "label": "Multi-property insurance by the reverse property order", "cells": "all"},
    {"key": ("leave_one_out", "unresolved_property_dropped"), "label": "Unresolved property references excluded", "cells": "all"},
    {"key": ("leave_one_out", "no_property_code_cross_tenure"), "label": "Cross-tenure rule on the four housing items with no property code", "cells": "all"},
)

# Gap-term rows for paper/tables/gap_terms.md, in this order: label, receipt
# term names summed for the row (level_gap_percent_of_bls.other_separate).
TERM_ROWS = (
    ("Shelter", ("shelter",)),
    ("Utilities", ("utilities",)),
    ("Food", ("food",)),
    ("Clothing", ("clothing",)),
    ("Telephone", ("telephone",)),
    ("Home internet", ("internet",)),
    ("Rental assistance", ("rental_assistance",)),
    ("School lunch", ("nslp",)),
    ("LIHEAP", ("liheap",)),
    ("WIC", ("wic",)),
    ("Broadband subsidies", ("broadband",)),
    ("Other (0.2 × FCSUti)", ("other",)),
)

# Stage rows for paper/tables/path.md (Appendix A), in this order.
# ("run", name, stage) reads components runs[name].years[y][stage];
# ("cumulative", stage) reads item_level.cumulative.years[y][stage].with_in_kind.
PATH_ROWS = (
    ("CE summaries, out-of-pocket spending", ("run", "fcsuti", "without_home_internet")),
    ("Add home internet", ("run", "fcsuti", "without_in_kind")),
    ("Add the five imputed benefits", ("cumulative", "broad")),
    ("Remove pay, other lodging and vacation homes", ("cumulative", "written_definition")),
    ("Remove home equity (the published-definitions run)", ("cumulative", "home_equity")),
    ("Remove cross-tenure items", ("cumulative", "cross_tenure")),
    ("Keep the current residence alone", ("cumulative", "current_residence")),
    ("Move to the member-file sample with rent-free units", ("cumulative", "sample")),
    ("Build food at home from 2024Q2 item records (the main run)", ("cumulative", "food_at_home")),
)
