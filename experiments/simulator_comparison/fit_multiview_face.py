"""Fit a weak-perspective rigid face to the five existing waist-view frames.

Landmark correspondence, camera projection and lighting are approximate. This
is a regularized reconstruction aid, not measured surface depth or a scan.
"""
import json
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
BUILD=ROOT/'var/simulator-comparison/face-build'


def main():
    views=json.loads((BUILD/'multi-view-landmarks.json').read_text())
    observations=[]
    for view in views:
        crop=view['crop']
        xy=np.array([[p['x']*crop[2]+crop[0],p['y']*crop[3]+crop[1]] for p in view['landmarks'][:468]])
        observations.append(xy.T)
    w=np.concatenate([p-p.mean(axis=1,keepdims=True) for p in observations])
    u,s,vt=np.linalg.svd(w,full_matrices=False)
    m=u[:,:3]*np.sqrt(s[:3]);shape=np.sqrt(s[:3,None])*vt[:3]
    def coefficients(a,b):
        return [a[0]*b[0],a[1]*b[1],a[2]*b[2],a[0]*b[1]+a[1]*b[0],a[0]*b[2]+a[2]*b[0],a[1]*b[2]+a[2]*b[1]]
    a=[];b=[]
    for x,y in zip(m[::2],m[1::2]):
        a.extend([coefficients(x,x),coefficients(y,y),coefficients(x,y)]);b.extend([1,1,0])
    q=np.linalg.lstsq(a,b,rcond=None)[0]
    metric=np.array([[q[0],q[3],q[4]],[q[3],q[1],q[5]],[q[4],q[5],q[2]]])
    eigenvalues,eigenvectors=np.linalg.eigh(metric)
    if eigenvalues.min()<=0:raise ValueError('View geometry does not support a positive-definite metric: '+str(eigenvalues))
    upgrade=eigenvectors@np.diag(np.sqrt(eigenvalues))
    motion=m@upgrade;shape=np.linalg.solve(upgrade,shape)
    front=next(i for i,v in enumerate(views) if v['phase']=='return')
    x=motion[2*front].copy();x/=np.linalg.norm(x)
    y=motion[2*front+1].copy();y-=x*np.dot(x,y);y/=np.linalg.norm(y)
    frame=np.array([x,y,np.cross(x,y)]);fitted=frame@shape
    if fitted[2,1]<fitted[2,[50,280]].mean():fitted[2]*=-1
    px=(observations[front][0]-observations[front][0].mean());scale=np.dot(px,fitted[0])/np.dot(fitted[0],fitted[0]);fitted*=scale
    z=fitted[2]/352.56;z+=.105-z[[50,280]].mean()
    residual=w-u[:,:3]@np.diag(s[:3])@vt[:3]
    errors=np.sqrt(residual[::2]**2+residual[1::2]**2)
    angles=[]
    for i,view in enumerate(views):
        rotation=motion[2*i:2*i+2]@frame.T
        angles.append({'phase':view['phase'],'yaw_estimate_deg':float(np.degrees(np.arctan2(rotation[0,2],rotation[0,0]))),'fit_rmse_px':float(np.sqrt(np.mean(errors[i]**2)))})
    result={'schema':'vf-multiview-face-1','depth_basis':'Five recorded yaw views; weak-perspective rigid landmark factorization; approximate inferred geometry, not surface measurements',
        'z':z.tolist(),'nose_depth_over_cheek':float(z[1]-z[[50,280]].mean()),'metric_eigenvalues':eigenvalues.tolist(),
        'singular_values':s.tolist(),'fit_median_px':float(np.median(errors)),'fit_p95_px':float(np.percentile(errors,95)),'views':angles}
    (BUILD/'multi-view-depth.json').write_text(json.dumps(result),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ['z','singular_values']}))


if __name__=='__main__':main()
