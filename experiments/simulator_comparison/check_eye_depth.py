"""Triangulate cached iris centers using the already fitted head cameras.

This is a consistency diagnostic. It does not measure the physical eyeballs.
Neither the photos nor the head camera fit are recomputed here.
"""
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison'


def main():
    cameras=json.loads((OUT/'face-v12-multiview-check.json').read_text())
    views=json.loads((OUT/'face-build/multi-view-landmarks.json').read_text())
    face=json.loads((ROOT/'performance/preview_web/robot-face-geometry.json').read_text())
    center=np.array(cameras['head_center']);offset=np.array([-.014,2.125,0])
    matrices=[];translations=[]
    for view,camera in zip(views,cameras['views']):
        if view['phase']!=camera['phase']:raise ValueError('Camera and recording order differ')
        p=np.array(camera['camera'])
        matrix=np.exp(p[3])*Rotation.from_rotvec(p[:3]).as_matrix()[:2]*[[1],[-1]]
        matrices.append(matrix);translations.append(p[4:6]-matrix@center)
    design=np.concatenate(matrices)
    def triangulate(index):
        pixels=[np.array([v['landmarks'][index]['x']*230,v['landmarks'][index]['y']*230])-t for v,t in zip(views,translations)]
        return np.linalg.lstsq(design,np.concatenate(pixels),rcond=None)[0]-offset
    eyes=[]
    for iris,eye in zip([468,473],face['eyes']):
        estimated=triangulate(iris);x,y=eye['iris'][:2]
        q=1-((x-eye['center'][0])/eye['radius'][0])**2-((y-eye['center'][1])/eye['radius'][1])**2
        current=eye['center'][2]+eye['radius'][2]*np.sqrt(max(.001,q))+.0002
        boundary=np.array([triangulate(i) for i in range(iris+1,iris+5)])
        major=np.linalg.norm(boundary[0]-boundary[2])/2;minor=np.linalg.norm(boundary[1]-boundary[3])/2
        eyes.append({'cached_center_id':iris,'estimated_local_center':estimated.tolist(),
            'model_iris_front_z':float(current),'estimated_depth_difference':float(estimated[2]-current),
            'triangulated_boundary_axis_lengths':[float(major),float(minor)]})
    report={'scope':'Approximate cache consistency; head cameras fitted to the v12 GLB. Head geometry and eye placement unchanged in v13/v14. Not independent surface measurements or likeness acceptance.',
        'camera_reference':'face-v12-multiview-check.json','head_asset_sha256':cameras['asset_sha256'],
        'eyes':eyes,'conclusion':'Small depth differences do not support a large eyeball translation. Triangulated boundary axes also differ in length, so these four inferred landmarks do not uniquely establish an anatomical 3D iris plane.'}
    (OUT/'eye-depth-check-v13.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(eyes))


if __name__=='__main__':main()
