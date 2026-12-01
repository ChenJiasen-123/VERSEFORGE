"""Check the shipped head against cached recording landmarks, without inference.

Camera pose is fitted per frame. These residuals assess landmark consistency,
not independent scan accuracy or visual likeness. Photo crops are unwarped.
"""
import json
import struct
import argparse
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.optimize import least_squares
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison'
BUILD=OUT/'face-build'


def shipped_head():
    data=(ROOT/'performance/preview_web/robot-native10.glb').read_bytes()
    length=struct.unpack_from('<I',data,12)[0]
    gltf=json.loads(data[20:20+length]);start=28+length
    def accessor(index):
        a=gltf['accessors'][index];v=gltf['bufferViews'][a['bufferView']]
        dtype={5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']]
        count={'VEC3':3,'SCALAR':1}[a['type']];size=np.dtype(dtype).itemsize
        return np.ndarray((a['count'],count),dtype=dtype,buffer=data,
            offset=start+v.get('byteOffset',0)+a.get('byteOffset',0),
            strides=(v.get('byteStride',count*size),size))
    candidates=[p for m in gltf['meshes'] for p in m['primitives']
        if gltf['materials'][p['material']].get('name')=='SculptedSilicone']
    part=max(candidates,key=lambda p:gltf['accessors'][p['indices']]['count'])
    vertices=accessor(part['attributes']['POSITION'])[accessor(part['indices']).ravel()]
    face=json.loads((ROOT/'performance/preview_web/robot-face-geometry.json').read_text())
    expected=np.array(face['head']['points'])[face['head'].get('landmark_indices',list(range(468)))]+[-.014,2.125,0]
    distances,indices=cKDTree(vertices).query(expected)
    ids=np.flatnonzero(distances<2e-6)
    revision=next(n['extras']['modelRevision'] for n in gltf['nodes'] if 'modelRevision' in n.get('extras',{}))
    return ids,vertices[indices[ids]].astype(float),revision


def project(points,parameters):
    rotation=Rotation.from_rotvec(parameters[:3]).as_matrix()
    xy=points@rotation.T
    return np.exp(parameters[3])*xy[:,:2]*[1,-1]+parameters[4:6]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--revision',required=True);args=parser.parse_args()
    ids,points,revision=shipped_head();head_center=points.mean(axis=0);points-=head_center
    if not revision.endswith('-'+args.revision):raise ValueError('Requested comparison label does not match the shipped GLB revision')
    asset=(ROOT/'performance/preview_web/robot-native10.glb').read_bytes()
    asset_name=f'robot-native10-{args.revision}.glb'
    (OUT/asset_name).write_bytes(asset)
    views=json.loads((BUILD/'multi-view-landmarks.json').read_text())
    labels={'nose':{1,2,4,5,6,19,94,97,98,115,168,195,197,220,275,326,327,344,440},
        'lips':{0,13,14,17,37,39,40,61,78,82,84,87,88,91,146,178,181,185,267,269,270,291,308,312,314,317,318,321,324,375,402,405,409,415},
        'cheeks':{50,101,116,117,118,119,120,123,147,187,205,206,207,213,216,280,330,345,346,347,348,349,352,376,411,425,426,427,432,436}}
    report={'scope':'Actual shipped GLB vertices; per-view robust weak-perspective camera fit to cached image landmarks. In-sample consistency only, not likeness acceptance.',
        'matched_head_vertices':len(ids),'head_center':head_center.tolist(),
        'model_revision':revision,'asset_file':asset_name,'asset_sha256':hashlib.sha256(asset).hexdigest(),
        'landmark_warning':'Cached upper lip boundary detection extends into the philtrum; lip residuals must not drive sculpting without checking the photos.',
        'views':[]}
    board=Image.new('RGB',(5*330,405),'#fafbf9');draw=ImageDraw.Draw(board)
    font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',14)
    for column,view in enumerate(views):
        target=np.array([[p['x']*230,p['y']*230] for p in view['landmarks']])[ids]
        initial=np.r_[0,np.deg2rad({'low':36,'probe-low':15,'return':0,'probe-high':-9,'high':-28}[view['phase']]),0,np.log(352.56),target.mean(axis=0)]
        fit=least_squares(lambda p:(project(points,p)-target).ravel(),initial,loss='soft_l1',f_scale=1.5)
        prediction=project(points,fit.x);error=np.linalg.norm(prediction-target,axis=1)
        groups={name:float(np.mean(error[[i in indices for i in ids]])) for name,indices in labels.items()}
        row={'phase':view['phase'],'mean_px':float(error.mean()),'p95_px':float(np.percentile(error,95)),
            'regions_mean_px':groups,'camera':fit.x.tolist(),'largest_landmark_errors':[{'id':int(ids[k]),'px':float(error[k])} for k in np.argsort(error)[-8:][::-1]]}
        report['views'].append(row)
        photo=Image.open(BUILD/view['image']).convert('RGB').resize((322,322));board.paste(photo,(column*330+4,35))
        for target_point,predicted_point in zip(target,prediction):
            a=(column*330+4+target_point[0]*1.4,35+target_point[1]*1.4)
            b=(column*330+4+predicted_point[0]*1.4,35+predicted_point[1]*1.4)
            draw.line([a,b],fill='#ee544b',width=1)
            draw.ellipse((b[0]-1,b[1]-1,b[0]+1,b[1]+1),fill='#45ead1')
        draw.text((column*330+8,8),view['phase'],fill='#263d46',font=font)
        draw.text((column*330+8,363),f"mean {error.mean():.2f}px / P95 {np.percentile(error,95):.2f}px",fill='#263d46',font=font)
    draw.text((8,386),'青色：实际GLB顶点投影；红线：与缓存图像点偏差。逐帧拟合相机，不等于外形验收；原照片未形变。',fill='#52605b',font=font)
    (OUT/f'face-{args.revision}-multiview-check.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    board.save(OUT/f'face-{args.revision}-multiview-check.png')
    print(json.dumps({'matched':len(ids),'views':[{k:r[k] for k in ['phase','mean_px','p95_px','regions_mean_px']} for r in report['views']]}))


if __name__=='__main__':main()
