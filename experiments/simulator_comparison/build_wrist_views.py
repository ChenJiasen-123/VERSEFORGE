"""Normalize recorded wrist surfaces to the embedded person's reference frame."""
import json
import subprocess

import cv2
import numpy as np
from scipy.spatial import Delaunay

from build_robot_body_model import ROOT,OUT,BOUNDS,make_mesh,reference_pixels


def normalize(frame,source,destination):
    source=np.array(source,np.float32);destination=np.array(destination,np.float32)
    x,y,w,h=BOUNDS;destination-=np.array([x,y],np.float32)
    # Backward triangle maps preserve all reference handles and keep the image
    # sampling separate from the later articulated display deformation.
    map_x=np.full((h,w),-1,np.float32);map_y=map_x.copy()
    for tri in Delaunay(destination).simplices:
        a=source[tri];b=destination[tri]
        if np.linalg.det(np.column_stack([a[1]-a[0],a[2]-a[0]]))*np.linalg.det(np.column_stack([b[1]-b[0],b[2]-b[0]])) <= 0:
            raise ValueError('Camera normalization would fold a texture triangle')
        bx,by,bw,bh=cv2.boundingRect(b);x0=max(0,bx);y0=max(0,by);x1=min(w,bx+bw);y1=min(h,by+bh)
        if x0>=x1 or y0>=y1:continue
        affine=cv2.getAffineTransform(b,a);xx,yy=np.meshgrid(np.arange(x0,x1),np.arange(y0,y1));mask=np.zeros((y1-y0,x1-x0),np.uint8)
        cv2.fillConvexPoly(mask,np.rint(b-[x0,y0]).astype('int32'),1)
        mx=affine[0,0]*xx+affine[0,1]*yy+affine[0,2];my=affine[1,0]*xx+affine[1,1]*yy+affine[1,2]
        map_x[y0:y1,x0:x1][mask>0]=mx[mask>0];map_y[y0:y1,x0:x1][mask>0]=my[mask>0]
    return cv2.remap(frame,map_x,map_y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)


def main():
    rig=json.loads((OUT/'robot-body-model.json').read_text());neutral=rig['models'][2]['controls']
    full=json.loads((ROOT/'var/simulator-comparison/video-fdc42b98/landmarks.json').read_text())['frames']
    mid=json.loads((ROOT/'var/simulator-comparison/video-48c3a37c/frame-measurements.json').read_text())['frames']
    inputs=[];cases=[]
    for side,channel,k in [('left',3,6),('right',9,7)]:
        for value,index in [(0,0),(.35,0),(.65,1),(1,1)]:
            positions=[.5]*10;positions[channel]=value;inputs.append(positions)
            cases.append((side,channel,k,value,index))
    js="const r=require(process.argv[1]),d=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8')),p=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(p.map(v=>r.targetControls(d,v).points)));"
    controls=json.loads(subprocess.run(['node','-e',js,str(OUT/'robot-body-renderer.js'),str(OUT/'robot-body-model.json')],input=json.dumps(inputs),text=True,capture_output=True,check=True).stdout)
    atlases={3:[rig['models'][2]],9:[rig['models'][2]]}
    for (side,channel,k,value,index),target in zip(cases,controls):
        middle=value in (.35,.65);dataset=mid if middle else full
        reference=dataset[k*3+2]['landmarks'];scale=263/275 if middle else 217/275
        folder=ROOT/('var/simulator-comparison/video-48c3a37c' if middle else 'var/simulator-comparison/video-fdc42b98')
        filename=dataset[k*3+index]['frame'] if middle else f'{k+1:02d}-'+('low' if index==0 else 'high')+'-registered.jpg'
        frame=reference_pixels(cv2.imread(str(folder/filename)));base=cv2.imread(str(folder/(dataset[k*3+2]['frame'] if middle else f'{k+1:02d}-return-registered.jpg')))
        hsv=cv2.cvtColor(base,cv2.COLOR_BGR2HSV);skin=cv2.inRange(hsv,(0,35,60),(30,255,255))
        if middle:skin[470:]=0
        else:skin[255:]=0
        contours,_=cv2.findContours(skin,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);hx,hy,hw,hh=cv2.boundingRect(max(contours,key=cv2.contourArea));center=np.array([hx+hw/2,hy+hh/2])
        source={key:(np.array(point)-[339.5,388.5])*scale+center for key,point in neutral.items()}
        for arm in ['left','right']:
            for part in ['elbow','wrist']:source[arm+'_'+part]=np.array(reference[arm+'_'+part]['xy'])
            e,w=source[arm+'_elbow'],source[arm+'_wrist'];axis=(w-e)/np.linalg.norm(w-e);normal=np.array([axis[1],-axis[0]])
            for name,along,lateral in [('palm_left',45,-28),('palm_right',45,28),('fingers',110,0)]:source[arm+'_'+name]=w+(axis*along+normal*lateral)*scale
        source['head_center']=center;source['head_left']=center+[-hw/2,0];source['head_right']=center+[hw/2,0];source['head_top']=center+[0,-hh/2];source['head_bottom']=center+[0,hh/2]
        # Normalize camera/proportions at neutral; the changed wrist appearance
        # itself comes directly from the recorded low/high image.
        keys=[key for key in neutral if not key.startswith('frame_') and not any(part in key for part in ('palm_','fingers'))]
        src=[source[key] for key in keys];dst=[neutral[key] for key in keys]
        for corner in [[0,0],[frame.shape[1],0],[0,frame.shape[0]],[frame.shape[1],frame.shape[0]]]:
            src.append(corner);dst.append((np.array(corner)-center)/scale+[339.5,388.5])
        result=normalize(frame,src,dst)
        texture=f'robot-body-wrist-{channel}-{str(value).replace(".","p")}.jpg';cv2.imwrite(str(OUT/texture),result,[cv2.IMWRITE_JPEG_QUALITY,94])
        atlases[channel].append({'value':value,'texture':'/'+texture,**make_mesh(target)})
    rig['wristModels']={str(key):sorted(value,key=lambda m:m['value']) for key,value in atlases.items()}
    rig['wristViewScope']='Recorded surfaces for isolated wrist channels with neutral waist; combined poses use reference mesh.'
    (OUT/'robot-body-model.json').write_text(json.dumps(rig,separators=(',',':')),encoding='utf-8')
    print('Embedded eight recorded wrist surface views')


if __name__=='__main__':main()
