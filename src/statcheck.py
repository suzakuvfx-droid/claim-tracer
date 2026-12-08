"""Statcheck-style consistency check of reported statistics: works for papers of any field, even without data.

For every test statistic reported in APA style with its p-value -- t(df) = x, F(df1, df2) = x, chi2(df) = x,
r(df) = x, z = x -- the p-value is recomputed from the statistic and its degrees of freedom and compared with the
reported one, allowing for the rounding of both (the idea of statcheck, Nuijten et al. 2016). For ratio measures
reported with a 95% CI -- OR/RR/HR (95% CI lo-hi), p -- the CI and the p-value must agree on significance
(a CI that excludes 1 means p < .05).

The result is a hint for the reviewer, never a verdict: a mismatch can also be a one-sided test, a correction for
multiple testing or a typo. The quote is the verbatim text, so it can be cited and checked like any other quote.
"""
from __future__ import annotations

import math
import re

from scipy import stats

ALPHA = 0.05
# one character for one character, so positions in the normalised text are positions in the original
_NORMALISE = str.maketrans({"¼": "=", "−": "-", "–": "-", "—": "-", "χ": "X", "²": "2", "≤": "<", "≥": ">",
                            " ": " ", " ": " ", " ": " ", "×": "x"})
_NUM = r"-?\d*\.\d+|-?\d+(?:\.\d+)?"
_POS = r"\d*\.\d+|\d+(?:\.\d+)?"
_P = (r"[\s,;:(\[]{0,4}[pP]\s*(?P<cmp>[<>=])\s*"
      r"(?P<p>\d*\.?\d+(?:\s*x\s*10\s*-\s*\d+|[eE]-\d+)?)")
_TESTS = {
    "t": re.compile(rf"(?<![\w.])t\s*\(\s*(?P<df>\d+(?:\.\d+)?)\s*\)\s*=\s*(?P<stat>{_NUM}){_P}"),
    "F": re.compile(rf"(?<![\w.])F\s*\(\s*(?P<df1>\d+(?:\.\d+)?)\s*,\s*(?P<df2>\d+(?:\.\d+)?)\s*\)\s*=\s*"
                    rf"(?P<stat>{_POS}){_P}"),
    "chi2": re.compile(rf"(?:(?<![\w.])X\s?2|\bchi-?squared?|\bchi2)\s*\(\s*(?P<df>\d+)(?:\s*,\s*[Nn]\s*=\s*[\d,]+)?"
                       rf"\s*\)\s*=\s*(?P<stat>{_POS}){_P}", re.IGNORECASE),
    "r": re.compile(rf"(?<![\w.])r\s*\(\s*(?P<df>\d+)\s*\)\s*=\s*(?P<stat>{_NUM}){_P}"),
    "z": re.compile(rf"(?<![\w.])[zZ]\s*=\s*(?P<stat>{_NUM}){_P}"),
}
_RATIO = re.compile(rf"\b(?P<kind>a?OR|RR|a?HR|IRR)\s*[=:]?\s*(?P<est>{_POS})\s*[,;]?\s*\(?\s*95\s*%\s*"
                    rf"(?:CI|confidence interval)\s*[,:]?\s*(?P<lo>{_POS})\s*(?:-|to|,)\s*(?P<hi>{_POS})\s*\)?{_P}")


def _decimals(num: str) -> int:
    mant = re.split(r"[xeE]", num)[0].strip()
    return len(mant.split(".")[1]) if "." in mant else 0


def _parse_p(raw: str) -> tuple[float, float, float]:
    """Reported p as (value, low, high): the interval it can be rounded from."""
    raw = raw.replace(" ", "")
    m = re.match(r"(\d*\.?\d+)(?:x10-(\d+)|[eE]-(\d+))?$", raw)
    mant, exp = float(m.group(1)), int(m.group(2) or m.group(3) or 0)
    half = 0.5 * 10 ** -_decimals(m.group(1))
    scale = 10 ** -exp
    return mant * scale, max(0.0, (mant - half) * scale), (mant + half) * scale


def _p_two_sided(kind: str, x: float, g: dict) -> float:
    if kind == "t":
        return 2 * stats.t.sf(abs(x), float(g["df"]))
    if kind == "F":
        return stats.f.sf(x, float(g["df1"]), float(g["df2"]))
    if kind == "chi2":
        return stats.chi2.sf(x, float(g["df"]))
    if kind == "r":
        df = float(g["df"])
        r = min(abs(x), 0.999999)
        return 2 * stats.t.sf(r * math.sqrt(df / (1 - r * r)), df)
    return 2 * stats.norm.sf(abs(x))


def _significance(lo: float, hi: float) -> bool | None:
    return True if hi < ALPHA else False if lo >= ALPHA else None


def _reported_significance(cmp: str, p: float) -> bool | None:
    if cmp == "<":
        return True if p <= ALPHA else None
    if cmp == ">":
        return False if p >= ALPHA else None
    return p < ALPHA


def _result(kind, text, m, consistent, computed, sig_rep, sig_comp, note=""):
    # plain Python types: scipy returns numpy floats/bools, which the dossier's JSON cannot store
    return {"test": kind, "quote": text[m.start():m.end()], "start": m.start(),
            "reported_p": f"{m.group('cmp')} {m.group('p')}", "computed_p": round(float(computed), 6),
            "consistent": bool(consistent),
            "decision_error": bool(not consistent and sig_rep is not None and sig_comp is not None
                                   and sig_rep != sig_comp),
            "note": note}


def check_text(text: str) -> list[dict]:
    """Every reported statistic with a p-value in `text`, checked; sorted by position."""
    norm = (text or "").translate(_NORMALISE)
    out, taken = [], []
    for kind, rx in _TESTS.items():
        for m in rx.finditer(norm):
            if any(a <= m.start() < b for a, b in taken):
                continue
            try:
                x = float(m.group("stat"))
                half = 0.5 * 10 ** -_decimals(m.group("stat"))
                p_hi = _p_two_sided(kind, max(0.0, abs(x) - half), m.groupdict())  # smaller statistic, larger p
                p_lo = _p_two_sided(kind, abs(x) + half, m.groupdict())
                p_mid = _p_two_sided(kind, x, m.groupdict())
                rep, rep_lo, rep_hi = _parse_p(m.group("p"))
            except (ValueError, AttributeError, ZeroDivisionError):
                continue
            cmp = m.group("cmp")
            consistent = (p_lo <= rep_hi and p_hi >= rep_lo) if cmp == "=" else \
                (p_lo < rep) if cmp == "<" else (p_hi > rep)
            note = ""
            if not consistent and kind in {"t", "z", "r"} and cmp == "=" and p_lo / 2 <= rep_hi and p_hi / 2 >= rep_lo:
                note = "matches a one-sided test"
            out.append(_result(kind, text, m, consistent, p_mid, _reported_significance(cmp, rep),
                               _significance(p_lo, p_hi), note))
            taken.append((m.start(), m.end()))
    for m in _RATIO.finditer(norm):
        try:
            est, lo, hi = float(m.group("est")), float(m.group("lo")), float(m.group("hi"))
            rep, _, _ = _parse_p(m.group("p"))
            se = (math.log(hi) - math.log(lo)) / (2 * 1.959964)
            computed = 2 * stats.norm.sf(abs(math.log(est)) / se) if se > 0 else 0.0
        except (ValueError, AttributeError, ZeroDivisionError):
            continue
        excludes_null = lo > 1 or hi < 1
        sig_rep = _reported_significance(m.group("cmp"), rep)
        borderline = m.group("cmp") == "=" and 0.045 <= rep <= 0.055  # rounding of the CI decides it
        inside = lo <= est <= hi
        consistent = inside and (borderline or sig_rep is None or sig_rep == excludes_null)
        note = "" if inside else "estimate outside its own confidence interval"
        r = _result(m.group("kind"), text, m, consistent, computed, sig_rep, excludes_null, note)
        r["decision_error"] = bool(inside and not consistent)
        out.append(r)
    return sorted(out, key=lambda r: r["start"])


def check_bundle(bundle) -> list[dict]:
    """check_text over every PDF page (paper and supplements) of a paper, with file and page for citing."""
    found = []
    for rel, pages in bundle.page_text.items():
        for i, page in enumerate(pages, 1):
            for r in check_text(page):
                r.pop("start", None)
                found.append({"source": rel, "page": i, **r})
    return found


def summary_for_prompt(results: list[dict], limit: int = 15) -> str:
    """A short note for the reviewer: how many statistics were checked and which ones do not add up."""
    if not results:
        return ""
    bad = [r for r in results if not r["consistent"]]
    lines = [f"Automatic statistics check (deterministic, statcheck-style): {len(results)} reported test results "
             f"with p-values found; {len(bad)} do not match the p-value recomputed from the statistic"
             + (":" if bad else ".")]
    for r in bad[:limit]:
        extra = "; the significance decision changes" if r["decision_error"] else ""
        extra += f"; {r['note']}" if r["note"] else ""
        lines.append(f"- {r['source']} p.{r['page']}: \"{r['quote']}\" -> recomputed p = {r['computed_p']:.4g}{extra}")
    if bad:
        lines.append("Check each one (run_python) before reporting it: a mismatch can also be a one-sided test, a "
                     "correction for multiple testing or a typo. Cite the paper page and your run.")
    return "\n".join(lines)
