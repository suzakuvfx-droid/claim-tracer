# Exact re-implementation of fit_springs.m; compare with Table 1; quantify nonlinearity of spring C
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
