# Consumption and price inputs for the aggregate-consumption rule

These files feed the aggregate-consumption projection rule, which grows a
threshold with the five-year average of per-capita personal consumption
expenditures (PCE), following Corinth (2023, AEI Economics Working Paper
2023-8, pp. 10–12). We retrieved every file on 2026-12-17 from the Federal
Reserve Bank of St. Louis. The underlying series come from the Bureau of
Economic Analysis (PCE) and the Bureau of Labor Statistics (population and
CPI). `SHA256SUMS` lists each file's hash.

## Vintages, in `vintages/`

ALFRED serves each series as it stood on a given date. A file named
`<series>_<year>.csv` holds the vintage as of February 15 of that year, from
`https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=<series>&vintage_date=<year>-02-15`.
By February 15 of year T+1, BLS has released December CPI for year T, and BEA
has released its first annual PCE estimate for year T.

| Series | What it holds | Vintages |
|---|---|---|
| `PCECA` | PCE, billions of dollars, annual | 2007–2026 |
| `CNP16OV` | Civilian noninstitutional population aged 16 and over, thousands, monthly | 2007–2026 |
| `A794RC0A052NBEA` | PCE per capita, dollars, annual | 2014–2026 |

ALFRED holds no vintage of `A794RC0A052NBEA` before 2014, so we do not store
one.

## Latest values, in this folder

From `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<series>` on
2026-12-17. BLS does not revise these not seasonally adjusted CPI series.
For 2005 onward, the scoring code checks them against the repository's
`data/bls_cpi_series.json` and uses that file's values.

| File | Series |
|---|---|
| `CPIAUCNS.csv` | CPI-U, all items |
| `CPIFABNS.csv` | CPI-U, food and beverages |
| `CPIAPPNS.csv` | CPI-U, apparel |
| `CUUR0000SAH1.csv` | CPI-U, shelter |
| `CUUR0000SAH2.csv` | CPI-U, fuels and utilities |
| `CUUR0000SEED.csv` | CPI-U, telephone services |
