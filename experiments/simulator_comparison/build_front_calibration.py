"""Build the display calibration from measured isolated front-view captures."""
import json
import math
from pathlib import Path

import cv2
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
EVIDENCE=ROOT/'var/simulator-comparison'


def palm(frame, elbow, wrist):
    e,w=np.array(elbow,float),np.array(wrist,float)
    axis=(w-e)/np.linalg.norm(w-e);normal=np.array([axis[1],-axis[0]])
    xx,yy=np.meshgrid(np.arange(90)-45,np.arange(110)-8)
    coords=w+yy[:,:,None]*axis+xx[:,:,None]*normal
    patch=cv2.remap(frame,coords[:,:,0].astype('float32'),coords[:,:,1].astype('float32'),cv2.INTER_LINEAR)
    gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
    background=np.median(np.concatenate([gray[:,:8],gray[:,-8:]],axis=1),axis=1)
    # The palm's shaded face is darker than the wall; brightness-only masks
    # incorrectly erase it when the wrist turns toward the camera.
    mask=np.abs(gray.astype(float)-background[:,None])>18
    widths=[];centers=[]
    for row in mask[28:53]:
        xs=np.flatnonzero(row)
        if len(xs)>4:widths.append(float(xs[-1]-xs[0]+1));centers.append(float((xs[-1]+xs[0])/2-45))
    return {'width':float(np.median(widths)),'center':float(np.median(centers))}


def main():
    full=json.loads((EVIDENCE/'video-fdc42b98/landmarks.json').read_text())
    mid=json.loads((EVIDENCE/'video-48c3a37c/front-projection-measurements.json').read_text())
    calibration={'schema':'vf-front-projection-1','neutral':[.5]*10,'source_pixels_to_svg':.66,
                 'source_origin':[269,319],'svg_origin':[300,165],
                 'sources':['48c3a37c464037cd77bcfdfa3d9943c7.mp4','fdc42b98f96de7c8e8ea1d0eeecdbeca.mp4','730a70b7c4efd6a46f09b16ec6a18655.mp4'],
                 'scope':'Isolated arm and waist channels, front projection. Additive combinations, independent neck motion and depth unverified.',
                 'arms':{},'channels':{},'hand_measurements':{}}
    ratio=217/263  # Normalize different camera scales by shoulder span.
    for side in ['left','right']:
        returns=[r for r in full['frames'] if r['phase']=='return']
        calibration['arms'][side]={'shoulder':full['shoulders'][side]}
        for part in ['elbow','wrist']:
            calibration['arms'][side][part]=np.median([r['landmarks'][side+'_'+part]['xy'] for r in returns],axis=0).tolist()
    for k in range(8):
        rows=full['frames'][k*3:k*3+3];channel=rows[0]['channel'];side=channel.split('_')[0]
        knots=[]
        for value,index in [(0.,0),(.35,0),(.5,2),(.65,1),(1.,1)]:
            knot={'value':value,'elbow':[0.,0.],'wrist':[0.,0.],'palm_width':1.,'palm_angle':0.}
            if k<6 and value!=.5:
                for part in ['elbow','wrist']:
                    if value in (0.,1.):
                        knot[part]=(np.array(rows[index]['landmarks'][side+'_'+part]['xy'])-rows[2]['landmarks'][side+'_'+part]['xy']).tolist()
                    else:
                        knot[part]=(np.array(mid['isolated_channel_measurements'][k]['poses'][index][part+'_delta_px'])*ratio).tolist()
            if k>=6:
                fixed=rows[2]['landmarks']
                measures=[palm(cv2.imread(str(EVIDENCE/f'video-fdc42b98/{k+1:02d}-{phase}-registered.jpg')),
                               fixed[side+'_elbow']['xy'],fixed[side+'_wrist']['xy']) for phase in ['low','high','return']]
                calibration['hand_measurements'][side]=measures
                if value in (0.,1.):
                    knot['palm_width']=measures[index]['width']/measures[2]['width']
                    knot['palm_angle']=math.degrees(math.atan2(measures[index]['center']-measures[2]['center'],40))
                elif value!=.5:
                    m=mid['wrist_palm_measurements'];reference=m[side+'_2'];current=m[side+'_'+str(index)]
                    knot['palm_width']=current['palm_width_px']/reference['palm_width_px']
                    knot['palm_angle']=math.degrees(math.atan2(current['palm_center_lateral_px']-reference['palm_center_lateral_px'],50))
            knots.append(knot)
        calibration['channels'][channel]=knots
    waist=json.loads((ROOT/'experiments/simulator_comparison/waist_front_annotations.json').read_text())
    tracked=json.loads((EVIDENCE/'video-730a70b7/waist-arm-landmarks.json').read_text())
    tracked={row['phase']:row['landmarks'] for row in tracked}
    reference=waist['knots'][2];ratio=217/275
    calibration['waist']={'basis':waist['method'],'uncertainty':waist['uncertainty'],'knots':[]}
    for row in waist['knots']:
        knot={'value':row['value'],'arms':{},'head_delta':((np.array(row['head_center'])-reference['head_center'])*ratio).tolist(),
              'head_width':row['head_size'][0]/reference['head_size'][0],
              'face_delta':float((row['nose'][0]-row['head_center'][0]-(reference['nose'][0]-reference['head_center'][0]))*ratio)}
        for side in ['left','right']:
            points={'shoulder':((np.array(row[side+'_shoulder'])-reference[side+'_shoulder'])*ratio).tolist()}
            for part in ['elbow','wrist']:
                observed=row.get(side+'_'+part+'_override',tracked[row['phase']][side+'_'+part]['xy'])
                points[part]=((np.array(observed)-tracked['return'][side+'_'+part]['xy'])*ratio).tolist()
            knot['arms'][side]=points
        calibration['waist']['knots'].append(knot)
    target=ROOT/'performance/preview_web/body-calibration.js'
    target.write_text('/* Generated by build_front_calibration.py from registered video landmarks. */\n'
                      '(function(root){const data='+json.dumps(calibration,ensure_ascii=False,indent=2)+
                      ';if(typeof module!=="undefined"&&module.exports)module.exports=data;else root.VFBodyCalibration=data;})(globalThis);\n',encoding='utf-8')
    print(json.dumps({'generated':str(target),'hands':calibration['hand_measurements']}))


if __name__=='__main__':main()
