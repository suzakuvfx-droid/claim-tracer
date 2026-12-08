# Extract station data, compute per-station trends, mean, range, correlation with elevation
import zipfile, pandas as pd, numpy as np, glob, os
from scipy import stats
z=zipfile.ZipFile('data/stations.zip'); z.extractall('unzipped'); print(z.namelist())
meta=pd.read_csv('data/stations_meta.csv'); print(meta)
rows=[]
for f in sorted(glob.glob('unzipped/**/*.csv',recursive=True)):
    d=pd.read_csv(f)
    if f.endswith('station_01.csv'): print(d.head(), d.columns.tolist())
    ycol=d.columns[0]; tcol=d.columns[-1]
    nn=d.dropna()
    res=stats.linregress(nn[ycol],nn[tcol])
    rows.append(dict(file=os.path.basename(f),n=len(d),nna=d[tcol].isna().sum(),ymin=d[ycol].min(),ymax=d[ycol].max(),dupyears=d[ycol].duplicated().sum(),tmin=d[tcol].min(),tmax=d[tcol].max(),slope_dec=res.slope*10,p=res.pvalue))
r=pd.DataFrame(rows); print(r.to_string())
r['station']=meta['station'].values if len(meta)==12 else None
print('mean trend',r.slope_dec.mean(),'min',r.slope_dec.min(),'max',r.slope_dec.max(),'n positive',(r.slope_dec>0).sum())
print('elev range',meta.elevation_m.min(),meta.elevation_m.max())
r.to_csv('trends.csv',index=False)
