# Benchmark score (synthetic papers with planted errors)

**Planted errors found: 5 of 5** · decisions as expected: 4 of 4 · flags on the error-free control paper: 1

| Paper | Field | Data format | Planted errors found | Other flags | Decision (expected) | Cost | Time |
|---|---|---|---|---|---|---|---|
| 01_Rivera_2024 | psychology | SPSS .sav | 2 / 2 | 5 | Reject (Reject or Major revision) | $0.87 | 153 s |
| 02_Okafor_2023 | economics | Parquet + Stata .do | 1 / 1 | 3 | Major revision (Major revision) | $0.71 | 125 s |
| 03_Lindqvist_2022 | physics | MATLAB .mat + .m | 2 / 2 | 4 | Reject (Reject or Major revision) | $0.69 | 112 s |
| 04_Tanaka_2021 | climate science | .zip of CSV files | 0 / 0 | 1 | Accept (Accept or Minor revision) | $0.51 | 88 s |

## Planted errors
- found: **01-E1** p = .021 is impossible for t(58) = 1.60 (two-sided p = 0.115); the effect is not significant, so the main conclusion fails
- found: **01-E2** manipulation-check mean 4.99 is impossible for integer data with n = 30 (GRIM); the data give 5.000
- found: **02-E1** abstract and text report 1.51 percentage points per dollar, double the Table 2 coefficient (-0.75) that the data reproduce
- found: **03-E1** spring B constant reported as 521.8 N/m; the data give 512.8 N/m (transposed digits)
- found: **03-E2** spring C is not linear: R2 = 0.9868, not > 0.999 as claimed (Table 1 reports 0.9993)

## Other flags (read by hand: false alarm or real extra finding)
- 01_Rivera_2024: C5: reported A two-minute gratitude exercise significantly increased prosocial intentions | reproduced Positive but non-significant difference (p = .115); age-adjusted p = .167; excluding the one ceiling score p = .195; power at observed d = 0.35 | The conclusion rests entirely on the significance of the primary test (C4), which does not hold in the shared data. My own robustness checks (not in th
- 01_Rivera_2024: The replication package is described as containing analysis code, but no code file is present.
- 01_Rivera_2024: One participant in a sample described as undergraduates is aged 16, without comment.
- 01_Rivera_2024: Groups differ somewhat in age (control 21.9 vs gratitude 21.0, p = .099). This is compatible with chance under randomisation and adjusting for age does not change the conclusion, but baseline balance is not reported.
- 01_Rivera_2024: The study is underpowered for an effect of the observed size (about 35% power; roughly 93 per group would be needed for 80%), so the non-significant result is inconclusive.
- 02_Okafor_2023: The qualitative description of the effect as large and substantial rests on the overstated figure. The reproduced effect is about 2.6% of the mean teen employment rate per dollar.
- 02_Okafor_2023: The population variable is implausible: it swings widely year to year within the same county (mean within-county coefficient of variation about 0.55). It is not used in the paper's regression but raises a question about data provenance.
- 02_Okafor_2023: The only table is numbered Table 2; no Table 1 exists in the paper.
- 03_Lindqvist_2022: C7: reported All three springs usable as linear force sensors over 0-900 g | reproduced Max linear-calibration force error: A 0.2%, B 0.6%, C 6.7% of full scale | A and B are adequately linear. For C a linear calibration gives force errors up to 0.59 N (6.7% of full scale) and a spurious 0.59 N intercept at zero load, so it cannot serve as a linear sensor over the full range.
- 03_Lindqvist_2022: Spring C shows strong, systematic curvature, so the Hooke's-law and linear-sensor conclusions do not hold for it. R2 alone is a weak linearity test, and the paper shows no residual analysis.
- 03_Lindqvist_2022: The stored extensions are not rounded to the stated 0.01 mm gauge resolution, and the scatter for A and B (RMS about 0.04 mm) is several times that resolution. The file may therefore not hold raw gauge readings.
- 03_Lindqvist_2022: The code fits a slope plus intercept, but intercepts are never reported. For spring C the intercept is far from zero (0.59 N at zero load).
- 04_Tanaka_2021: The paper and README state that analysis code is part of the replication package, but the folder contains only the paper, the station zip and the metadata CSV; no code is provided.
