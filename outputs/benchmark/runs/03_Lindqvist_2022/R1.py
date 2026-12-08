# Load loading.mat, refit spring constants and R2 for A, B, C, check linearity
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
