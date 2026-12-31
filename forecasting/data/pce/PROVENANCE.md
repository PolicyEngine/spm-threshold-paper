# Consumption and price inputs for the aggregate-consumption rule

These files feed the aggregate-consumption projection rule, which grows a
threshold with the five-year average of per-capita personal consumption
expenditures (PCE), following Corinth (2023, AEI Economics Working Paper
2023-8, pp. 10–12). We retrieved every file on 2026-12-17 from the Federal
Reserve Bank of St. Louis. The underlying series come from the Bureau of
Economic Analysis (PCE) and the Bureau of Labor Statistics (population and
CPI). FRED marks each of these series "Public Domain: Citation Requested".
`SHA256SUMS` lists each file's hash.

## Vintages, in `vintages/`

ALFRED serves each series as it stood on a given date. A file named
`<series>_<year>.csv` holds the vintage as of February 15 of that year, from
`https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=<series>&vintage_date=<year>-02-15`.
The rule for target year T needs PCE and population through year T−1 and CPI
through December of year T. Each February 15 vintage of year T+1 holds annual
PCE through year T, except the 2016, 2019 and 2026 vintages, which end with
year T−1. Each holds
monthly population through January of year T+1.

| Series | What it holds | Vintages |
|---|---|---|
| `PCECA` | PCE, billions of dollars, annual | 2007–2026 |
| `CNP16OV` | Civilian noninstitutional population aged 16 and over, thousands, monthly | 2007–2026 |
| `A794RC0A052NBEA` | PCE per capita, dollars, annual | 2014–2026 |

ALFRED holds no vintage of `A794RC0A052NBEA` before 2014, so we do not store
one.

## Latest values, in this folder

From `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<series>` on
2026-12-17. The rule takes CPI for years before 2005 from these files. For
2005 onward, the scoring code checks them against the repository's
`data/bls_cpi_series.json` and uses that file's values.

| File | Series |
|---|---|
| `CPIAUCNS.csv` | CPI-U, all items |
| `CPIFABNS.csv` | CPI-U, food and beverages |
| `CPIAPPNS.csv` | CPI-U, apparel |
| `CUUR0000SAH1.csv` | CPI-U, shelter |
| `CUUR0000SAH2.csv` | CPI-U, fuels and utilities |
| `CUUR0000SEED.csv` | CPI-U, telephone services |
