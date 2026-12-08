# Load data, recompute descriptives, t-tests, p-values, GRIM checks
import pandas as pd, numpy as np
from scipy import stats
df = pd.read_spss('data/experiment.sav')
print(df.dtypes); print(df.head(10)); print(df.shape)
print(df.isna().sum())
print(df['condition'].value_counts())
print('id unique', df['id'].nunique())
print('age mean', df['age'].mean(), df['age'].std(), df['age'].min(), df['age'].max())
for v in ['prosocial','manip_check','age']:
    print(v, df.groupby('condition')[v].agg(['count','mean','std','min','max']))
conds = list(df['condition'].unique())
print(conds)
for v in ['prosocial','manip_check','age']:
    a = df[df.condition==conds[0]][v].astype(float); b = df[df.condition==conds[1]][v].astype(float)
    t,p = stats.ttest_ind(a,b,equal_var=True)
    tw,pw = stats.ttest_ind(a,b,equal_var=False)
    u = stats.mannwhitneyu(a,b)
    sp = np.sqrt(((len(a)-1)*a.var(ddof=1)+(len(b)-1)*b.var(ddof=1))/(len(a)+len(b)-2))
    d = (a.mean()-b.mean())/sp
    print(v, conds[0],'vs',conds[1], 't=%.4f p=%.5f'%(t,p), 'welch t=%.4f p=%.5f'%(tw,pw), 'MWU p=%.5f'%u.pvalue, 'd=%.3f'%d, 'one-sided p=%.5f'%(p/2))
# p from reported t
print('p for t(58)=1.60 two-sided: %.4f, one-sided: %.4f'%(2*stats.t.sf(1.60,58), stats.t.sf(1.60,58)))
print('p for t(58)=4.75 two-sided: %.6f'%(2*stats.t.sf(4.75,58)))
print('t needed for p=.021 two-sided: %.3f'%stats.t.isf(0.0105,58))
# t from reported summary stats
for (m1,s1,m2,s2,l) in [(4.49,1.01,4.10,0.90,'prosocial'),(4.99,1.02,3.90,0.76,'manip')]:
    r = stats.ttest_ind_from_stats(m1,s1,30,m2,s2,30)
    print(l,'from summary: t=%.3f p=%.5f'%(r.statistic,r.pvalue))
# granularity checks
print('prosocial values*5 integer?', np.allclose((df['prosocial'].astype(float)*5).round(), df['prosocial'].astype(float)*5, atol=1e-6))
print('manip integer?', np.allclose(df['manip_check'].astype(float).round(), df['manip_check'].astype(float)))
print(sorted(df['prosocial'].astype(float).unique())[:20])
print(sorted(df['manip_check'].astype(float).unique())[:20])
print('range prosocial', df.prosocial.min(), df.prosocial.max(), 'manip', df.manip_check.min(), df.manip_check.max())
