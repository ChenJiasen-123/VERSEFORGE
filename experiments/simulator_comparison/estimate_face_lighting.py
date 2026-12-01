"""Estimate a diffuse key direction from existing photos and head normals.

This is an approximate lighting study. It assumes broadly uniform silicone,
uses camera JPEGs, and cannot separate all pigment, shadow and specular effects.
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison'


def main():
    face=json.loads((ROOT/'performance/preview_web/robot-face-geometry.json').read_text())
    cameras=json.loads((OUT/'face-v17-multiview-check.json').read_text())
    views=json.loads((OUT/'face-build/multi-view-landmarks.json').read_text())
    points=np.array(face['head']['points']);triangles=np.array(face['head']['triangles'])
    normals=np.zeros_like(points);cross=np.cross(points[triangles[:,1]]-points[triangles[:,0]],points[triangles[:,2]]-points[triangles[:,0]])
    for col in range(3):np.add.at(normals,triangles[:,col],cross)
    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-12)
    frontal=np.array(face['face']['points']);x=(frontal[:,0]-.014)*352.56+104.5;y=838-(1.075+frontal[:,1])*352.56-285
    forehead=(x>65)&(x<145)&(y>35)&(y<73)
    lower=(x>53)&(x<155)&(y>103)&(y<175)&~((x>81)&(x<134)&(y<150))
    selected=np.flatnonzero(forehead|lower);mapping=np.array(face['head']['landmark_indices'])
    samples=[];locations=[]
    for index,(view,camera) in enumerate(zip(views,cameras['views'])):
        rotation=Rotation.from_rotvec(camera['camera'][:3]).as_matrix()
        n=normals[mapping[selected]]@rotation.T
        photo=np.array(Image.open(OUT/'face-build'/view['image']).convert('RGB'))/255
        for id,normal in zip(selected,n):
            if normal[2]<.25:continue
            point=view['landmarks'][int(id)];px=round(point['x']*230);py=round(point['y']*230)
            if not(2<=px<228 and 2<=py<228):continue
            color=np.median(photo[py-1:py+2,px-1:px+2].reshape(-1,3),axis=0)
            if color.max()>.96 or color.min()<.08:continue
            linear=np.where(color<=.04045,color/12.92,((color+.055)/1.055)**2.4)
            samples.append((index,normal,float(linear@[.2126,.7152,.0722])))
            locations.append({'view':index,'landmark':int(id),'xy':[px,py],'reference_rgb':np.rint(color*255).astype(int).tolist()})
    groups=np.array([s[0] for s in samples]);n=np.array([s[1] for s in samples]);target=np.array([s[2] for s in samples])
    train=np.isin(groups,[0,2,4]);heldout=~train
    def predict(p):
        ambient,key,azimuth,elevation=p
        light=[np.sin(azimuth)*np.cos(elevation),np.sin(elevation),np.cos(azimuth)*np.cos(elevation)]
        return ambient+key*np.maximum(0,n@light)
    baseline=np.arctan2(3.4,2.8)
    fit=least_squares(lambda p:predict(p)[train]-target[train],[.04,.4,0,np.deg2rad(65)],
        bounds=([0,0,-.6,np.deg2rad(30)],[.6,2,.6,np.deg2rad(88)]),loss='soft_l1',f_scale=.025)
    old=least_squares(lambda q:predict([q[0],q[1],0,baseline])[train]-target[train],[.04,.4],bounds=([0,0],[.6,2]),loss='soft_l1',f_scale=.025)
    old_parameters=[*old.x,0,baseline]
    report={'scope':'Robust diffuse-only fit from cached photo colors and approximate mesh normals; held-out views check illumination prediction, not independent geometry or true material recovery.',
        'sample_count':len(samples),'training_views':['low','return','high'],'heldout_views':['probe-low','probe-high'],
        'estimated_elevation_deg':float(np.rad2deg(fit.x[3])),'estimated_azimuth_deg':float(np.rad2deg(fit.x[2])),
        'ambient_key_coefficients':fit.x[:2].tolist(),'previous_elevation_deg':float(np.rad2deg(baseline)),
        'heldout_luminance_rmse_previous_direction':float(np.sqrt(np.mean((predict(old_parameters)[heldout]-target[heldout])**2))),
        'heldout_luminance_rmse_estimated_direction':float(np.sqrt(np.mean((predict(fit.x)[heldout]-target[heldout])**2)))}
    (OUT/'face-lighting-estimate.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (OUT/'face-lighting-samples.json').write_text(json.dumps(locations),encoding='utf-8')
    print(json.dumps(report))


if __name__=='__main__':main()
