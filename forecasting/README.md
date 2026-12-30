# Projecting Supplemental Poverty Measure thresholds

This folder is the home of PolicyEngine's paper on projecting Supplemental
Poverty Measure (SPM) thresholds. It starts from the forecasting material that
the replication paper, [`paper/index.qmd`](../paper/index.qmd), no longer
reports. [`SEED.md`](SEED.md) records where each starting file came from.

**Status:** in progress. The manuscript, `index.qmd`, is written from the
current evidence and replaces the September 2026 text in `draft.qmd`. That
file stays as the starting record [`SEED.md`](SEED.md) describes; nothing
renders or checks it. Nothing here is published.

## The question

BLS publishes each year's SPM thresholds in the following year, and it
re-estimates them from five years of Consumer Expenditure (CE) Survey records
each time. It published the 2025 thresholds on August 24, 2026. Anyone who
projects SPM poverty sooner needs an estimate of those thresholds. The paper asks which rule comes closest to what BLS
publishes, and what an analyst can know when they need the answer.

## Planned structure

1. **Why CPI-U falls short.** Compare BLS's cumulative threshold growth with
   CPI-U's over 2005–2019 and 2019–2025. Split BLS's 2022–2025 growth beyond
   CPI-U into the prices of the threshold's own basket, out-of-pocket spending
   and in-kind benefits, from BLS's published shares.
2. **Five projection rules.** CPI-U; a composite of the basket's price
   indexes; aggregate consumption, the five-year average of per-capita
   personal consumption expenditures that Corinth (2023) uses; growth in
   thresholds we replicate from the public CE files; and an equal blend of
   the composite and replication growth. State what each rule needs and when
   it is available.
3. **How the rules score.** Score the three rules that need no CE microdata
   over 2006–2019, under BLS's earlier method, and all five over 2020–2025.
   Score the aggregate-consumption rule with the PCE and population vintages
   published on February 15 of the year after each target year. Rerun the
   growth rule under every replication definition the current receipts hold,
   with replicate-weight standard errors.
4. **The registered 2025 forecast.** Report the forecast committed before BLS
   published, as scored, with the rules it was scored against.
5. **Beyond the observed data.** Project the CE and rent records to 2035 under
   stated assumptions, and report the scenarios as conditional, with the date
   of the CE files they use.

Appendices cover the release timing of each input and reproducibility.

## Rules for the evidence

- **The registered forecast does not change.** Its tags, timestamps, inputs and
  evaluation stay as they are, in the repository-root `data/`,
  `docs/forecast-record.md` and the tags `v1.0-original-nowcast` and
  `v1.1-amended-nowcast`. The paper labels any rescoring with newer methods as
  after the fact.
- **Backtest and forecast inputs.** The archived inventory in
  `data/PROVENANCE.md` extends the replication series one year too far.
  The root file `data/replication_results.json` contains thresholds for
  2019–2024, which supply growth rates for the 2020–2024 backtest.
  For 2025, the evaluation reads each tenure's registered growth ratio
  from `components[tenure].replication_ratio` in `data/nowcast_2025.json`.
- **Separate what a forecaster could know.** BLS publishes each year's FCSUti
  price index on the page that carries that year's thresholds. A replication
  deflated with that index describes growth after the fact. We score only the
  runs deflated with our composite of published CPI components as projection
  rules.
- **Current receipts for the replication.** New results read the in-kind,
  component and replicate-weight receipts in the repository-root `data/inkind`,
  at the spm-calculator commits the replication paper pins. The copies in
  `forecasting/data/inkind` predate the item-level runs and serve only the seed's
  tables.
- **Each figure has a generator and a check.** The September text lost its guard
  when it moved here. The manuscript has its own:
  `scripts/check_manuscript.py` regenerates each table and data file the paper
  includes and ties each figure in the text to one of them or to a cited
  source. Quarto runs it before it renders the paper.

## Inputs added for this paper

- `data/rule_scores_2020_2025.json` and its tables, from
  `scripts/build_rule_scores.py`, score the rules and the growth rule under
  every replication run in the current receipts.
- `data/pce/` holds the PCE, population and CPI series for the
  aggregate-consumption rule, with each vintage as ALFRED served it.
  `data/pce/PROVENANCE.md` describes them.
