# Check where 1.51 could come from, treatment timing/dose structure, pre-trends (leads), first differences, implied elasticity

import pandas as pd, numpy as np
import statsmodels.formula.api as smf
d=pd.read_parquet('data/county_panel.parquet').sort_values(['county','year']).reset_index(drop=True)
cl=lambda df:{'groups':df.county.values}
g=d.groupby('county')
d['dmw']=g.min_wage.diff(); d['dy']=g.teen_emp_rate.diff()
ch=d[d.dmw>0]
print('n change events',len(ch),'per county max',ch.groupby('county').size().max())
print('event years',ch.year.value_counts().sort_index().to_dict())
print('step sizes',ch.dmw.value_counts().to_dict())
print('min_wage levels',d.min_wage.value_counts().to_dict())
tot=(g.min_wage.last()-g.min_wage.first()); print('total rise among risers: mean',tot[tot>0].mean(),'dist',tot.value_counts().to_dict())
# candidates for 1.51
m=smf.ols('teen_emp_rate ~ min_wage + C(county)+C(year)',d).fit(cov_type='cluster',cov_kwds=cl(d))
b=m.params['min_wage']
print('coef',b,'x mean rise',b*tot[tot>0].mean(),'x 1.5',b*1.5,'x2',b*2)
print('share of mean',b/d.teen_emp_rate.mean()*100,'% ; elasticity at means',b*d.min_wage.mean()/d.teen_emp_rate.mean())
# first difference
fd=d.dropna(subset=['dmw'])
mf=smf.ols('dy ~ dmw + C(year)',fd).fit(cov_type='cluster',cov_kwds=cl(fd)); print('FD coef',mf.params['dmw'],mf.bse['dmw'])
# treated dummy
d['ever']=d.county.map(tot>0); d['first']=d.county.map(ch.groupby('county').year.min())
d['post']=((d.year>=d['first'])).astype(int)
mp=smf.ols('teen_emp_rate ~ post + C(county)+C(year)',d).fit(cov_type='cluster',cov_kwds=cl(d)); print('binary post DiD',mp.params['post'],mp.bse['post'])
# event study relative to first increase
d['rel']=(d.year-d['first'])
d['relc']=d.rel.clip(-5,5)
for k in range(-5,6):
    if k==-1: continue
    d[f'e{"m" if k<0 else "p"}{abs(k)}']=((d.relc==k)).astype(int)
terms=' + '.join([c for c in d.columns if c.startswith('em') or c.startswith('ep')])
me=smf.ols(f'teen_emp_rate ~ {terms} + C(county)+C(year)',d).fit(cov_type='cluster',cov_kwds=cl(d))
for c in terms.split(' + '): print(c, round(me.params[c],3), round(me.bse[c],3))
# lead test
d['lead1']=g.min_wage.shift(-1); d['lag1']=g.min_wage.shift(1)
dl=d.dropna(subset=['lead1','lag1'])
ml=smf.ols('teen_emp_rate ~ min_wage + lead1 + lag1 + C(county)+C(year)',dl).fit(cov_type='cluster',cov_kwds=cl(dl))
print('lead',ml.params['lead1'],ml.bse['lead1'],'contemp',ml.params['min_wage'],ml.bse['min_wage'],'lag',ml.params['lag1'],ml.bse['lag1'])
# pre-period levels: treated vs never
pre=d[d.year==2010]; print('2010 mean rate ever vs never',pre.groupby('ever').teen_emp_rate.mean().to_dict(), pre.groupby('ever').size().to_dict())
# stata regress small-sample check: cluster SE with dof adj (N-1)/(N-K)*G/(G-1)
print('statsmodels cluster SE',m.bse['min_wage'],'95% CI',m.conf_int().loc['min_wage'].round(3).tolist())
# drop-outlier sensitivity
z=(d.teen_emp_rate-d.teen_emp_rate.mean())/d.teen_emp_rate.std(); print('n |z|>3',(z.abs()>3).sum())
d2=d[z.abs()<=3]; m2=smf.ols('teen_emp_rate ~ min_wage + C(county)+C(year)',d2).fit(cov_type='cluster',cov_kwds=cl(d2)); print('excl outliers',m2.params['min_wage'],m2.bse['min_wage'])
print('population within-county variation: mean CV',(g.population.std()/g.population.mean()).mean())
