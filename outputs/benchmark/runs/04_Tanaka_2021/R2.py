# Pearson correlation of elevation vs trend, p-value, robustness (Spearman, leave-one-out), check p from r
import pandas as pd, numpy as np
from scipy import stats
r=pd.read_csv('trends.csv'); meta=pd.read_csv('data/stations_meta.csv')
r['station']=r.file.str.replace('.csv','')
m=r.merge(meta,on='station'); print(len(m))
pr=stats.pearsonr(m.elevation_m,m.slope_dec); print('pearson r',pr.statistic,'p',pr.pvalue,'df',len(m)-2)
print('CI95',pr.confidence_interval())
sp=stats.spearmanr(m.elevation_m,m.slope_dec); print('spearman',sp.statistic,sp.pvalue)
# p implied by r=0.80, df=10
for rr in (0.795,0.80,0.805):
    t=rr*np.sqrt(10/(1-rr**2)); print('r',rr,'t',t,'p',2*stats.t.sf(t,10))
for i in range(len(m)):
    s=m.drop(i); q=stats.pearsonr(s.elevation_m,s.slope_dec); print('drop',m.station[i],'r %.3f p %.4f'%(q.statistic,q.pvalue))
lr=stats.linregress(m.elevation_m,m.slope_dec); print('slope per 1000 m',lr.slope*1000,'se',lr.stderr*1000)
print('all individually sig p<.05:',(m.p<0.05).sum(), 'max p',m.p.max())
print('rounded trends',m.slope_dec.round(2).tolist())
