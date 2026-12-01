"""Validate on moving frames which were not used as calibration knots."""
import json
import math
from pathlib import Path
import subprocess

import cv2
import numpy as np
from PIL import Image,ImageDraw

from measure_full_projection import ROOT, OUT, register, track, seeds


def main():
    fitted=json.loads((OUT/'landmarks.json').read_text())['frames']
    offset=json.loads((OUT/'voice-alignment.json').read_text())['offset_s']
    capture=cv2.VideoCapture(str(Path('C:/Users/Linza/Documents/xwechat_files/wxid_x1xhd0a3fqde22_943d/msg/video/2026-11/fdc42b98f96de7c8e8ea1d0eeecdbeca.mp4')))
    model=ROOT/'performance/preview_web/body-renderer.js'
    values=[];records=[]
    for k in range(6):
        side='left' if k%2==0 else 'right';index=(k//2)+(0 if side=='left' else 6)
        for value,delta in [(.25,5.5),(.75,12.75)]:
            reference=8+21*k+delta;capture.set(cv2.CAP_PROP_POS_MSEC,(reference+offset)*1000)
            ok,frame=capture.read()
            if not ok:raise ValueError('Missing held-out frame')
            frame,residual=register(frame);neutral=fitted[k*3+2]['landmarks']
            actual={part:track(frame,seeds[side+'_'+part]) for part in ['elbow','wrist']}
            p=[.5]*10;p[index]=value;values.append(p)
            records.append({'channel':fitted[k*3]['channel'],'value':value,'reference_s':reference,
                'registration_residual_px':residual,'actual':actual,'neutral':neutral,'side':side})
            cv2.imwrite(str(OUT/f'heldout-{k}-{value}.jpg'),frame)
    js="const b=require(process.argv[1]),v=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify({neutral:b.project(Array(10).fill(.5)),samples:v.map(p=>b.project(p))}));"
    result=subprocess.run(['node','-e',js,str(model)],input=json.dumps(values),capture_output=True,text=True,check=True)
    predicted=json.loads(result.stdout);errors=[];legacy_errors=[]
    for r,p in zip(records,predicted['samples']):
        side=r['side'];new=p['arms'][side];n=predicted['neutral']['arms'][side];ref=r['neutral'];value=r['value']
        observed={part:np.array(r['actual'][part]['xy'])-ref[side+'_'+part]['xy'] for part in ['elbow','wrist']}
        r['errors']={}
        # Neutral-anchored legacy projection: same old SVG angle gains and sign,
        # with measured segment lengths, to avoid mixing proportion errors in.
        start=np.array(ref[side+'_elbow']['xy'],float);end=np.array(ref[side+'_wrist']['xy'],float)
        shoulder=np.array([378,325] if side=='left' else [161,319],float)
        kind=int(r['channel'][-1]);angle=(value-.5)*(55 if kind==2 else 150)*(1 if side=='left' else -1)*math.pi/180
        rot=np.array([[math.cos(angle),-math.sin(angle)],[math.sin(angle),math.cos(angle)]])
        old={'elbow':rot@(start-shoulder)+shoulder-start if kind!=3 else np.zeros(2),
             'wrist':rot@(end-shoulder)+shoulder-end if kind!=3 else rot@(end-start)+start-end}
        for part in ['elbow','wrist']:
            estimate=(np.array(new[part])-n[part])/.66
            error=float(np.linalg.norm(estimate-observed[part]));legacy=float(np.linalg.norm(old[part]-observed[part]))
            r['errors'][part]={'measured_delta_px':observed[part].tolist(),'predicted_delta_px':estimate.tolist(),
                              'error_px':round(error,2),'legacy_error_px':round(legacy,2)}
            errors.append(error);legacy_errors.append(legacy)
    capture.release()
    report={'heldout_frame_count':len(records),'landmark_count':len(errors),'mean_error_px':float(np.mean(errors)),
      'max_error_px':float(max(errors)),'legacy_neutral_anchored_mean_error_px':float(np.mean(legacy_errors)),
      'limitations':['Front projection only','Template matching and camera parallax contribute uncertainty',
                    'Audio alignment is not independent actuator latency','Wrist silhouette and waist require separate validation'],
      'samples':records}
    (OUT/'heldout-validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='samples'}))


if __name__=='__main__':main()
