# Replicating Supplemental Poverty Measure thresholds from public data

[Read the paper](https://policyengine.org/us/spm-calculator/paper) ·
[Download the PDF](https://policyengine.org/us/spm-calculator/paper/web/index.pdf) ·
[Manuscript source](paper/index.qmd)

The render at
[spm-threshold-paper.vercel.app](https://spm-threshold-paper.vercel.app/)
is a snapshot of an earlier version, from September 13, 2026.

The Bureau of Labor Statistics calculates Supplemental Poverty Measure (SPM)
thresholds from spending on basic needs. The U.S. Census Bureau adjusts them
for family composition and local housing costs. We reconstruct the 2019–2025
national thresholds from public Consumer Expenditure (CE) Survey data and
compare them with the published thresholds. We add home internet spending
from the CE's item-level records, impute the five in-kind benefits BLS adds
to CE spending, and test sample sensitivities.

## Build and verify

```bash
python3 -B scripts/check_paper.py
python3 -B -m unittest discover -s tests -v
quarto render --to html
quarto render --to pdf
```

The guard and table generators use the Python standard library. Quarto
1.9.36 and TeX Live 2026 render the HTML and PDF to `_output/paper/`.
Clone with full tag history and check out the desired source commit.
The guard checks input hashes and forecast registrations, generates tables
and evaluation JSON in temporary storage, and compares outputs with the
recorded files. The tests check that input corruption fails verification
without changing source bytes.

The [experiment replay guide](docs/reproducing-experiments.md) supplies
commands, source links, and input requirements for the CE and ACS estimators.
The [data provenance](data/PROVENANCE.md) identifies each experimental
collection. The [forecast record](docs/forecast-record.md) keeps the
registration evidence and evaluations of the earlier forecasting
experiments, which the paper no longer reports; the guard still checks it
and their tables. These files distinguish table verification from
replication of the underlying survey estimates.

## Companion calculator

[SPM Calculator](https://github.com/PolicyEngine/spm-calculator) provides
standalone unit calculations, CE replication, rolling forecasts, and adapters
for PolicyEngine, Microcosm, and the Axiom rules engine. The paper reads the
published 2025 bases and housing shares from the calculator's projection
artifact: version 1.0.0 release candidate at commit
`78bae15f76152c6076dd909a09f6b63dc2ec8c34`, with content digest
`3d86d5c4c0423480e6b69b75d222ffa4a7a2639e4094df5ba2504af01be17173`.

The 2019–2025 retrospective experiment uses a separate implementation:
version 0.5.0 at commit
`0d7fa0d77b0a88064ab7b9fe70557309b5f7901f`.

The in-kind benefit experiment uses three receipts from spm-calculator, which
we keep in [`data/inkind`](https://github.com/PolicyEngine/spm-threshold-paper/tree/master/data/inkind)
with their provenance and checksums. The [imputation](https://github.com/PolicyEngine/spm-calculator/blob/83afa0c97c170026fe42b00ec703298a4447eaa8/spm_calculator/data/current/ce_inkind_replication_2019_2025.json)
is at commit `83afa0c97c170026fe42b00ec703298a4447eaa8`.
The [comparison with BLS's components](https://github.com/PolicyEngine/spm-calculator/blob/ca4d551834fe1ae594a972118cfd5829d5b97c26/spm_calculator/data/current/ce_inkind_bls_components_2019_2025.json)
and the [replicate-weight standard errors](https://github.com/PolicyEngine/spm-calculator/blob/ca4d551834fe1ae594a972118cfd5829d5b97c26/spm_calculator/data/current/ce_replicate_uncertainty_2019_2025.json)
are at commit `ca4d551834fe1ae594a972118cfd5829d5b97c26`.
To regenerate the receipts, run these scripts in spm-calculator at the
respective commits: `scripts/replicate_ce_inkind.py`
writes the imputation receipt, `scripts/compare_ce_inkind_bls_shares.py` the
comparison with BLS's components, and `scripts/estimate_ce_replicate_uncertainty.py`
the standard errors. The calculator's
[in-kind page at `ca4d551`](https://github.com/PolicyEngine/spm-calculator/blob/ca4d551834fe1ae594a972118cfd5829d5b97c26/docs/ce-inkind-imputation.md)
documents the item-level runs and lists the inputs each script needs, and
commit `83afa0c` holds the rental model behind the imputation receipt.
Before each render, the guard checks the receipts' hashes, recomputes each
threshold gap and standard error from the receipts' thresholds and replicate
thresholds, rebuilds the home internet term from its band means and checks
that the component terms sum to each gap. It also checks that the run
without home internet or benefits reproduces the retrospective replication
artifact. It also checks each receipt against the SHA-256 and
calculator commit that `scripts/inkind_inputs.py` pins, so replacing a receipt
takes a matching edit there.

The rental-assistance sensitivities come from this repository's
[`scripts/rent_sensitivity.py`](scripts/rent_sensitivity.py), which reruns the
calculator's rental model at commit `83afa0c` for reference year 2022 and writes
[`data/rent_sensitivity/rent_model_sensitivity_2022.json`](data/rent_sensitivity/rent_model_sensitivity_2022.json).
It needs an export of spm-calculator at that commit and the CE Interview
bundles for 2022 and 2023, and it checks both against the imputation receipt.
Its docstring gives the command. The guard checks the receipt's SHA-256, that
the committed script wrote it, and that its base case reproduces the
imputation receipt's 2022 rental assistance per assisted renter.

## Separate 2025 poverty-rate prediction

The [September 11 prediction](data/predictions/2025-spm-poverty-rates-2026-09-11.json)
predicts a 2025 SPM poverty rate of 13.2 percent overall, 14.3 percent
for children, and 14.6 percent for people 65 and over. The registration
precedes the Census release scheduled for September 15, 2026. It adds
the modeled 2024-to-2025 change to Census's
2024 rate. These development estimates remain provisional pending a
comparison on the qualified model and population release. The threshold-method
results do not depend on them. The prediction's checksum and timestamp proof
accompany the file; any subsequent estimate receives its own dated record.

Census published the 2025 rates on September 15: 13.1 percent overall,
13.4 percent for children, and 15.4 percent for people 65 and over. The
[dated grade](data/predictions/2025-spm-poverty-rates-2026-09-11.grade-2026-09-17.json)
records the comparison, and a rerun on the released runtime reproduced the
registered changes, so the registration needs no amendment. The code that
separates each miss into a threshold effect and a resource effect is in
[`analysis/prediction-grade-2025`](analysis/prediction-grade-2025).

## License

Code in this repository is released under the [MIT License](LICENSE). Original text and figures are released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) with attribution to PolicyEngine. Third-party data and materials keep their own terms.
