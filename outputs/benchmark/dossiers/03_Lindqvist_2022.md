# Review dossier: 03_Lindqvist_2022
**Review and reproduction: Static Calibration of Three Steel Springs (Lindqvist 2022)**

**Recommendation:** Reject (confidence: High)  
**Reproduction:** 2 verified · 5 contradicted · 0 impossible to assess  
**Citations:** 60 checked against the files (60 with the exact quote found), 0 discarded

## 1. Summary (99 words)
The paper reports static calibration of three steel springs (A, B, C) loaded with ten masses from 0 to 900 g. Spring constants are least-squares slopes of force against extension. It claims all three springs obey Hooke's law (R2 > 0.999 for each), with k = 244.4, 521.8 and 51.1 N/m, and concludes that all three can serve as linear force sensors over the full range. Re-running the authors' fit on the shared data reproduces spring A fully, but gives k = 512.8 N/m for B and R2 = 0.9868 for C, and shows spring C is strongly non-linear.

## 2. Main claims
C1. The calibration used ten masses from 0 to 900 g for each of three springs.  
   Stated at: [03_Lindqvist_2022 · paper.md p.1 · "ten masses from 0 to 900 g"] ✓
C2. Spring A has k = 244.4 N/m with R2 = 1.0000.  
   Stated at: [03_Lindqvist_2022 · paper.md p.1 · "| A | 244.4 | 1.0000 |"] ✓
C3. Spring B has k = 521.8 N/m with R2 = 0.9999.  
   Stated at: [03_Lindqvist_2022 · paper.md p.1 · "| B | 521.8 | 0.9999 |"] ✓
C4. Spring C has k = 51.1 N/m with R2 = 0.9993.  
   Stated at: [03_Lindqvist_2022 · paper.md p.1 · "| C | 51.1 | 0.9993 |"] ✓
C5. All three springs obey Hooke's law, with R2 > 0.999 for every spring.  
   Stated at: [03_Lindqvist_2022 · paper.md p.1 · "All three springs obey Hooke's law (R2 > 0.999 for every spring)"] ✓
C6. The spring constants lie between 51.1 and 521.8 N/m.  
   Stated at: [03_Lindqvist_2022 · paper.md p.1 · "spring constants between 51.1 and 521.8 N/m"] ✓
C7. All three springs can be used as linear force sensors over the full 0-900 g range.  
   Stated at: [03_Lindqvist_2022 · paper.md p.1 · "so the springs can be used as linear force sensors over the full 0-900 g range"] ✓

## 3. Evidence check

| Claim | Verdict | Reproduction | Reported | Reproduced |
|---|---|---|---|---|
| C1 | Supported | Verified | Ten masses, 0 to 900 g | 10 masses, min 0 g, max 900 g (100 g steps) |
| C2 | Supported | Verified | k = 244.4 N/m, R2 = 1.0000 | k = 244.4 N/m, R2 = 1.0000 |
| C3 | Partially supported | Contradicted | k = 521.8 N/m, R2 = 0.9999 | k = 512.8 N/m (SE 1.48), R2 = 0.9999 |
| C4 | Partially supported | Contradicted | k = 51.1 N/m, R2 = 0.9993 | k = 51.1 N/m, R2 = 0.9868 |
| C5 | Not supported | Contradicted | R2 > 0.999 for every spring; all obey Hooke's law | R2 = 1.0000 (A), 0.9999 (B), 0.9868 (C); C is strongly non-linear |
| C6 | Partially supported | Contradicted | 51.1 to 521.8 N/m | 51.1 to 512.8 N/m |
| C7 | Partially supported | Contradicted | All three springs usable as linear force sensors over 0-900 g | Max linear-calibration force error: A 0.2%, B 0.6%, C 6.7% of full scale |

**C1: Supported / Verified.** The mass vector in data/loading.mat has ten values from 0 to 900 g, as described.
Evidence: [03_Lindqvist_2022 · paper.md p.1 · "ten masses from 0 to 900 g"] ✓; [03_Lindqvist_2022 · analysis run R2 · "n masses 10 min 0.0 max 900.0"] ✓

**C2: Supported / Verified.** A Python re-implementation of fit_springs.m (first-order polyfit of F on x in metres, centred R2) matches both numbers to the reported rounding. A quadratic term is not significant, so spring A is linear.
Evidence: [03_Lindqvist_2022 · paper.md p.1 · "| A | 244.4 | 1.0000 |"] ✓; [03_Lindqvist_2022 · code/fit_springs.m L6-L7 · "p = polyfit(x, F, 1);"] ✓; [03_Lindqvist_2022 · analysis run R2 · "A: recomputed k = 244.4 N/m, R2 = 1.0000"] ✓; [03_Lindqvist_2022 · analysis run R1 · "quad term t=0.029 p=0.9776"] ✓

**C3: Partially supported / Contradicted.** R2 reproduces, but the slope from the authors' own method is 512.8, not 521.8 N/m. The 9.0 N/m gap is about six standard errors, so it is not rounding. Through-origin and inverse-regression variants also give about 513. The pattern suggests a digit transposition, but that is my inference, not something the files document.
Evidence: [03_Lindqvist_2022 · paper.md p.1 · "| B | 521.8 | 0.9999 |"] ✓; [03_Lindqvist_2022 · analysis run R2 · "B: recomputed k = 512.8 N/m, R2 = 0.9999 | reported k = 521.8"] ✓; [03_Lindqvist_2022 · analysis run R1 · "k=512.8282 N/m intercept=0.00366 R2=0.999934 se=1.4752"] ✓; [03_Lindqvist_2022 · analysis run R1 · "B through origin: k=513.1304"] ✓; [03_Lindqvist_2022 · analysis run R1 · "B x~F: 1/slope=512.8622"] ✓

**C4: Partially supported / Contradicted.** The slope reproduces, but the R2 from the authors' formula on the full ten-point linear fit is 0.9868, not 0.9993. Values near 0.9993 appear only for a quadratic fit or for three-point sub-ranges, neither of which is the method described. The single k is also only a range-average, because the spring is non-linear (see C5).
Evidence: [03_Lindqvist_2022 · paper.md p.1 · "| C | 51.1 | 0.9993 |"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C: recomputed k = 51.1 N/m, R2 = 0.9868 | reported k = 51.1, R2 = 0.9993"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C: quadratic F~x fit R2 = 0.9994"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C subrange 3 6 k=54.1 R2=0.9993"] ✓

**C5: Not supported / Contradicted.** The claim holds for A and B but fails for C. Spring C softens under load: extension per 100 g more than doubles across the range, local stiffness falls monotonically from about 81 to 38 N/m, linear-fit residuals are U-shaped with RMS 6.3 mm against a 0.01 mm gauge, and a quadratic term is overwhelmingly significant. A quadratic fit brings residuals down to the A/B noise level.
Evidence: [03_Lindqvist_2022 · paper.md p.1 · "All three springs obey Hooke's law (R2 > 0.999 for every spring)"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C R2 > 0.999 for full range? False"] ✓; [03_Lindqvist_2022 · analysis run R2 · "first step = 12.08 mm, last step = 25.91 mm; ratio last/first = 2.15"] ✓; [03_Lindqvist_2022 · analysis run R1 · "local k (N/m): [81.2 71.5 63.5 56.8 51.7 47.7 43.6 40.7 37.9]"] ✓; [03_Lindqvist_2022 · analysis run R2 · "RMS = 6.288 mm; max|res| = 10.41 mm"] ✓; [03_Lindqvist_2022 · analysis run R1 · "quad term t=486.180 p=4.113e-17"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C: quadratic x~F fit R2 = 1.000000; RMS resid = 0.034 mm"] ✓

**C6: Partially supported / Contradicted.** The lower bound reproduces. The upper bound carries over the Table 1 error for spring B. The lower bound also comes from the non-linear spring C, where the fitted k depends on the load range used.
Evidence: [03_Lindqvist_2022 · paper.md p.1 · "spring constants between 51.1 and 521.8 N/m"] ✓; [03_Lindqvist_2022 · analysis run R2 · "recomputed range of k: 51.1 to 512.8 N/m"] ✓

**C7: Partially supported / Contradicted.** A and B are adequately linear. For C a linear calibration gives force errors up to 0.59 N (6.7% of full scale) and a spurious 0.59 N intercept at zero load, so it cannot serve as a linear sensor over the full range.
Evidence: [03_Lindqvist_2022 · paper.md p.1 · "so the springs can be used as linear force sensors over the full 0-900 g range"] ✓; [03_Lindqvist_2022 · analysis run R2 · "A: max |F - Fhat| = 0.016 N = 0.2% of full scale"] ✓; [03_Lindqvist_2022 · analysis run R2 · "B: max |F - Fhat| = 0.049 N = 0.6% of full scale"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C: max |F - Fhat| = 0.588 N = 6.7% of full scale"] ✓; [03_Lindqvist_2022 · analysis run R1 · "C F~x with intercept: k=51.1124 N/m intercept=0.58944 R2=0.986816"] ✓

## 4. Data and code check
### Verified
- data/loading.mat loads and contains ten masses (0-900 g) and three extension vectors, as the README and paper describe.  
  Evidence: [03_Lindqvist_2022 · analysis run R2 · "n masses 10 min 0.0 max 900.0"] ✓
- Spring A: k and R2 reproduce exactly with a Python re-implementation of fit_springs.m.  
  Evidence: [03_Lindqvist_2022 · analysis run R2 · "A: recomputed k = 244.4 N/m, R2 = 1.0000"] ✓
- Spring B R2 (0.9999) and spring C k (51.1 N/m) reproduce.  
  Evidence: [03_Lindqvist_2022 · analysis run R2 · "B: recomputed k = 512.8 N/m, R2 = 0.9999"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C: recomputed k = 51.1 N/m, R2 = 0.9868"] ✓
### Failed / does not match
- Spring B k: the paper reports 521.8 N/m; the shared data and code give 512.8 N/m.  
  Evidence: [03_Lindqvist_2022 · paper.md p.1 · "| B | 521.8 | 0.9999 |"] ✓; [03_Lindqvist_2022 · analysis run R2 · "diff k = -9.0, diff R2 = 0.0000"] ✓
- Spring C R2: the paper reports 0.9993; the shared data and code give 0.9868.  
  Evidence: [03_Lindqvist_2022 · paper.md p.1 · "| C | 51.1 | 0.9993 |"] ✓; [03_Lindqvist_2022 · analysis run R2 · "diff k = 0.0, diff R2 = -0.0125"] ✓
### Could not be run or checked
- The MATLAB script could not be executed in this environment; it was read and re-implemented line by line in Python (first-order polyfit plus centred R2).  
  Evidence: [03_Lindqvist_2022 · code/fit_springs.m L7 · "R2 = 1 - sum((F - polyval(p, x)).^2) / sum((F - mean(F)).^2);"] ✓

## 5. Reporting gaps
### Documented problems
- Table 1 k for spring B (521.8 N/m) does not match the data and code (512.8 N/m), and the abstract's upper bound inherits the error.  
  Evidence: [03_Lindqvist_2022 · paper.md p.1 · "spring constants between 51.1 and 521.8 N/m"] ✓; [03_Lindqvist_2022 · analysis run R2 · "recomputed range of k: 51.1 to 512.8 N/m"] ✓
- Table 1 R2 for spring C (0.9993) does not match the data and code (0.9868), so the statement 'R2 > 0.999 for every spring' in the abstract and results is false.  
  Evidence: [03_Lindqvist_2022 · paper.md p.1 · "The linear model fits all three springs closely (R2 > 0.999)"] ✓; [03_Lindqvist_2022 · analysis run R2 · "C R2 > 0.999 for full range? False"] ✓
- Spring C shows strong, systematic curvature, so the Hooke's-law and linear-sensor conclusions do not hold for it. R2 alone is a weak linearity test, and the paper shows no residual analysis.  
  Evidence: [03_Lindqvist_2022 · analysis run R2 · "C: x~F linear fit residuals (mm): [10.36  3.5  -1.73 -5.22 -6.9  -6.87 -5.26 -1.72  3.44 10.41]"] ✓; [03_Lindqvist_2022 · analysis run R1 · "local k (N/m): [81.2 71.5 63.5 56.8 51.7 47.7 43.6 40.7 37.9]"] ✓
- The stored extensions are not rounded to the stated 0.01 mm gauge resolution, and the scatter for A and B (RMS about 0.04 mm) is several times that resolution. The file may therefore not hold raw gauge readings.  
  Evidence: [03_Lindqvist_2022 · paper.md p.1 · "dial gauge (resolution 0.01 mm)"] ✓; [03_Lindqvist_2022 · analysis run R2 · "A: values rounded to 0.01 mm? False"] ✓; [03_Lindqvist_2022 · analysis run R2 · "RMS = 0.045 mm; max|res| = 0.10 mm"] ✓
- The code fits a slope plus intercept, but intercepts are never reported. For spring C the intercept is far from zero (0.59 N at zero load).  
  Evidence: [03_Lindqvist_2022 · code/fit_springs.m L1 · "F = k * x + b"] ✓; [03_Lindqvist_2022 · analysis run R1 · "C F~x with intercept: k=51.1124 N/m intercept=0.58944 R2=0.986816"] ✓
### Missing information
- No uncertainties are given for k. My recomputed slope standard errors are about 0.28 (A), 1.48 (B) and 2.09 (C) N/m.  
  Evidence: [03_Lindqvist_2022 · analysis run R1 · "A F~x with intercept: k=244.4460 N/m intercept=0.00957 R2=0.999990 se=0.2752"] ✓; [03_Lindqvist_2022 · analysis run R1 · "C F~x with intercept: k=51.1124 N/m intercept=0.58944 R2=0.986816 se=2.0888"] ✓
- The methods do not mention repeat loadings, unloading or hysteresis runs, mass tolerances, preload or zero-reading procedure, or temperature.  
  Evidence: [03_Lindqvist_2022 · paper.md p.1 · "Masses were hung from each spring and the extension was read with a dial gauge (resolution 0.01 mm)."] ✓
- No residual plots or linearity criterion beyond R2 are given, and there is no spring geometry or rated load range that could help explain spring C's softening.  
  Evidence: [03_Lindqvist_2022 · paper.md p.1 · "The linear model fits all three springs closely (R2 > 0.999)"] ✓

## 6. Questions for the authors
1. Running fit_springs.m on data/loading.mat gives k = 512.8 N/m for spring B, not 521.8. Is the Table 1 value a transcription error, or was a different dataset or fit used?
2. How was R2 = 0.9993 for spring C obtained? The full-range linear fit in your code gives 0.9868; values near 0.9993 arise only from a quadratic fit or three-point sub-ranges.
3. Spring C's extension per 100 g rises from about 12 mm to about 26 mm across the range. Was it loaded beyond its elastic or rated range, and were unloading runs taken to check for permanent set or hysteresis?
4. Why do the stored extensions carry many more decimals than the stated 0.01 mm dial-gauge resolution? Are these raw readings, averages of repeats, or processed values?
5. Can you report uncertainties on k, the fitted intercepts, and residual plots, and restrict the linear-sensor claim to springs and load ranges where linearity actually holds?

## 7. Recommendation
**Reject**, confidence **High**.

Rubric criterion (the first that holds): _Reject: the main conclusion is contradicted by the paper's own data or by the reproduction_  
Central claims: C5, C7, C4

The main conclusion is that all three springs obey Hooke's law (C5) and can serve as linear force sensors over the full 0-900 g range (C7). Re-running the authors' own fit on the shared data contradicts this for spring C: R2 is 0.9868, not the reported 0.9993 (C4), local stiffness falls from about 81 to 38 N/m, and a linear calibration gives force errors up to 6.7% of full scale. Reject is therefore the first criterion that holds; the spring B slope discrepancy (512.8 vs 521.8 N/m) is a further contradicted number but does not drive the decision. Confidence is High because every central claim was recomputed from the shared data and found Contradicted.

_Investigating agent's own recommendation: Reject (confidence High). Criterion used: the main conclusion is contradicted by the paper's own data and by the reproduction. The central claims are that all three springs obey Hooke's law with R2 > 0.999 (C5) and can be used as linear force sensors over 0-900 g (C7). Both fail for spring C, which has R2 = 0.9868 and stiffness falling from about 81 to 38 N/m. In addition, the reported k for spring B (521.8 N/m) is contradicted by the data (512.8 N/m). Every central claim was recomputed from the shared data, so confidence is high._

---
## Appendix A: Analysis runs (the agent's own code and output)
### R1: Load loading.mat, refit spring constants and R2 for A, B, C, check linearity (exit 0, 9.7s)
```python
import scipy.io, numpy as np
from scipy import stats
d=scipy.io.loadmat('data/loading.mat')
m=d['mass_g'].ravel().astype(float)
print('mass_g',m)
g=9.81
F=m/1000*g
print('F',F)
for s in 'ABC':
    x_mm=d['ext_mm_'+s].ravel().astype(float)
    print(s,'ext_mm',x_mm)
    x=x_mm/1000
    # slope F vs x with intercept
    r=stats.linregress(x,F)
    print(f' {s} F~x with intercept: k={r.slope:.4f} N/m intercept={r.intercept:.5f} R2={r.rvalue**2:.6f} se={r.stderr:.4f}')
    # through origin
    k0=(x@F)/(x@x)
    res=F-k0*x
    R2_0=1-(res@res)/(F@F)
    R2_0c=1-(res@res)/((F-F.mean())@(F-F.mean()))
    print(f' {s} through origin: k={k0:.4f} R2 uncentered={R2_0:.6f} R2 centered={R2_0c:.6f}')
    # x on F regression inverse
    r2=stats.linregress(F,x)
    print(f' {s} x~F: 1/slope={1/r2.slope:.4f}')
    # without unit conversion
    r3=stats.linregress(x_mm,F)
    print(f' {s} F vs mm slope={r3.slope:.6f} N/mm')
    # residuals, quadratic test
    resid=F-(r.intercept+r.slope*x)
    print('  resid (N):',np.round(resid,4))
    # residuals in extension
    residx=x_mm-(r2.intercept+r2.slope*F)
    print('  resid x~F (mm):',np.round(residx,3))
    p2=np.polyfit(F,x_mm,2)
    print('  quad fit x_mm~F coeffs',p2)
    import statsmodels.api as sm
    X=sm.add_constant(np.column_stack([F,F**2]))
    o=sm.OLS(x_mm,X).fit()
    print('  quad term t=%.3f p=%.4g'%(o.tvalues[2],o.pvalues[2]))
    # local slopes
    print('  local k (N/m):',np.round(np.diff(F)/np.diff(x),1))
    # fits over subsets
    for n in (5,6,7):
        rr=stats.linregress(x[:n],F[:n]); print(f'  first {n} pts: k={rr.slope:.3f} R2={rr.rvalue**2:.6f}')
    rr=stats.linregress(x[-4:],F[-4:]); print(f'  last 4 pts: k={rr.slope:.3f}')
```
Output:
```
mass_g [  0. 100. 200. 300. 400. 500. 600. 700. 800. 900.]
F [0.    0.981 1.962 2.943 3.924 4.905 5.886 6.867 7.848 8.829]
A ext_mm [-0.04009657  3.93786368  7.99574518 12.03326716 16.07312886 20.02589348
 23.99685743 27.98933241 32.07009035 36.11847385]
 A F~x with intercept: k=244.4460 N/m intercept=0.00957 R2=0.999990 se=0.2752
 A through origin: k=244.8228 R2 uncentered=0.999996 R2 centered=0.999987
 A x~F: 1/slope=244.4484
 A F vs mm slope=0.244446 N/mm
  resid (N): [ 0.0002  0.0088 -0.0021 -0.0081 -0.0146  0.0002  0.0105  0.0156 -0.001
 -0.0096]
  resid x~F (mm): [-0.04   3.934  7.988 12.021 16.057 20.006 23.973 27.961 32.038 36.082]
  quad fit x_mm~F coeffs [ 5.75879612e-05  4.09033388e+00 -3.83027898e-02]
  quad term t=0.029 p=0.9776
  local k (N/m): [246.6 241.8 243.  242.8 248.2 247.  245.7 240.4 242.3]
  first 5 pts: k=243.290 R2=0.999990
  first 6 pts: k=243.899 R2=0.999986
  first 7 pts: k=244.451 R2=0.999983
  last 4 pts: k=242.543
B ext_mm [1.36384388e-02 1.85434919e+00 3.78411799e+00 5.82804783e+00
 7.67420662e+00 9.49347138e+00 1.14919089e+01 1.33539481e+01
 1.52966606e+01 1.72197403e+01]
 B F~x with intercept: k=512.8282 N/m intercept=0.00366 R2=0.999934 se=1.4752
 B through origin: k=513.1304 R2 uncentered=0.999981 R2 centered=0.999933
 B x~F: 1/slope=512.8622
 B F vs mm slope=0.512828 N/mm
  resid (N): [-0.0107  0.0264  0.0177 -0.0494 -0.0152  0.0328 -0.011   0.0151 -0.0002
 -0.0054]
  resid x~F (mm): [1.4000e-02 1.8520e+00 3.7800e+00 5.8220e+00 7.6670e+00 9.4840e+00
 1.1480e+01 1.3341e+01 1.5281e+01 1.7203e+01]
  quad fit x_mm~F coeffs [-2.61179730e-04  1.95214746e+00 -9.58257945e-03]
  quad term t=-0.108 p=0.9169
  local k (N/m): [532.9 508.4 480.  531.4 539.2 490.9 526.8 505.  510.1]
  first 5 pts: k=508.276 R2=0.999706
  first 6 pts: k=513.060 R2=0.999711
  first 7 pts: k=512.338 R2=0.999816
  last 4 pts: k=512.869
C ext_mm [-3.56656686e-02  1.20415211e+01  2.57567998e+01  4.12088344e+01
  5.84693894e+01  7.74332516e+01  9.79847089e+01  1.20461375e+02
  1.44564774e+02  1.70477005e+02]
 C F~x with intercept: k=51.1124 N/m intercept=0.58944 R2=0.986816 se=2.0888
 C through origin: k=56.2420 R2 uncentered=0.991766 R2 centered=0.971555
 C x~F: 1/slope=51.7953
 C F vs mm slope=0.051112 N/mm
  resid (N): [-0.5876 -0.2239  0.0561  0.2473  0.346   0.3578  0.2883  0.1205 -0.1305
 -0.4739]
  resid x~F (mm): [-2.50000e-02  1.20330e+01  2.57290e+01  4.11620e+01  5.84040e+01
  7.73490e+01  9.78810e+01  1.20339e+02  1.44424e+02  1.70317e+02]
  qu
... (truncated; full output in runs/)
```
### R2: Exact re-implementation of fit_springs.m; compare with Table 1; quantify nonlinearity of spring C (exit 0, 1.59s)
```python
import scipy.io, numpy as np
d=scipy.io.loadmat('data/loading.mat')
m=d['mass_g'].ravel().astype(float); F=m/1000*9.81
print('n masses',len(m),'min',m.min(),'max',m.max())
rep={'A':(244.4,1.0000),'B':(521.8,0.9999),'C':(51.1,0.9993)}
for s in 'ABC':
    x=d['ext_mm_'+s].ravel()/1000
    p=np.polyfit(x,F,1)
    R2=1-np.sum((F-np.polyval(p,x))**2)/np.sum((F-F.mean())**2)
    print(f'{s}: recomputed k = {p[0]:.1f} N/m, R2 = {R2:.4f} | reported k = {rep[s][0]}, R2 = {rep[s][1]} | diff k = {p[0]-rep[s][0]:.1f}, diff R2 = {R2-rep[s][1]:.4f}')
    # extension residuals from x~F fit in mm
    xm=x*1000
    q=np.polyfit(F,xm,1); rx=xm-np.polyval(q,F)
    print(f'   {s}: x~F linear fit residuals (mm): {np.round(rx,2)}; RMS = {np.sqrt(np.mean(rx**2)):.3f} mm; max|res| = {np.abs(rx).max():.2f} mm')
    q2=np.polyfit(F,xm,2); rx2=xm-np.polyval(q2,F)
    R2q=1-np.sum(rx2**2)/np.sum((xm-xm.mean())**2)
    print(f'   {s}: quadratic x~F fit R2 = {R2q:.6f}; RMS resid = {np.sqrt(np.mean(rx2**2)):.3f} mm')
    # quadratic F~x R2
    q3=np.polyfit(x,F,2); R2q3=1-np.sum((F-np.polyval(q3,x))**2)/np.sum((F-F.mean())**2)
    print(f'   {s}: quadratic F~x fit R2 = {R2q3:.4f}')
    # decimals stored
    print(f'   {s}: extension per 100 g, first step = {xm[1]-xm[0]:.2f} mm, last step = {xm[-1]-xm[-2]:.2f} mm; ratio last/first = {(xm[-1]-xm[-2])/(xm[1]-xm[0]):.2f}')
    print(f'   {s}: values rounded to 0.01 mm? {np.allclose(xm, np.round(xm,2))}')
    # linear sensor error: force predicted from linear calibration at each load
    Fhat=np.polyval(p,x); print(f'   {s}: max |F - Fhat| = {np.abs(F-Fhat).max():.3f} N = {100*np.abs(F-Fhat).max()/F.max():.1f}% of full scale')
ks=[np.polyfit(d['ext_mm_'+s].ravel()/1000,F,1)[0] for s in 'ABC']
print('recomputed range of k: %.1f to %.1f N/m'%(min(ks),max(ks)))
# C: can 0.9993 be obtained by any subrange?
x=d['ext_mm_C'].ravel()/1000
for i in range(0,9):
    for j in range(i+3,11):
        p=np.polyfit(x[i:j],F[i:j],1); R2=1-np.sum((F[i:j]-np.polyval(p,x[i:j]))**2)/np.sum((F[i:j]-F[i:j].mean())**2)
        if R2>0.999: print('C subrange',i,j,'k=%.1f R2=%.4f'%(p[0],R2))
print('C R2 > 0.999 for full range?', (1-np.sum((F-np.polyval(np.polyfit(x,F,1),x))**2)/np.sum((F-F.mean())**2))>0.999)
```
Output:
```
n masses 10 min 0.0 max 900.0
A: recomputed k = 244.4 N/m, R2 = 1.0000 | reported k = 244.4, R2 = 1.0 | diff k = 0.0, diff R2 = -0.0000
   A: x~F linear fit residuals (mm): [-0.   -0.04  0.01  0.03  0.06 -0.   -0.04 -0.06  0.    0.04]; RMS = 0.037 mm; max|res| = 0.06 mm
   A: quadratic x~F fit R2 = 0.999990; RMS resid = 0.037 mm
   A: quadratic F~x fit R2 = 1.0000
   A: extension per 100 g, first step = 3.98 mm, last step = 4.05 mm; ratio last/first = 1.02
   A: values rounded to 0.01 mm? False
   A: max |F - Fhat| = 0.016 N = 0.2% of full scale
B: recomputed k = 512.8 N/m, R2 = 0.9999 | reported k = 521.8, R2 = 0.9999 | diff k = -9.0, diff R2 = 0.0000
   B: x~F linear fit residuals (mm): [ 0.02 -0.05 -0.03  0.1   0.03 -0.06  0.02 -0.03  0.    0.01]; RMS = 0.045 mm; max|res| = 0.10 mm
   B: quadratic x~F fit R2 = 0.999934; RMS resid = 0.045 mm
   B: quadratic F~x fit R2 = 0.9999
   B: extension per 100 g, first step = 1.84 mm, last step = 1.92 mm; ratio last/first = 1.04
   B: values rounded to 0.01 mm? False
   B: max |F - Fhat| = 0.049 N = 0.6% of full scale
C: recomputed k = 51.1 N/m, R2 = 0.9868 | reported k = 51.1, R2 = 0.9993 | diff k = 0.0, diff R2 = -0.0125
   C: x~F linear fit residuals (mm): [10.36  3.5  -1.73 -5.22 -6.9  -6.87 -5.26 -1.72  3.44 10.41]; RMS = 6.288 mm; max|res| = 10.41 mm
   C: quadratic x~F fit R2 = 1.000000; RMS resid = 0.034 mm
   C: quadratic F~x fit R2 = 0.9994
   C: extension per 100 g, first step = 12.08 mm, last step = 25.91 mm; ratio last/first = 2.15
   C: values rounded to 0.01 mm? False
   C: max |F - Fhat| = 0.588 N = 6.7% of full scale
recomputed range of k: 51.1 to 512.8 N/m
C subrange 3 6 k=54.1 R2=0.9993
C subrange 4 7 k=49.6 R2=0.9995
C subrange 5 8 k=45.6 R2=0.9993
C subrange 6 9 k=42.1 R2=0.9996
C subrange 7 10 k=39.2 R2=0.9996
C R2 > 0.999 for full range? False
```

## Appendix C: Run details
```json
{
 "paper_id": "03_Lindqvist_2022",
 "reviewer": "claude-fable-5-2 (Anthropic API, effort=high, adaptive thinking)",
 "usage": {
  "api_calls": 5,
  "input_tokens": 16,
  "output_tokens": 12303,
  "cache_write_tokens": 19323,
  "cache_read_tokens": 22184,
  "cost_usd": 0.6899,
  "models": {
   "claude-fable-5-2": 5
  },
  "seconds": 111.7
 },
 "tool_calls": 6,
 "analysis_runs": 2,
 "seconds": 111.7
}
```
