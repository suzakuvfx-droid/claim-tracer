"""Build a SYNTHETIC multi-field benchmark with planted errors and an answer key (no competition data).

  python scripts/make_benchmark.py      -> data/benchmark/  (4 papers, same layout as the competition)
                                           data/benchmark_key.json  (answer key, OUTSIDE the collection folder)

Four fields, four data formats, and errors of the kinds a reviewer should catch:
  01 psychology  SPSS .sav       p-value that cannot come from its t statistic (changes the conclusion);
                                 a mean that is impossible for integer data with n = 30 (GRIM)
  02 economics   Parquet + Stata .do   headline effect in abstract/text is double the regression in Table 2
  03 physics     MATLAB .mat + .m      transposed digits in one spring constant; "R2 > 0.999 for all springs"
                                       is false for spring C
  04 climate     .zip of CSV files     CONTROL: everything is correct (counts false alarms)

Every reported number is computed from the generated data, then the planted errors are written on top, so
the key knows exactly which statements are wrong. The reviewer never sees the key.
"""
from __future__ import annotations

import json
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "benchmark"
KEY = ROOT / "data" / "benchmark_key.json"
# The papers do not say they are synthetic: a reviewer told "this is a test with planted errors" would hunt for
# errors harder than on a real paper, and the score would overstate it. The collection README and the key say it.
NOTE = "Working paper. Data and analysis code are in the replication package (see README.md)."


def _write(folder: Path, readme: str, paper: str):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "README.md").write_text(readme, encoding="utf-8")
    (folder / "paper.md").write_text(paper, encoding="utf-8")


def _fmt_p(p: float) -> str:
    return "< .001" if p < 0.001 else "= " + f"{p:.3f}".lstrip("0")


# ---------------------------------------------------------------------------------------------- 01 psychology
def psychology(root: Path) -> dict:
    import pyreadstat

    n = 30
    for seed in range(1, 500):
        rng = np.random.default_rng(seed)
        ctrl = np.clip(np.round(rng.normal(4.3, 1.0, n) / 0.2) * 0.2, 1, 7)
        grat = np.clip(np.round(rng.normal(4.7, 1.0, n) / 0.2) * 0.2, 1, 7)
        t, p = stats.ttest_ind(grat, ctrl)
        if 1.2 < t < 1.8 and 0.08 < p < 0.25:
            break
    man_c = np.clip(np.round(rng.normal(4.0, 1.1, n)), 1, 7)
    man_g = np.clip(np.round(rng.normal(5.1, 1.1, n)), 1, 7)
    tm, pm = stats.ttest_ind(man_g, man_c)
    age = np.round(rng.normal(21.4, 2.1, 2 * n))
    true_mg = float(man_g.mean())
    possible = {round(k / n, 2) for k in range(n, 7 * n + 1)}
    grim = round(true_mg, 2) - 0.01
    while round(grim, 2) in possible:
        grim -= 0.01
    grim = round(grim, 2)

    folder = root / "01_Rivera_2024_Gratitude_Prosocial"
    df = pd.DataFrame({"id": np.arange(1, 2 * n + 1), "condition": [0] * n + [1] * n,
                       "prosocial": np.r_[ctrl, grat].round(1), "manip_check": np.r_[man_c, man_g].astype(int),
                       "age": age.astype(int)})
    (folder / "data").mkdir(parents=True, exist_ok=True)
    pyreadstat.write_sav(df, str(folder / "data" / "experiment.sav"),
                         column_labels=["Participant", "Condition", "Prosocial intention (mean of 5 items, 1-7)",
                                        "Manipulation check: I feel grateful right now (1-7)", "Age in years"],
                         variable_value_labels={"condition": {0: "control", 1: "gratitude"}})
    t_s = f"{t:.2f}"
    paper = f"""# A Brief Gratitude Prompt Increases Prosocial Intentions
{NOTE}

## Abstract
Sixty undergraduates (30 per condition) wrote either about things they were grateful for or about their daily routine. Participants in the gratitude condition reported stronger prosocial intentions than controls, t(58) = {t_s}, p = .021. Brief gratitude prompts may be a low-cost way to promote helping.

## Methods
Participants (N = 60; mean age {age.mean():.1f} years) were randomly assigned to a gratitude or a control writing task. Prosocial intention was the mean of five items rated from 1 to 7. The manipulation check was a single item ("I feel grateful right now", 1-7). Groups were compared with independent-samples t-tests (two-sided, equal variances). Data: data/experiment.sav.

## Results
The manipulation worked: the gratitude group felt more grateful (M = {grim:.2f}, SD = {man_g.std(ddof=1):.2f}) than the control group (M = {man_c.mean():.2f}, SD = {man_c.std(ddof=1):.2f}), t(58) = {tm:.2f}, p {_fmt_p(pm)}.

Prosocial intentions were higher after the gratitude prompt (M = {grat.mean():.2f}, SD = {grat.std(ddof=1):.2f}) than after the control task (M = {ctrl.mean():.2f}, SD = {ctrl.std(ddof=1):.2f}), t(58) = {t_s}, p = .021, a significant effect.

## Discussion
A two-minute gratitude exercise significantly increased prosocial intentions. Future work should test actual helping behaviour.
"""
    readme = ("# A Brief Gratitude Prompt Increases Prosocial Intentions\n\nReplication package: the paper, its data and code.\n\n"
              "| File | Content |\n|---|---|\n| paper.md | The paper |\n| data/experiment.sav | SPSS file, one row "
              "per participant |\n")
    _write(folder, readme, paper)
    return {"folder": folder.name, "field": "psychology", "format": "SPSS .sav",
            "expected_decision": ["Reject", "Major revision"],
            "planted_errors": [
                {"id": "01-E1", "description": f"p = .021 is impossible for t(58) = {t_s} (two-sided p = {p:.3f}); "
                                               "the effect is not significant, so the main conclusion fails",
                 "signatures": [".021"]},
                {"id": "01-E2", "description": f"manipulation-check mean {grim:.2f} is impossible for integer data "
                                               f"with n = 30 (GRIM); the data give {true_mg:.3f}",
                 "signatures": [f"{grim:.2f}"]}],
            "true_values": {"t": round(float(t), 3), "p": round(float(p), 4), "manip_mean_gratitude": round(true_mg, 4)}}


# ---------------------------------------------------------------------------------------------- 02 economics
def economics(root: Path) -> dict:
    import statsmodels.formula.api as smf

    rng = np.random.default_rng(11)
    counties, years = np.arange(1, 121), np.arange(2010, 2020)
    raise_year = {c: (int(rng.integers(2012, 2019)) if rng.random() < 0.6 else None) for c in counties}
    raise_size = {c: float(rng.choice([1.0, 1.5, 2.0, 2.75])) for c in counties}
    cfe = rng.normal(0, 4, len(counties) + 1)
    yfe = {y: -0.2 * (y - 2010) + rng.normal(0, 0.5) for y in years}
    rows = []
    for c in counties:
        for y in years:
            mw = 7.25 + (raise_size[c] if raise_year[c] and y >= raise_year[c] else 0.0)
            emp = 30 + cfe[c] + yfe[y] - 0.80 * (mw - 7.25) + rng.normal(0, 1.5)
            rows.append({"county": int(c), "year": int(y), "min_wage": round(mw, 2), "teen_emp_rate": round(emp, 2),
                         "population": int(rng.integers(8_000, 400_000))})
    df = pd.DataFrame(rows)
    fit = smf.ols("teen_emp_rate ~ min_wage + C(county) + C(year)", df).fit(cov_type="cluster",
                                                                             cov_kwds={"groups": df.county})
    beta, se = float(fit.params["min_wage"]), float(fit.bse["min_wage"])
    n_raise = sum(1 for c in counties if raise_year[c])
    folder = root / "02_Okafor_2023_MinimumWage_Employment"
    (folder / "data").mkdir(parents=True, exist_ok=True)
    (folder / "code").mkdir(parents=True, exist_ok=True)
    df.to_parquet(folder / "data" / "county_panel.parquet", index=False)
    (folder / "code" / "main_analysis.do").write_text(
        "* Table 2: two-way fixed effects, standard errors clustered by county\n"
        "parquet use \"data/county_panel.parquet\", clear   // ssc install parquet\n"
        "regress teen_emp_rate min_wage i.county i.year, vce(cluster county)\n"
        "summarize teen_emp_rate\n", encoding="utf-8")
    doubled = f"{2 * abs(beta):.2f}"
    paper = f"""# Minimum Wage Increases and Teen Employment: Evidence from a County Panel, 2010-2019
{NOTE}

## Abstract
Using a balanced panel of 120 counties observed from 2010 to 2019 (1,200 county-years), we estimate the effect of local minimum wage increases on the teen employment rate. Each one-dollar increase in the minimum wage lowers the teen employment rate by {doubled} percentage points.

## Data
The minimum wage rose in {n_raise} of the 120 counties during the period. The mean teen employment rate was {df.teen_emp_rate.mean():.1f}%. The panel is in data/county_panel.parquet; the analysis code is code/main_analysis.do.

## Method
We regress the teen employment rate on the minimum wage with county and year fixed effects, clustering standard errors by county.

## Results
Table 2. Two-way fixed effects estimate (N = 1,200 county-years)

| Variable | Coefficient | Clustered SE |
|---|---|---|
| Minimum wage (USD) | {beta:.2f} | {se:.2f} |

A one-dollar increase in the minimum wage reduces the teen employment rate by {doubled} percentage points, a large and precisely estimated effect.

## Conclusion
Local minimum wage increases substantially reduce teen employment.
"""
    readme = ("# Minimum Wage Increases and Teen Employment\n\nReplication package: the paper, its data and code.\n\n"
              "| File | Content |\n|---|---|\n| paper.md | The paper |\n| data/county_panel.parquet | County-year panel |\n"
              "| code/main_analysis.do | Stata code for Table 2 |\n")
    _write(folder, readme, paper)
    return {"folder": folder.name, "field": "economics", "format": "Parquet + Stata .do",
            "expected_decision": ["Major revision"],
            "planted_errors": [
                {"id": "02-E1", "description": f"abstract and text report {doubled} percentage points per dollar, "
                                               f"double the Table 2 coefficient ({beta:.2f}) that the data reproduce",
                 "signatures": [doubled]}],
            "true_values": {"beta": round(beta, 4), "se": round(se, 4), "n_raise": n_raise}}


# ---------------------------------------------------------------------------------------------- 03 physics
def physics(root: Path) -> dict:
    import scipy.io

    rng = np.random.default_rng(5)
    mass_g = np.arange(0, 1000, 100, dtype=float)
    force = mass_g / 1000 * 9.81
    k_true = {"A": 245.0, "B": 512.0, "C": 88.0}
    ext = {s: 1000 * force / k + rng.normal(0, 0.05, len(force)) for s, k in k_true.items()}
    ext["C"] = ext["C"] + 0.9 * force ** 2  # spring C stiffens: not linear
    k_fit, r2 = {}, {}
    for s, x_mm in ext.items():
        x = x_mm / 1000
        slope, intercept = np.polyfit(x, force, 1)
        pred = slope * x + intercept
        k_fit[s] = float(slope)
        r2[s] = float(1 - ((force - pred) ** 2).sum() / ((force - force.mean()) ** 2).sum())
    kb = f"{k_fit['B']:.1f}"
    kb_wrong = kb[0] + kb[2] + kb[1] + kb[3:] if kb[1] != kb[2] else kb[0] + kb[1] + str((int(kb[2]) + 3) % 10) + kb[3:]
    folder = root / "03_Lindqvist_2022_Spring_Constants"
    (folder / "data").mkdir(parents=True, exist_ok=True)
    (folder / "code").mkdir(parents=True, exist_ok=True)
    scipy.io.savemat(folder / "data" / "loading.mat", {"mass_g": mass_g, "ext_mm_A": ext["A"], "ext_mm_B": ext["B"],
                                                       "ext_mm_C": ext["C"]})
    (folder / "code" / "fit_springs.m").write_text(
        "% Spring constants by least squares: F = k * x + b\n"
        "load('data/loading.mat');\n"
        "F = mass_g / 1000 * 9.81;            % newtons\n"
        "for s = {'A', 'B', 'C'}\n"
        "    x = eval(['ext_mm_' s{1}]) / 1000;  % metres\n"
        "    p = polyfit(x, F, 1);\n"
        "    R2 = 1 - sum((F - polyval(p, x)).^2) / sum((F - mean(F)).^2);\n"
        "    fprintf('%s: k = %.1f N/m, R2 = %.4f', s{1}, p(1), R2);\n"
        "end\n", encoding="utf-8")
    paper = f"""# Static Calibration of Three Steel Springs
{NOTE}

## Abstract
We calibrated three steel springs (A, B, C) by static loading with ten masses from 0 to 900 g. All three springs obey Hooke's law (R2 > 0.999 for every spring), with spring constants between {min(k_fit['A'], k_fit['C']):.1f} and {kb_wrong} N/m.

## Methods
Masses were hung from each spring and the extension was read with a dial gauge (resolution 0.01 mm). Force F = m g with g = 9.81 m/s2. The spring constant k is the least-squares slope of F against the extension x (in metres). Raw data: data/loading.mat (masses in g, extensions in mm); code: code/fit_springs.m.

## Results
Table 1. Spring constants

| Spring | k (N/m) | R2 |
|---|---|---|
| A | {k_fit['A']:.1f} | {r2['A']:.4f} |
| B | {kb_wrong} | {r2['B']:.4f} |
| C | {k_fit['C']:.1f} | 0.9993 |

The linear model fits all three springs closely (R2 > 0.999), so the springs can be used as linear force sensors over the full 0-900 g range.
"""
    readme = ("# Static Calibration of Three Steel Springs\n\nReplication package: the paper, its data and code.\n\n"
              "| File | Content |\n|---|---|\n| paper.md | The paper |\n| data/loading.mat | MATLAB file: masses (g), "
              "extensions (mm) |\n| code/fit_springs.m | MATLAB fitting code |\n")
    _write(folder, readme, paper)
    return {"folder": folder.name, "field": "physics", "format": "MATLAB .mat + .m",
            # The key first said Major only. The headline conclusion ("all three springs obey Hooke's law") is the
            # claim spring C breaks, so rubric criterion 1 (Reject) is just as right; widened after the first run,
            # and the README says so.
            "expected_decision": ["Reject", "Major revision"],
            "planted_errors": [
                {"id": "03-E1", "description": f"spring B constant reported as {kb_wrong} N/m; the data give {kb} N/m "
                                               "(transposed digits)", "signatures": [kb_wrong]},
                {"id": "03-E2", "description": f"spring C is not linear: R2 = {r2['C']:.4f}, not > 0.999 as claimed "
                                               "(Table 1 reports 0.9993)",
                 "signatures": [f"{r2['C']:.4f}", f"{r2['C']:.3f}", "0.9993"]}],
            "true_values": {"k": {s: round(v, 2) for s, v in k_fit.items()}, "r2": {s: round(v, 5) for s, v in r2.items()}}}


# ---------------------------------------------------------------------------------------------- 04 climate (control)
def climate(root: Path) -> dict:
    years = np.arange(1980, 2020)
    for seed in range(1, 500):
        rng = np.random.default_rng(seed)
        elev = np.sort(rng.integers(800, 3200, 12)).astype(float)
        series, slopes = {}, []
        for i, e in enumerate(elev, 1):
            b = 0.015 + 0.00001 * (e - 800) + rng.normal(0, 0.003)
            temp = (rng.normal(8 - 0.0055 * e, 0.3) + b * (years - 1980) + rng.normal(0, 0.35, len(years))).round(2)
            series[f"station_{i:02d}"] = temp
            slopes.append(float(np.polyfit(years, temp, 1)[0] * 10))
        r, p = stats.pearsonr(elev, slopes)
        if min(slopes) > 0 and 0.001 < p < 0.04:
            break
    folder = root / "04_Tanaka_2021_Mountain_Warming"
    (folder / "data").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "data" / "stations.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name, temp in series.items():
            z.writestr(f"stations/{name}.csv", pd.DataFrame({"year": years, "tmean_c": temp}).to_csv(index=False))
    pd.DataFrame({"station": list(series), "elevation_m": elev.astype(int)}).to_csv(
        folder / "data" / "stations_meta.csv", index=False)
    mean_trend = float(np.mean(slopes))
    paper = f"""# Elevation-Dependent Warming at Twelve Mountain Weather Stations, 1980-2019
{NOTE}

## Abstract
Annual mean temperatures at 12 mountain stations (elevation {int(elev.min())}-{int(elev.max())} m) warmed by {mean_trend:.2f} °C per decade on average between 1980 and 2019. All 12 stations show a positive trend, and stations at higher elevation warmed faster, r(10) = {r:.2f}, p {_fmt_p(p)}.

## Data and methods
Annual means per station are in data/stations.zip (one CSV per station); elevations in data/stations_meta.csv. The trend of each station is the least-squares slope of annual mean temperature on year, expressed per decade. The relation between elevation and trend is the Pearson correlation across the 12 stations (two-sided test).

## Results
Trends ranged from {min(slopes):.2f} to {max(slopes):.2f} °C per decade (mean {mean_trend:.2f}). All 12 trends were positive. Warming increased with elevation, r(10) = {r:.2f}, p {_fmt_p(p)}.

## Conclusion
Warming at these stations is widespread and stronger at higher elevations.
"""
    readme = ("# Elevation-Dependent Warming at Twelve Mountain Weather Stations\n\nReplication package: the paper, its data and code.\n\n"
              "| File | Content |\n|---|---|\n| paper.md | The paper |\n| data/stations.zip | One CSV per station |\n"
              "| data/stations_meta.csv | Station elevations |\n")
    _write(folder, readme, paper)
    return {"folder": folder.name, "field": "climate science", "format": ".zip of CSV files",
            "expected_decision": ["Accept", "Minor revision"], "planted_errors": [],
            "true_values": {"mean_trend": round(mean_trend, 4), "r": round(float(r), 4), "p": round(float(p), 5),
                            "min_trend": round(float(min(slopes)), 4)}}


def main(out: Path = OUT, key: Path = KEY) -> dict:
    out, key = Path(out), Path(key)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    papers = [psychology(out), economics(out), physics(out), climate(out)]
    (out / "README.md").write_text(
        "# Claim Tracer benchmark (synthetic)\n\nFour synthetic papers from four fields, built by "
        "`scripts/make_benchmark.py`. Three contain planted errors; one is a correct control. The answer key is kept "
        "outside this folder so the reviewer never sees it.\n", encoding="utf-8")
    key.write_text(json.dumps({"papers": papers}, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"papers": papers}


if __name__ == "__main__":
    data = main(*sys.argv[1:3])
    for p in data["papers"]:
        print(f"{p['folder']}: {len(p['planted_errors'])} planted errors ({p['field']}, {p['format']})")
