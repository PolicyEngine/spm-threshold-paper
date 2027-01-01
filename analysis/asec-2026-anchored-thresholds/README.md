# 2025 SPM poverty with thresholds anchored to 2024

Computed September 15, 2026, the day Census released *Poverty in the United States: 2025* (P60-290), from the 2026 CPS ASEC public-use person file (`asecpub26csv.zip`, `pppub26.csv`, posted at www2.census.gov/programs-surveys/cps/datasets/2026/march/).

## Replication

Person weight `MARSUPWT`. SPM poverty (`SPM_POOR`): 13.11 percent of all people, 13.39 percent of children, 12.28 percent of people 18 to 64, 15.38 percent of people 65 and over; 44,390 thousand people and 9,653 thousand children below the threshold. Published (Table 8): 13.1 / 13.4 / 12.3 / 15.4; 44,390 and 9,657 thousand. Official poverty (`PERLIS` = 1 within `POV_UNIV` = 1): 10.20 / 13.41 / 9.20 / 9.77 against 10.2 / 13.4 / 9.2 / 9.8.

## Anchoring

Each unit's `SPM_POVTHRESHOLD` is scaled by tenure so that the national two-adult, two-child base equals its 2024 value (BLS corrected series: owners with a mortgage 39,231; owners without 32,879; renters 39,220) times the CPI-U ratio Census used for the 2025 official thresholds (32,649 / 31,812 = 1.02631). Tenure codes were verified from the implied 2025 bases (`SPM_POVTHRESHOLD / (SPM_EQUIVSCALE × SPM_GEOADJ)`): 1 = 41,323, 2 = 34,326, 3 = 41,701. The equivalence scale and geographic adjustment stay at their published 2025 values. A person is poor when `SPM_RESOURCES` is below the anchored threshold.

| SPM poverty rate, percent | 2024 (re-based, P60-290 Table 5) | 2025 published (public-use file) | 2025 at 2024 thresholds × CPI-U | 2025 at 2024 thresholds × C-CPI-U |
| --- | ---: | ---: | ---: | ---: |
| All people | 13.04 | 13.11 | 12.31 | 12.29 |
| Under 18 | 13.46 | 13.39 | 12.31 | 12.30 |
| 18 to 64 | 12.23 | 12.28 | 11.55 | 11.53 |
| 65 and over | 15.13 | 15.38 | 14.66 | 14.62 |

Threshold growth beyond CPI-U adds 0.80 points for all people, 1.09 for children, 0.73 for people 18 to 64 and 0.72 for people 65 and over, rounded after subtracting the unrounded rates (for children, 13.3913 − 12.3060 = 1.0853). [`analysis/prediction-grade-2025`](../prediction-grade-2025) starts from Census's 2025 rates in Table 5 instead of the public-use file: 13.40 for children and 15.37 for people 65 and over. Its threshold effect is therefore 0.71 for people 65 and over; for the other groups it matches the figures here. By tenure: renters 23.96 published against 22.13 anchored, owners without a mortgage 11.89 against 11.49, owners with a mortgage 6.00 against 5.67.

Measured from Census's 2024 rates, the resources step (the anchored 2025 rate minus the 2024 rate) is −0.73 points for all people, −1.15 for children, −0.68 for people 18 to 64 and −0.47 for people 65 and over.

The chained variant uses C-CPI-U (`SUUR0000SA0`) annual means, 174.372 for 2024 and 178.697 for 2025 (eleven months; October 2025 was not published), a ratio of 1.02480; recent C-CPI-U values are interim.

## Files

- `replicate_and_anchor.py`: run in a directory containing `pppub26.csv`; it prints the results. The optional argument is the price factor (default 32649/31812; 1.02480 for the chained variant).
- `anchored_results.json`, `anchored_results_chained.json`: outputs.
- `waterfall.py`, `waterfall_data.json`: the chart of the resources and threshold steps, and its rates (2024 from P60-290 Table 5, 2025 from the public-use file, to four decimals).
- `bls_ccpi.json`: BLS API response for `SUUR0000SA0` and `CUUR0000SA0`, 2024 to 2025.

## By state and by detailed age

`state_age_anchored.py` extends the recomputation to the 51 states (from `hhpub26.csv` `GESTFIPS`, joined to the person file on `H_SEQ`) and to detailed age groups, with standard errors from the 160 ASEC replicate weights (`asec_csv_repwgt_2026.csv`; variance = 4/160 times the sum of squared replicate deviations; `PWWGT0` is approximately equal to `MARSUPWT`/100). Outputs: `state_age_results.json`, `by_state.csv`. `effect_over_2se` compares the threshold effect with twice its standard error before rounding; it is true for 30 of the 51 states. The three CSV files are all in `asecpub26csv.zip`. Run it with the directory that holds them as the first argument and the output directory as the second:

```
python state_age_anchored.py CSV_DIR OUT_DIR
```

## State tile maps

`state_tile_map.py` renders a state tile map: an 11 by 8 grid with teal shading, the layout of the PolicyEngine slides' state map. The CSV needs a `state` column with postal abbreviations (the 50 states and DC) and the two columns named by `--value` and `--se` (default `effect_pp` and `effect_se`). `--logo` adds the PolicyEngine teal wordmark PNG from policyengine-app-v2 (`app/public/assets/logos/policyengine/teal.png`). It needs Playwright with its Chromium (`playwright install chromium`).

The post uses this layout twice. The defaults draw the 2025 threshold effect:

```
uv run --with playwright --with pandas python state_tile_map.py by_state.csv effect.png
```

The three-year average SPM rate (P60-290 Table 17, 2023 to 2025, with margins of error) needs its own labels:

```
uv run --with playwright --with pandas python state_tile_map.py census_table17_state_3yr.csv average.png \
  --value spm_pct --se spm_moe \
  --title "SPM poverty by state, 2023 to 2025 average" \
  --subtitle "Percent of all people below the SPM threshold, three-year average" \
  --us "United States: 13.0" \
  --bins "9:under 9%,12:9 to 12%,15:12 to 15%,18:15 to 18%,99:18% and up" \
  --note "Three-year averages, so states are comparable at CPS sample sizes; margins of error run about 1 to 2 points for most states. Tiles are equal in size, so the layout is about position, not area." \
  --source "Source: U.S. Census Bureau, Poverty in the United States: 2025, Table 17. Percent of people below the SPM threshold."
```
