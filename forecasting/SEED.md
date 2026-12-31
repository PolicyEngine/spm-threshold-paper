# Where the forecasting paper's starting material came from

The [README](README.md) holds the paper's plan. This file records the source
of each file the folder started with. On 2026-11-28, Max Ghenis
decided that the forecasting material becomes its own paper, to start after
the replication paper landed. The replication paper
(`paper/index.qmd`, "Replicating Supplemental Poverty Measure thresholds from
public data") no longer reports this material.

Every file listed below except `SEED.md` comes from commit
`db25f11164f7031c1705fbf80d77c725bf8afa17` of
`PolicyEngine/spm-threshold-paper`, but not every file copies its source
whole. The tables, the in-kind receipts in `forecasting/data/inkind/` and three
of the scripts copy their sources unchanged. `references.bib` copies the 18
entries the draft cites. The five scripts that write files each change two
lines, and `build_inkind_tables.py` changes a third. `draft.qmd` assembles line
ranges of the paper under a new title and `bibliography` path, and adds a
header comment, two new headings and the labels in Appendix C. The next section
lists each change. Nothing here is rendered or published, and CI runs one
script from this folder:

- `_quarto.yml` renders only `paper/index.qmd`, and this folder has no
  `_quarto.yml` of its own.
- CI runs `scripts/check_paper.py`, which does not reach `forecasting/`, and
  `unittest discover -s tests`, where `tests/test_forecasting_seed.py` runs
  `build_inkind_tables.py` and checks the two in-kind tables.

## Files and their sources

Line numbers refer to the source file at `db25f11`.

| File | Source at `db25f11` | Changes |
|---|---|---|
| `draft.qmd` | `paper/index.qmd`; see the next section for line ranges | New title and no subtitle, new `bibliography` path, a header comment, two new section headings, and the labels in Appendix C |
| `references.bib` | `bibliography/references.bib`: the 18 entries the draft cites, at lines 86–94 (p60-287), 124–132 (sehsd2026), 141–148 (wheaton2021), 150–159 (parolin2022), 172–178 (creamer2025), 180–189 (wimer2016), 191–198 (nasem2019), 220–229 (giannone2008), 242–251 (croushore2001), 264–271 (schild2023), 273–280 (bls2025thresholds), 300–306 (cbodata2026), 308–314 (spmtechnical), 326–331 (acs2024accuracy), 333–339 (acs2024pumd), 341–347 (blscpi2025shutdown), 349–355 (blsce2025shutdown) and 357–363 (spmcalculator2026) | None; entries keep their source order |
| `tables/backtest.md` | `paper/tables/backtest.md`, whole file (6 lines); written by `scripts/build_tables.py` 110–202 | None |
| `tables/nowcast.md` | `paper/tables/nowcast.md`, whole file (5 lines); `scripts/build_tables.py` 204–216 | None |
| `tables/replication.md` | `paper/tables/replication.md`, whole file (8 lines); `scripts/build_tables.py` 90–108 | None |
| `tables/correction.md` | `paper/tables/correction.md`, whole file (20 lines); `scripts/build_tables.py` 62–74 | None |
| `tables/package_errors.md` | `paper/tables/package_errors.md`, whole file (20 lines); `scripts/build_tables.py` 76–88 | None |
| `tables/evaluation.md` | `paper/tables/evaluation.md`, whole file (7 lines); `scripts/evaluate_nowcast_2025.py` 69–101 | None |
| `tables/evaluation_main.md` | `paper/tables/evaluation_main.md`, whole file (6 lines); `scripts/evaluate_nowcast_2025.py` 103–130 | None |
| `tables/evaluation_levels.md` | `paper/tables/evaluation_levels.md`, whole file (5 lines); `scripts/evaluate_nowcast_2025.py` 132–151 | None |
| `tables/evaluation_levels_main.md` | `paper/tables/evaluation_levels_main.md`, whole file (5 lines); `scripts/evaluate_nowcast_2025.py` 132–151 | None |
| `tables/composite_validation.md` | `paper/tables/composite_validation.md`, whole file (8 lines); `scripts/evaluate_nowcast_2025.py` 153–202 | None |
| `tables/current_projection.md` | `paper/tables/current_projection.md`, whole file (9 lines); `scripts/build_current_tables.py` 263–317 | None |
| `tables/rolling_projection.md` | `paper/tables/rolling_projection.md`, whole file (10 lines); `scripts/build_current_tables.py` 56–77 | None |
| `tables/rolling_validation.md` | `paper/tables/rolling_validation.md`, whole file (15 lines); `scripts/build_current_tables.py` 79–170 | None |
| `tables/inkind_accounting.md` | `paper/tables/inkind_accounting.md`, whole file (11 lines); `scripts/build_inkind_tables.py` 113–146 | None |
| `tables/inkind_growth.md` | `paper/tables/inkind_growth.md`, whole file (14 lines), with its CPI-U row; `scripts/build_inkind_tables.py` 60 writes that row | None |
| `scripts/build_tables.py` | `scripts/build_tables.py`, whole file (218 lines) | Lines 17 and 20 |
| `scripts/evaluate_nowcast_2025.py` | `scripts/evaluate_nowcast_2025.py`, whole file (222 lines) | Lines 25 and 28 |
| `scripts/build_current_tables.py` | `scripts/build_current_tables.py`, whole file (321 lines) | Lines 13 and 181 |
| `scripts/build_inkind_tables.py` | `scripts/build_inkind_tables.py`, whole file (177 lines), the version that still writes the CPI-U row and `inkind_accounting.md` | Lines 24, 162 and 166 |
| `scripts/import_rolling_forecast.py` | `scripts/import_rolling_forecast.py`, whole file (79 lines) | Lines 23 and 29 |
| `scripts/rolling_inputs.py` | `scripts/rolling_inputs.py`, whole file (114 lines); imported by `build_current_tables.py` and `import_rolling_forecast.py` | None |
| `scripts/inkind_inputs.py` | `scripts/inkind_inputs.py`, whole file (1,237 lines); imported by `build_inkind_tables.py` | None |
| `scripts/verify_commitments.py` | `scripts/verify_commitments.py`, whole file (79 lines); `scripts/check_paper.py` calls it | None |
| `data/inkind/ce_inkind_replication_2019_2025.json` | `data/inkind/ce_inkind_replication_2019_2025.json`, whole file | None |
| `data/inkind/ce_inkind_bls_components_2019_2025.json` | `data/inkind/ce_inkind_bls_components_2019_2025.json`, whole file | None |
| `data/inkind/ce_replicate_uncertainty_2019_2025.json` | `data/inkind/ce_replicate_uncertainty_2019_2025.json`, whole file | None |
| `data/inkind/provenance.json` | `data/inkind/provenance.json`, whole file | None |
| `data/inkind/SHA256SUMS` | `data/inkind/SHA256SUMS`, whole file | None |
| `SEED.md` | New, as `README.md` until the paper started | |

The scripts import only each other and the Python standard library.

### Line ranges in `draft.qmd`

| Part of `draft.qmd` | Lines of `paper/index.qmd` at `db25f11` |
|---|---|
| Author block | 4–8 |
| `format` block | 12–27 |
| Abstract | 29–47, through "real spending."; then 54, from "From BLS's published", through 61 |
| "Introduction" | Heading 64; paragraphs 74–104 |
| "Projecting thresholds" through the end of "Conditional forecasts beyond available microdata" | 756–1140 |
| "Threshold growth beyond CPI-U" (new heading) | 559–569, through "percent." on 569; then 598–654 |
| "Discussion" | Heading 1141; paragraphs 1151–1183 |
| "Appendix A: replication benchmark" | 1189–1207 |
| "Appendix B: reproducibility" | Heading 1208; paragraphs 1220–1235, 1252–1259 and 1272–1306 |
| "Appendix C: moved sentences" (new heading) | 149–153; 206; the sentence on 236–237; 318–319; the sentence on 1215–1218 |

At `db25f11`, lines 2–3 of `paper/index.qmd` gave the title "Calculating and
projecting Supplemental Poverty Measure thresholds" and the subtitle "Public
consumption data, rolling forecasts, and a pre-committed 2025 validation".
`draft.qmd` takes the new title "Projecting Supplemental Poverty Measure
thresholds" and drops the subtitle.

The abstract keeps the db25f11 sentences on the projection rules, CPI-U, the
nowcast, the 2035 projections and the shares of growth beyond CPI-U. It drops
the sentences on home internet and in-kind benefits that the replication paper
keeps.

Appendix C holds single sentences the replication paper cut from sections it
keeps. The sentence on lines 1215–1218 is the one whose last clause the
replication paper dropped from Appendix B.

## What the experiments used

Calculator commits in `PolicyEngine/spm-calculator`:

| Commit | Use |
|---|---|
| `d2746cfacce072f599ffb1788eb195777c6ca9ca` | The five-year benchmark and the 2025 nowcast (`data/nowcast_2025.json`, `data/replication_results.json`, `data/bls_cpi_series.json`, `data/threshold_series.json`) |
| `0d7fa0d77b0a88064ab7b9fe70557309b5f7901f` | The spm-calculator 0.5.0 development commit, used by the 2019–2025 retrospective experiment (`data/current/ce_replication_2019_2025.json`) and `current_projection.md` |
| `78bae15f76152c6076dd909a09f6b63dc2ec8c34` | The 1.0.0 release candidate behind the rolling projection artifact `data/current/rolling_forecast_2026_09_09.json`, with content digest `3d86d5c4c0423480e6b69b75d222ffa4a7a2639e4094df5ba2504af01be17173` |
| `83afa0c97c170026fe42b00ec703298a4447eaa8` | The in-kind receipts in `forecasting/data/inkind/`, behind `inkind_accounting.md` and the CPI-U row of `inkind_growth.md` |

Evidence that stays where it is, untouched:

- The tags `v1.0-original-nowcast` (the original nowcast) and
  `v1.1-amended-nowcast` (the amended nowcast). `scripts/verify_commitments.py`
  pins their tag objects, commits and nowcast hashes.
- `docs/forecast-record.md`, the registration evidence and supporting
  evaluations. It links `../paper/tables/evaluation.md`,
  `../paper/tables/evaluation_main.md` and `../data/evaluation_2025.json` by
  relative path.
- `data/PROVENANCE.md` and `docs/reproducing-experiments.md`, the input
  provenance and the replay guide.
- `data/COMMITMENT-MANIFEST.txt`, `data/COMMITMENT-AMENDMENT-2026-09-08.txt`,
  `data/nowcast_rate_impact.json`, `data/census_wp2026_17_rates.json`, the
  `data/SHA256SUMS*` manifests and their OpenTimestamps (`.ots`) proofs.

The replication paper's guard requires `docs/forecast-record.md`,
`data/PROVENANCE.md` and `docs/reproducing-experiments.md` to equal their
bytes at commit `20bfbe1abcb83b4f9f60fbe54789144321ff62b0` (tag
`paper-supporting-evidence-2026-09-13`). Cite them at that commit:

- <https://github.com/PolicyEngine/spm-threshold-paper/blob/20bfbe1abcb83b4f9f60fbe54789144321ff62b0/docs/forecast-record.md>
- <https://github.com/PolicyEngine/spm-threshold-paper/blob/20bfbe1abcb83b4f9f60fbe54789144321ff62b0/data/PROVENANCE.md>
- <https://github.com/PolicyEngine/spm-threshold-paper/blob/20bfbe1abcb83b4f9f60fbe54789144321ff62b0/docs/reproducing-experiments.md>

## Inputs stay in the repository-root `data/`, except the in-kind receipts

Nothing in `data/` moved. The seed reads every input but the in-kind receipts
from the repository-root `data/`, because these hash manifests lock its files
in place:

- `data/SHA256SUMS`, timestamped with OpenTimestamps and pinned by
  `verify_commitments.py`
- `data/current/SHA256SUMS`
- `data/current/ROLLING_SHA256SUMS`

Moving a file would break those checks, so the seed holds no copies of those
files.

The replication paper can replace the receipts in the repository-root
`data/inkind/`, and the seed's `inkind_inputs.py` accepts only the schemas it
names. So `forecasting/data/inkind/` holds a copy of that folder's five files
as they stood at `db25f11`, and `build_inkind_tables.py` reads the copy. The
copied `SHA256SUMS` and `provenance.json` still list each file under its
repository-root path, `data/inkind/<name>`. `load_inkind` looks each name up in
the folder it reads, so it checks the copies. `shasum -c` on the copied
manifest would check the repository-root files instead.

| Generator | Reads | Writes under `--output-root` |
|---|---|---|
| `build_tables.py` | `data/threshold_series.json`, `nowcast_2025.json`, `replication_results.json`, `bls_cpi_series.json` | `paper/tables/`: correction, package_errors, replication, backtest, nowcast |
| `evaluate_nowcast_2025.py` | `data/bls_2025_thresholds.json`, `nowcast_2025.json`, `bls_cpi_series.json`, `threshold_series.json`; `data/nowcast_2025.json` at tag `v1.0-original-nowcast` | `paper/tables/`: evaluation, evaluation_main, evaluation_levels, evaluation_levels_main, composite_validation; `data/evaluation_2025.json` |
| `build_current_tables.py` | `data/current/spm-release.json`, `ce_replication_2019_2025.json`, and the rolling artifact with `rolling_provenance.json` and `ROLLING_SHA256SUMS` | `paper/tables/`: current_projection, rolling_projection, rolling_validation, and the replication paper's current_release, current_replication and current_sensitivity |
| `build_inkind_tables.py` | `forecasting/data/inkind/` (all files), `data/current/ce_replication_2019_2025.json`, `data/threshold_series.json`, `data/bls_2025_thresholds.json` | `paper/tables/`: inkind_accounting, inkind_growth, and the replication paper's inkind_amounts, inkind_series and inkind_levels |
| `import_rolling_forecast.py` | `git show` of the artifact at calculator commit `78bae15` in a clone passed as `--calculator-repo` | `data/current/`: the rolling artifact, `rolling_provenance.json`, `ROLLING_SHA256SUMS` |

## Changes to the copied scripts

Each of the five scripts that writes files differs from its `db25f11`
original in the first two lines below, and `build_inkind_tables.py` also
differs in the third. Every other line is identical:

1. `REPO = Path(__file__).resolve().parents[2]` replaces `.parent.parent` or
   `.parents[1]`. From `forecasting/scripts/`, the old expression would
   resolve to `forecasting/` and look for `forecasting/data/`.
2. `--output-root` has `required=True` in place of `default=REPO`. A bare run
   now stops with an argument error, so it cannot overwrite `paper/tables/`,
   `data/evaluation_2025.json` or `data/current/`.
3. In `build_inkind_tables.py`, `load_inkind` reads
   `REPO / "forecasting" / "data" / "inkind"` in place of
   `REPO / "data" / "inkind"`.

`import_rolling_forecast.py` uses `REPO` only as the old default, so its first
change only keeps the constant correct. The docstrings still show bare runs
such as `uv run python scripts/build_tables.py`, and `build_tables.py` still
calls itself the only writer of `paper/tables/*.md`. `build_inkind_tables.py`
and `inkind_inputs.py` still say that the receipts are in `data/inkind`. The
copies keep those lines unchanged, so they describe the original layout.

## Regenerating and checking the tables

Use a full clone with its tags, because `evaluate_nowcast_2025.py` reads the
tag `v1.0-original-nowcast`. From the repository root:

```sh
tmp=$(mktemp -d)
python3 -B forecasting/scripts/build_tables.py --output-root "$tmp"
python3 -B forecasting/scripts/evaluate_nowcast_2025.py --output-root "$tmp"
python3 -B forecasting/scripts/build_current_tables.py --output-root "$tmp"
python3 -B forecasting/scripts/build_inkind_tables.py --output-root "$tmp"
for f in forecasting/tables/*.md; do
  cmp "$f" "$tmp/paper/tables/$(basename "$f")"
done
cmp data/evaluation_2025.json "$tmp/data/evaluation_2025.json"
python3 -B -c 'import sys; from pathlib import Path; sys.path.insert(0, "forecasting/scripts"); from verify_commitments import verify_commitments; print(verify_commitments(Path(".").resolve()) or "commitments verified")'
rm -rf "$tmp"
```

To re-import the rolling artifact, run
`python3 -B forecasting/scripts/import_rolling_forecast.py --calculator-repo
<spm-calculator clone> --output-root "$tmp"`. Then compare the three files in
`$tmp/data/current/` with `data/current/`. The clone must contain commit
`78bae15`. The tables do not need this step while `data/current/` holds the
artifact.

On 2026-11-28, every generator ran this way with Python 3.14 and exited 0.
All 25 output files matched `db25f11` byte for byte:

- the 21 tables, including the six that belong to the replication paper
- `data/evaluation_2025.json`
- the three imported `data/current/` files

`verify_commitments` returned no failures.

Those runs read the in-kind receipts from the repository-root `data/inkind/`,
whose bytes the copies in `forecasting/data/inkind/` keep. On 2026-11-30,
`build_inkind_tables.py` read the copies and wrote the same five tables.
`tests/test_forecasting_seed.py` repeats that run without the repository-root
`data/inkind/`. It checks `inkind_accounting.md` and `inkind_growth.md` against
the files in `tables/` and against the hashes below.

SHA-256 of each table copy, equal to `git show db25f11:paper/tables/<name>`:

| Table | SHA-256 |
|---|---|
| backtest.md | `feb93869f6d4808b7b2a50ffd3b2053f201c56348054080f13b19683178d77f1` |
| composite_validation.md | `7fb7783faf55a3697bf5e8f78bd9a77153a9bb035f6d4a2acbd58e32b63995be` |
| correction.md | `b9d54ce63bd850e48fb2a9a5d010c3c5fd1e5d46bce2ad2ea919d136e17bee8b` |
| current_projection.md | `1614755296f7f40f8d3e74a244a0dbab699427c002f1b0981e7904eb04383ba7` |
| evaluation.md | `109dd21f10cd3279feb724fbbe5dc098a223955fee3fc9dc12a90779a4c7f575` |
| evaluation_levels.md | `1d9c4ab4ad52cc719d0b6a8cb999b78ddd17193f7394a406b4c29c3b9648516a` |
| evaluation_levels_main.md | `449df1bef8f58dfdd84575b742dc7db05415605d7ff98972b94131e518009895` |
| evaluation_main.md | `9470e69bb87f5d48a8de17578f5dbb265a2962ab37863d319829dec1e9891a39` |
| inkind_accounting.md | `3d6d1b6d71184310204f9271a97b650c6f47918c3a2c15047a2af26a0c4c383a` |
| inkind_growth.md | `a52a457bacbb37980e358e4ddb7145a8aad5c8754bc2664a9c5434f295d12a5e` |
| nowcast.md | `deeb96e672e7cc5e1e519e50c719fa0025ce2ba7855b6d90b8764f04f7d5fb25` |
| package_errors.md | `a26642496ce58eb17508eecd5d74b312f9798b71a6a1a033e8c852ccd1d4110b` |
| replication.md | `29fe5406ef6abbf48eb654b2a0bdf1779f3155b080503f4b4e6c2ec3817d9119` |
| rolling_projection.md | `b67aa368514253612eed804917ca3451410bbff89b0f1f54947100e2e5096e64` |
| rolling_validation.md | `157b6c7746772bff031bc2c82c41e9513c12cc0c91f0293803bcba319553a356` |

## Relation to the replication paper's checks

The main generators in `scripts/` still write the forecast tables to
`paper/tables/`. The replication paper's guard, `scripts/check_paper.py`,
regenerates those tables and checks them byte for byte, but the replication
paper no longer includes them. It no longer writes the CPI-U row, so
`paper/tables/inkind_growth.md` lacks it; `tables/inkind_growth.md` here keeps
it.

At `db25f11`, `scripts/check_paper.py` and `tests/test_paper_guard.py` held the
pins that checked this prose against the data. They tied every number in the
abstract, the figures in the forecasting sections and Appendix A, the
accounting of growth beyond CPI-U, and the Appendix B commit identities and
forecast-record link. Nothing checks `draft.qmd` now. To restore those checks for the new paper, start from
`git show db25f11:scripts/check_paper.py` and
`git show db25f11:tests/test_paper_guard.py`.

## Known gaps

- `draft.qmd` cites `@sec-inkind` and `@tbl-inkind-growth`, which name a
  section and a table of the replication paper. They do not resolve here.
  The draft does not include `tables/inkind_growth.md`.
- The abstract's "over those years" referred to 2022–2025 in an abstract
  sentence that the draft omits.
- The draft relies on methods that only the replication paper describes, such
  as the replication's composite CPI and its in-kind imputation.
- `evaluate_nowcast_2025.py` needs the repository's tags, and
  `import_rolling_forecast.py` needs a separate spm-calculator clone. The
  tables themselves need only the repository-root `data/`,
  `forecasting/data/inkind/` and the tags.
