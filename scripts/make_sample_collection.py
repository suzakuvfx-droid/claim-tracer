"""Create a small SYNTHETIC collection (same layout as the competition) for tests and demos.

  python scripts/make_sample_collection.py            -> data/sample_collection/

Paper 01 reports 226 completers, but its data has 221: a planted inconsistency the reviewer should catch.
Paper 02 re-uses the same data file (shared data) and claims a finding that conflicts with paper 01.
No competition data is used.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "sample_collection"

PAPER2 = """Exercise and Sleep Latency in Older Adults: A Secondary Analysis
(Synthetic example paper written for pipeline testing.)

Abstract
We re-analysed the trial data of the exercise and sleep study. Daily aerobic exercise did not reduce sleep onset latency compared with health education (difference 1 minute, p = 0.62). PSQI improved by 3.1 points with exercise.

Methods
We used the shared trial dataset (data/trial_outcomes.csv) and compared sleep onset latency change between the two arms among completers with a two-sided t-test.

Results
Among completers, sleep onset latency decreased by 12 minutes with exercise and by 11 minutes with health education (difference 1 minute, p = 0.62). The PSQI improvement was 3.1 versus 0.4 points.

Conclusion
Exercise improves subjective sleep quality but not sleep onset latency.
"""


def make_table(seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = 240
    group = np.array(["exercise"] * 120 + ["control"] * 120)
    completed = np.ones(n, dtype=int)
    completed[rng.choice(n, 19, replace=False)] = 0  # 221 completers (the paper says 226)
    age = rng.normal(71.4, 4.0, n).round(1)
    age += round(71.4 - age.mean(), 2)
    female = (rng.random(n) < 0.58).astype(int)

    def exact(mean, sd, size):
        x = rng.normal(mean, sd, size)
        return (x - x.mean() + mean).round(3)

    ex, ct = group == "exercise", group == "control"
    psqi, sol, weight = np.zeros(n), np.zeros(n), np.zeros(n)
    for mask, m_psqi, m_sol, m_w in ((ex, 3.1, 12.0, -0.6), (ct, 0.4, 2.0, -0.3)):
        idx = np.where(mask & (completed == 1))[0]
        psqi[idx], sol[idx], weight[idx] = exact(m_psqi, 2.0, len(idx)), exact(m_sol, 9.0, len(idx)), exact(m_w, 1.5, len(idx))
    df = pd.DataFrame({"id": np.arange(1, n + 1), "group": group, "completed": completed, "age": age,
                       "female": female, "psqi_improvement": psqi, "sol_decrease_min": sol, "weight_change_kg": weight})
    for col in ("psqi_improvement", "sol_decrease_min", "weight_change_kg"):
        df.loc[df.completed == 0, col] = np.nan
    return df


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    table = make_table()
    p1 = OUT / "01_Demo_2026_Exercise_Sleep"
    p2 = OUT / "02_Demo_2026_Sleep_Latency"
    for p in (p1, p2):
        (p / "data").mkdir(parents=True)
        table.to_csv(p / "data" / "trial_outcomes.csv", index=False)
    shutil.copy(ROOT / "data" / "sample" / "paper.txt", p1 / "paper.txt")
    (p2 / "paper.txt").write_text(PAPER2, encoding="utf-8")
    (p1 / "README.md").write_text("# Effects of Daily Aerobic Exercise on Sleep Quality in Older Adults\n\n"
                                  "Synthetic test paper. data/trial_outcomes.csv: one row per randomised participant "
                                  "(completed = 1 if the participant finished the trial).\n", encoding="utf-8")
    (p2 / "README.md").write_text("# Exercise and Sleep Latency in Older Adults\n\nSynthetic secondary analysis "
                                  "of the same trial data.\n", encoding="utf-8")
    (OUT / "README.md").write_text("# Synthetic sample collection\n\nTwo synthetic papers for testing.\n",
                                   encoding="utf-8")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
