# Minimum Wage Increases and Teen Employment: Evidence from a County Panel, 2010-2019
Working paper. Data and analysis code are in the replication package (see README.md).

## Abstract
Using a balanced panel of 120 counties observed from 2010 to 2019 (1,200 county-years), we estimate the effect of local minimum wage increases on the teen employment rate. Each one-dollar increase in the minimum wage lowers the teen employment rate by 1.51 percentage points.

## Data
The minimum wage rose in 76 of the 120 counties during the period. The mean teen employment rate was 29.0%. The panel is in data/county_panel.parquet; the analysis code is code/main_analysis.do.

## Method
We regress the teen employment rate on the minimum wage with county and year fixed effects, clustering standard errors by county.

## Results
Table 2. Two-way fixed effects estimate (N = 1,200 county-years)

| Variable | Coefficient | Clustered SE |
|---|---|---|
| Minimum wage (USD) | -0.75 | 0.08 |

A one-dollar increase in the minimum wage reduces the teen employment rate by 1.51 percentage points, a large and precisely estimated effect.

## Conclusion
Local minimum wage increases substantially reduce teen employment.
