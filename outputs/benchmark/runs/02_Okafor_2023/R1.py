# Describe panel, recompute counts, mean, TWFE coefficient with clustered SE, and variants

import pandas as pd, numpy as np
import statsmodels.formula.api as smf
d=pd.read_parquet('data/county_panel.parquet')
print(d.dtypes); print(d.head(12)); print(d.describe(include='all'))
print('rows',len(d),'counties',d.county.nunique(),'years',sorted(d.year.unique()))
print('balanced:',d.groupby('county').year.nunique().describe())
print('dups',d.duplicated(['county','year']).sum(),'NaN',d.isna().sum().to_dict())
g=d.sort_values(['county','year']).groupby('county').min_wage
rose=(g.last()>g.first()).sum(); anyinc=(g.apply(lambda s:(s.diff()>0).any())).sum(); varies=(g.nunique()>1).sum()
anydec=(g.apply(lambda s:(s.diff()<0).any())).sum()
print('rose last>first',rose,'any increase',anyinc,'varies',varies,'any decrease',anydec)
print('mean teen_emp_rate',d.teen_emp_rate.mean(),'median',d.teen_emp_rate.median(),'pop-weighted',np.average(d.teen_emp_rate,weights=d.population))
print('min/max rate',d.teen_emp_rate.min(),d.teen_emp_rate.max())
print('min_wage values',d.min_wage.describe())
m=smf.ols('teen_emp_rate ~ min_wage + C(county)+C(year)',d).fit(cov_type='cluster',cov_kwds={'groups':d.county.astype('category').cat.codes})
print('TWFE coef',m.params['min_wage'],'clSE',m.bse['min_wage'],'t',m.tvalues['min_wage'],'p',m.pvalues['min_wage'],'CI',m.conf_int().loc['min_wage'].tolist(),'N',m.nobs)
m0=smf.ols('teen_emp_rate ~ min_wage + C(county)+C(year)',d).fit()
print('nonclustered SE',m0.bse['min_wage'],'HC1',smf.ols('teen_emp_rate ~ min_wage + C(county)+C(year)',d).fit(cov_type='HC1').bse['min_wage'])
# within-estimator with xtreg-like cluster SE (no dof penalty for absorbed FE)
y=d.teen_emp_rate - d.groupby('county').teen_emp_rate.transform('mean') - d.groupby('year').teen_emp_rate.transform('mean') + d.teen_emp_rate.mean()
x=d.min_wage - d.groupby('county').min_wage.transform('mean') - d.groupby('year').min_wage.transform('mean') + d.min_wage.mean()
b=(x*y).sum()/(x*x).sum(); e=y-b*x
G=d.county.nunique(); s=(pd.Series(x*e).groupby(d.county).sum()**2).sum()
V=s/(x*x).sum()**2
print('within b',b,'cluster SE raw',np.sqrt(V),'with G/(G-1)',np.sqrt(V*G/(G-1)))
# variants
for name,f,kw in [('pooled','teen_emp_rate ~ min_wage',{}),('county FE only','teen_emp_rate ~ min_wage + C(county)',{}),('year FE only','teen_emp_rate ~ min_wage + C(year)',{}),]:
    mm=smf.ols(f,d).fit(cov_type='cluster',cov_kwds={'groups':d.county.astype('category').cat.codes}); print(name,mm.params['min_wage'],mm.bse['min_wage'])
mw=smf.wls('teen_emp_rate ~ min_wage + C(county)+C(year)',d,weights=d.population).fit(cov_type='cluster',cov_kwds={'groups':d.county.astype('category').cat.codes})
print('pop-weighted TWFE',mw.params['min_wage'],mw.bse['min_wage'])
d['lmw']=np.log(d.min_wage)
ml=smf.ols('teen_emp_rate ~ lmw + C(county)+C(year)',d).fit(cov_type='cluster',cov_kwds={'groups':d.county.astype('category').cat.codes})
print('log mw TWFE',ml.params['lmw'],ml.bse['lmw'])
print('2x coef',2*m.params['min_wage'])
