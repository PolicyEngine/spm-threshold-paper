# Projecting Supplemental Poverty Measure thresholds

This folder is the home of PolicyEngine's paper on projecting Supplemental
Poverty Measure (SPM) thresholds. It starts from the forecasting material that
the replication paper, [`paper/index.qmd`](../paper/index.qmd), no longer
reports. [`SEED.md`](SEED.md) records where each starting file came from.

**Status:** in progress. `draft.qmd` still holds the September 2026 text. We
will replace it with a manuscript written from the current evidence, in
`index.qmd`. Nothing here is published.

## The question

BLS publishes each year's SPM thresholds in the following year, and it
re-estimates them from five years of Consumer Expenditure (CE) Survey records
each time. It published the 2025 thresholds on August 24, 2026. Anyone who
projects SPM poverty sooner needs an estimate of those thresholds. The paper asks which rule comes closest to what BLS
publishes, and what an analyst can know when they need the answer.

## Planned structure

1. **Why CPI-U falls short.** Split BLS's 2022–2025 threshold growth beyond
   CPI-U into the prices of the threshold's own basket, out-of-pocket spending
   and in-kind benefits, from BLS's published shares.
2. **Four projection rules.** CPI-U; a composite of the basket's price indexes;
   growth in thresholds we replicate from the public CE files; and an equal
   blend of the last two. State what each rule needs and when BLS releases it.
3. **How the rules score for 2020–2025.** Compare one-year projections with
   BLS's corrected thresholds, then rerun the growth rule under every
   replication definition the current receipts hold, with replicate-weight
   standard errors.
4. **The registered 2025 forecast.** Report the forecast committed before BLS
   published, as scored, with the rules it was scored against.
5. **Beyond the observed data.** Project the CE and rent records to 2035 under
   stated assumptions, and report the scenarios as conditional.

Appendices cover the benchmark replication and reproducibility.

## Rules for the evidence

- **The registered forecast does not change.** Its tags, timestamps, inputs and
  evaluation stay as they are, in the repository-root `data/`,
  `docs/forecast-record.md` and the tags `v1.0-original-nowcast` and
  `v1.1-amended-nowcast`. The paper labels any rescoring with newer methods as
  after the fact.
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
  when it moved here. The new manuscript gets its own before it renders.

## What the draft still lacks

- The CE inputs behind the projections to 2035 date from September 9, 2026. BLS
  released the 2025 CE microdata on October 29, 2026, with no interviews from
  October or November 2025. The scenarios need a rerun on those files, or a
  plain statement of their date.
- The September text cites a section and a table of the replication paper, and
  it relies on methods that only that paper describes.
