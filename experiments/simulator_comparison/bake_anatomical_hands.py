"""Fit MIT WebXR hand surface topology to the robot's recorded resting hand.

This is an anatomical topology reference, not the manufacturer's CAD. The
source tracking joints are baked into one resting surface per native wrist.
"""
import json
import struct
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
BUILD=ROOT/'var/simulator-comparison/hand-template'
OUT=ROOT/'performance/preview_web'


def load_glb(path):
    data=path.read_bytes();size=struct.unpack_from('<I',data,12)[0]
    doc=json.loads(data[20:20+size]);binary=data[28+size:]
    def read(index):
        a=doc['accessors'][index];v=doc['bufferViews'][a['bufferView']]
        dtype=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']]);n={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}[a['type']]
        return np.ndarray((a['count'],n),dtype,buffer=binary,offset=v.get('byteOffset',0)+a.get('byteOffset',0),strides=(v.get('byteStride',dtype.itemsize*n),dtype.itemsize)).copy()
    return doc,read


def rotation_x(angle):
    c,s=np.cos(angle),np.sin(angle)
    return np.array([[1,0,0],[0,c,-s],[0,s,c]])


def rotation_between(a,b):
    a=a/np.linalg.norm(a);b=b/np.linalg.norm(b);v=np.cross(a,b);c=np.dot(a,b)
    skew=np.array([[0,-v[2],v[1]],[v[2],0,-v[0]],[-v[1],v[0],0]])
    return np.eye(3)+skew+skew@skew/(1+c)


def closed_subdivide(points,triangles):
    # Weld texture seams, cap the wrist, and subdivide the continuous surface.
    welded=[];mapping=[];lookup={}
    for p in points:
        key=tuple(np.round(p,7))
        if key not in lookup:lookup[key]=len(welded);welded.append(p)
        mapping.append(lookup[key])
    points=np.array(welded);triangles=[[mapping[i] for i in t] for t in triangles]
    edge_faces={}
    for a,b,c in triangles:
        for u,v in [(a,b),(b,c),(c,a)]:edge_faces.setdefault(tuple(sorted((u,v))),[]).append((u,v))
    boundary=[pairs[0] for pairs in edge_faces.values() if len(pairs)==1]
    if boundary:
        border=sorted({i for e in boundary for i in e})
        if points[border,1].min()<-.03:raise ValueError('Unexpected opening away from the wrist')
        angles=np.arctan2(points[border,2],points[border,0])
        points[border,0]=np.cos(angles)*.033;points[border,1]=.025;points[border,2]=np.sin(angles)*.031
        center=len(points);points=np.vstack([points,points[border].mean(axis=0)])
        triangles.extend([[b,a,center] for a,b in boundary])
    neighbors=[set() for p in points];edges={}
    for a,b,c in triangles:
        for u,v,w in [(a,b,c),(b,c,a),(c,a,b)]:neighbors[u].add(v);neighbors[v].add(u);edges.setdefault(tuple(sorted((u,v))),[]).append(w)
    if any(len(opposite)!=2 for opposite in edges.values()):raise ValueError('Hand topology is not a closed manifold')
    refined=[]
    for i,p in enumerate(points):
        count=len(neighbors[i]);beta=3/16 if count==3 else 3/(8*count)
        refined.append((p*(1-count*beta)+points[list(neighbors[i])].sum(axis=0)*beta).tolist())
    middle={}
    for (a,b),opposite in edges.items():middle[(a,b)]=len(refined);refined.append(((points[a]+points[b])*.375+points[opposite].sum(axis=0)*.125).tolist())
    faces=[]
    for a,b,c in triangles:
        ab=middle[tuple(sorted((a,b)))];bc=middle[tuple(sorted((b,c)))];ca=middle[tuple(sorted((c,a)))];faces.extend([[a,ab,ca],[ab,b,bc],[ca,bc,c],[ab,bc,ca]])
    return np.array(refined),faces


def make_hand(side):
    doc,read=load_glb(BUILD/(side+'.glb'));primitive=doc['meshes'][0]['primitives'][0];a=primitive['attributes']
    points=read(a['POSITION']).astype(float);weights=read(a['WEIGHTS_0']);indices=read(a['JOINTS_0']);skin=doc['skins'][0]
    nodes={n['name']:np.array(n['translation']) for n in doc['nodes'] if 'translation'in n};wrist=nodes['wrist']
    y=wrist-nodes['middle-finger-phalanx-proximal'];y/=np.linalg.norm(y)
    x=(nodes['pinky-finger-phalanx-proximal']-nodes['index-finger-phalanx-proximal'])*(1 if side=='left' else -1);x-=y*np.dot(x,y);x/=np.linalg.norm(x)
    basis=np.array([x,y,np.cross(x,y)]);points=(points-wrist)@basis.T
    joints={name:(p-wrist)@basis.T for name,p in nodes.items()}
    length=-joints['middle-finger-tip'][1];scale=.36/length;points*=scale;joints={name:p*scale for name,p in joints.items()}
    # A continuous surface retains the real metacarpal arch and thumb web.
    pose={name:(np.eye(3),p) for name,p in joints.items()}
    for finger,flex in zip(['index','middle','ring','pinky'],[(.10,.18,.10),(.12,.22,.13),(.16,.25,.15),(.20,.28,.17)]):
        names=[finger+'-finger-'+part for part in ['phalanx-proximal','phalanx-intermediate','phalanx-distal','tip']]
        previous=names[0];direction=joints[names[-1]]-joints[previous]
        # Bring the template's spread fingers together without losing webbing.
        angle=-np.arctan2(direction[0],-direction[1]);c,s=np.cos(angle),np.sin(angle)
        r=np.array([[c,-s,0],[s,c,0],[0,0,1]])@rotation_x(flex[0])
        p=joints[previous];pose[previous]=(r,p)
        for name,angle in zip(names[1:],[flex[1],flex[2],0]):
            p=p+r@(joints[name]-joints[previous]);r=r@rotation_x(angle);pose[name]=(r,p);previous=name
    thumb_names=['thumb-metacarpal','thumb-phalanx-proximal','thumb-phalanx-distal','thumb-tip']
    previous=thumb_names[0];p=joints[previous];sign=1 if side=='left' else -1
    r=rotation_between(joints['thumb-tip']-p,np.array([-sign*.025,-.145,-.010]));pose[previous]=(r,p)
    for name in thumb_names[1:]:p=p+r@(joints[name]-joints[previous]);pose[name]=(r,p);previous=name
    original=points.copy();deformed=np.zeros_like(points)
    for slot in range(4):
        for bone in np.unique(indices[:,slot]):
            selected=indices[:,slot]==bone;name=doc['nodes'][skin['joints'][int(bone)]]['name'];r,p=pose[name]
            deformed[selected]+=(((original[selected]-joints[name])@r.T)+p)*weights[selected,slot,None]
    points,triangles=closed_subdivide(deformed,read(primitive['indices']).reshape(-1,3).tolist())
    # Neutral robot shell and palmar zones; no photographic projection.
    normals=np.zeros_like(points);faces=np.array(triangles)
    face_normals=np.cross(points[faces[:,1]]-points[faces[:,0]],points[faces[:,2]]-points[faces[:,0]])
    for i in range(3):np.add.at(normals,faces[:,i],face_normals)
    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-9)
    pigment=np.zeros(len(points))
    for finger in ['index','middle','ring','pinky']:
        names=[finger+'-finger-'+part for part in ['phalanx-proximal','phalanx-intermediate','phalanx-distal','tip']]
        for a,b in zip(names,names[1:]):
            start=pose[a][1];end=pose[b][1];axis=end-start
            t=(points-start)@axis/np.dot(axis,axis)
            radial=np.linalg.norm(points-start-t[:,None]*axis,axis=1)
            window=np.clip((t-.10)/.15,0,1)*np.clip((.90-t)/.15,0,1)
            pad=window*np.clip((-normals[:,2]-.15)/.55,0,1)*np.clip((.023-radial)/.008,0,1)
            pigment=np.maximum(pigment,pad)
    colors=np.array([.7758,.7835,.7454])*(1-.8*pigment[:,None])+np.array([.423,.474,.451])*.8*pigment[:,None]
    return {'points':points.round(7).tolist(),'triangles':triangles,'colors':colors.tolist(),'joints':{name:p.round(7).tolist() for name,(r,p) in pose.items()},
        'scope':'Anatomical surface template fitted to recorded robot proportions; fixed rest pose, no added actuator channels'}


def main():
    provenance=json.loads((BUILD/'provenance.json').read_text(encoding='utf-8'))
    result={'schema':'vf-anatomical-hands-1','source':provenance,'license':'MIT, Copyright (c) 2019 Amazon','left':make_hand('left'),'right':make_hand('right')}
    (OUT/'robot-hand-geometry.json').write_text(json.dumps(result,separators=(',',':')),encoding='utf-8')
    (OUT/'vendor/WEBXR-HAND-LICENSE.txt').write_bytes((BUILD/'ASSETS-LICENSE.md').read_bytes())
    print(json.dumps({side:{'vertices':len(result[side]['points']),'faces':len(result[side]['triangles'])}for side in ['left','right']}))


if __name__=='__main__':main()
