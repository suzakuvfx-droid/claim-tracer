# Static Calibration of Three Steel Springs
Working paper. Data and analysis code are in the replication package (see README.md).

## Abstract
We calibrated three steel springs (A, B, C) by static loading with ten masses from 0 to 900 g. All three springs obey Hooke's law (R2 > 0.999 for every spring), with spring constants between 51.1 and 521.8 N/m.

## Methods
Masses were hung from each spring and the extension was read with a dial gauge (resolution 0.01 mm). Force F = m g with g = 9.81 m/s2. The spring constant k is the least-squares slope of F against the extension x (in metres). Raw data: data/loading.mat (masses in g, extensions in mm); code: code/fit_springs.m.

## Results
Table 1. Spring constants

| Spring | k (N/m) | R2 |
|---|---|---|
| A | 244.4 | 1.0000 |
| B | 521.8 | 0.9999 |
| C | 51.1 | 0.9993 |

The linear model fits all three springs closely (R2 > 0.999), so the springs can be used as linear force sensors over the full 0-900 g range.
