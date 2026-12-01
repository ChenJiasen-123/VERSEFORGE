"""Embed this robot's recorded appearance as an articulated texture mesh.

The five waist views preserve real occlusion and side surfaces. This is a 2.5D
display model, not reconstructed mechanical 3D geometry.
"""
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import Delaunay
from scipy.ndimage import distance_transform_edt

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'performance/preview_web'
EVIDENCE=ROOT/'var/simulator-comparison/video-730a70b7'
BOUNDS=[0,285,720,830]


def reference_pixels(frame):
    """Fill only black registration padding connected to the image boundary."""
    padding=(frame.max(axis=2)<8).astype('uint8')
    _,labels=cv2.connectedComponents(padding)
    border=np.unique(np.concatenate([labels[0],labels[-1],labels[:,0],labels[:,-1]]))
    border=border[border!=0];mask=np.isin(labels,border)
    if mask.any():
        _,nearest=distance_transform_edt(mask,return_indices=True)
        frame=frame.copy();frame[mask]=frame[nearest[0][mask],nearest[1][mask]]
    return frame


def make_model(row,tracked):
    frame=reference_pixels(cv2.imread(str(EVIDENCE/f'waist-{row["phase"]}-registered.jpg')))
    marks={};joints={}
    for side in ['right','left']:
        joints[side]={part:np.array(row.get(side+'_'+part+'_override',tracked[row['phase']].get(side+'_'+part,{}).get('xy',row.get(side+'_'+part))),float)
                      for part in ['shoulder','elbow','wrist']}
        for part,p in joints[side].items():marks[side+'_'+part]=p
        e,w=joints[side]['elbow'],joints[side]['wrist'];axis=(w-e)/np.linalg.norm(w-e);normal=np.array([axis[1],-axis[0]])
        for name,along,lateral in [('palm_left',45,-28),('palm_right',45,28),('fingers',110,0)]:marks[side+'_'+name]=w+axis*along+normal*lateral
    center=np.array(row['head_center']);width,height=row['head_size']
    for name,delta in [('head_center',[0,0]),('head_left',[-width/2,0]),('head_right',[width/2,0]),('head_top',[0,-height/2]),('head_bottom',[0,height/2])]:marks[name]=center+delta
    marks['nose']=np.array(row['nose'],float)
    for name,point in [('waist_left',[265,838]),('waist_right',[432,838]),('hip_left',[245,940]),('hip_right',[457,940]),('leg_left',[287,1108]),('leg_right',[414,1108])]:marks[name]=np.array(point,float)
    x,y,w,h=BOUNDS
    boundary={(float(xx),float(yy)) for xx in np.linspace(x,x+w,5) for yy in (y,y+h)}
    boundary.update((float(xx),float(yy)) for yy in np.linspace(y,y+h,5) for xx in (x,x+w))
    for index,point in enumerate(sorted(boundary)):marks['frame_'+str(index)]=np.array(point)
    # Keep the original plain backdrop, as the face renderer does. Automatic
    # foreground masks erase white neck/belt surfaces and shaded fingertips.
    # Preserving reference pixels is preferable to inventing a silhouette.
    texture=f'robot-body-{row["phase"]}.png';cv2.imwrite(str(OUT/texture),frame[y:y+h,x:x+w])
    return {'value':row['value'],'texture':'/'+texture,**make_mesh(marks)}


def make_mesh(marks):
    x,y,w,h=BOUNDS
    marks={key:np.array(point,float) for key,point in marks.items()}
    points=np.array([[xx,yy] for yy in np.linspace(y,y+h,22) for xx in np.linspace(x,x+w,18)]+[p.tolist() for p in marks.values()])
    points=np.unique(points,axis=0);controls=np.array(list(marks.values()))
    # Thin-plate interpolation with an affine tail exactly preserves control
    # landmarks and whole-body translations; precompute weights for playback.
    def radial(a,b):
        distance=np.linalg.norm((a[:,None]-b[None,:])/500,axis=2)
        return distance**2*np.log(np.maximum(distance,1e-12))
    affine=np.column_stack([np.ones(len(controls)),controls/500])
    matrix=np.block([[radial(controls,controls),affine],[affine.T,np.zeros((3,3))]])
    queries=np.column_stack([radial(points,controls),np.ones(len(points)),points/500])
    weights=queries@np.linalg.inv(matrix)[:,:len(controls)]
    return {'controls':{k:p.tolist() for k,p in marks.items()},
            'points':points.round(3).tolist(),'triangles':Delaunay(points).simplices.tolist(),'weights':weights.round(7).tolist()}


def main():
    annotations=json.loads((ROOT/'experiments/simulator_comparison/waist_front_annotations.json').read_text())
    tracked={r['phase']:r['landmarks'] for r in json.loads((EVIDENCE/'waist-arm-landmarks.json').read_text())}
    models=[make_model(row,tracked) for row in annotations['knots']]
    (OUT/'robot-body-model.json').write_text(json.dumps({'schema':'vf-textured-body-rig-1','bounds':BOUNDS,
        'basis':'Recorded robot texture; five waist views; thin-plate mesh driven by measured native-channel projection',
        'limitation':'2.5D front display model; independent neck and combined poses unverified','models':models},separators=(',',':')),encoding='utf-8')
    print('Built five reference views and articulated meshes')


if __name__=='__main__':main()
