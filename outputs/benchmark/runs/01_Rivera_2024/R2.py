# GRIM test for reported means, CI of difference, robustness (age-adjusted, outlier), sav metadata
import pandas as pd, numpy as np, pyreadstat
from scipy import stats
import statsmodels.formula.api as smf
df, meta = pyreadstat.read_sav('data/experiment.sav')
print('labels', meta.column_names_to_labels, meta.variable_value_labels)
print(df.condition.unique())
df2 = pd.read_spss('data/experiment.sav')
df2['g'] = (df2.condition.astype(str)=='gratitude').astype(int)
# GRIM
def grim(m, n, items=1, dec=2):
    N = n*items
    cands = [k/N for k in range(int((m-0.02)*N), int((m+0.02)*N)+2)]
    ok = [c for c in cands if round(c+1e-9, dec)==round(m,dec)]
    return ok
for lab,m,items in [('manip gratitude 4.99',4.99,1),('manip control 3.90',3.90,1),('prosocial gratitude 4.49',4.49,5),('prosocial control 4.10',4.10,5)]:
    ok = grim(m,30,items)
    print('GRIM', lab, 'n=30 items=%d'%items, 'consistent' if ok else 'INCONSISTENT', ok)
print('nearest achievable means to 4.99 with n=30: 149/30=%.4f, 150/30=%.4f'%(149/30,150/30))
print('manip_check gratitude sum =', df2[df2.g==1].manip_check.sum(), 'mean = %.4f'%df2[df2.g==1].manip_check.mean())
# CI of difference
a = df2[df2.g==1].prosocial; b = df2[df2.g==0].prosocial
diff = a.mean()-b.mean(); sp = np.sqrt((a.var(ddof=1)+b.var(ddof=1))/2); se = sp*np.sqrt(2/30)
tc = stats.t.ppf(.975,58)
print('prosocial diff=%.3f se=%.3f 95%% CI [%.3f, %.3f] d=%.3f'%(diff,se,diff-tc*se,diff+tc*se,diff/sp))
# age adjusted
m = smf.ols('prosocial ~ g + age', df2).fit()
print('age-adjusted: b_g=%.3f t=%.3f p=%.4f; b_age=%.3f p=%.4f'%(m.params['g'],m.tvalues['g'],m.pvalues['g'],m.params['age'],m.pvalues['age']))
# drop max 7.0
d3 = df2[df2.prosocial<7]
t,p = stats.ttest_ind(d3[d3.g==1].prosocial, d3[d3.g==0].prosocial)
print('excluding prosocial=7.0 (n=%d): t=%.3f p=%.4f'%(len(d3),t,p))
print('n age<18:', (df2.age<18).sum(), df2[df2.age<18].to_dict('records'))
print('age mean %.3f; rounded 1dp -> %s'%(df2.age.mean(), round(df2.age.mean(),1)))
# power for d=0.41 n=30 per group
from statsmodels.stats.power import TTestIndPower
print('power at observed d=0.413, n=30/group: %.3f'%TTestIndPower().power(0.413,30,0.05))
print('n/group for 80%% power at d=0.413: %.1f'%TTestIndPower().solve_power(0.413,power=.8,alpha=.05))
