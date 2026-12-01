"""Use a separate recording to check shoulder fit and held-out waist motion."""
import json
import subprocess

import cv2
import numpy as np

from measure_full_projection import ROOT,register,track,seeds
from measure_waist_capture import register as register_legs,gray as waist_gray

OUT=ROOT/'var/simulator-comparison/video-730a70b7'


def model(positions):
    source="const b=require(process.argv[1]);const p=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(p.map(v=>b.project(v))));"
    result=subprocess.run(['node','-e',source,str(ROOT/'performance/preview_web/body-renderer.js')],input=json.dumps(positions),capture_output=True,text=True,check=True)
    return json.loads(result.stdout)


def main():
    samples=[];poses=[[.5]*10]
    for k,side in enumerate(['left','right']):
        normalized={}
        for phase in ['low','high','return']:
            frame,_=register(cv2.imread(str(OUT/f'{k+1:02d}-{phase}.jpg')),scale_bounds=(.2,2.5))
            cv2.imwrite(str(OUT/f'{k+1:02d}-{phase}-cross-registered.jpg'),frame)
            normalized[phase]={part:track(frame,seeds[side+'_'+part]) for part in ['elbow','wrist']}
        for phase,value in [('low',0),('high',1)]:
            positions=[.5]*10;positions[0 if side=='left' else 6]=value;poses.append(positions)
            samples.append({'channel':side+'_1','value':value,'observed':{part:(np.array(normalized[phase][part]['xy'])-normalized['return'][part]['xy']).tolist() for part in ['elbow','wrist']},
                            'tracking_scores':{part:normalized[phase][part]['score'] for part in ['elbow','wrist']}})
    predicted=model(poses);errors=[]
    for sample,p in zip(samples,predicted[1:]):
        side=sample['channel'].split('_')[0];sample['errors']={}
        for part in ['elbow','wrist']:
            delta=(np.array(p['arms'][side][part])-predicted[0]['arms'][side][part])/.66
            error=float(np.linalg.norm(delta-sample['observed'][part]));errors.append(error);sample['errors'][part]=round(error,3)
    shoulder={'mean_error_px':float(np.mean(errors)),'max_error_px':float(max(errors)),'samples':samples}
    # These values occur during transitions and were not used as waist knots.
    times=[67.,73.2,75.,76.8,83.5];values=[.325,.2,.5,.8,.75]
    # The filename comes from the recording index rather than a second copy.
    index=json.loads((ROOT/'var/simulator-comparison/recordings-index.json').read_text(encoding='utf-8'))
    path=next(r['path'] for r in index['recordings'] if '730a70b7' in r['path']);cap=cv2.VideoCapture(path)
    offset=json.loads((OUT/'voice-alignment.json').read_text())['offset_s'];waist_samples=[]
    ref=json.loads((OUT/'waist-arm-landmarks.json').read_text());ref=next(r['landmarks'] for r in ref if r['phase']=='return')
    wrist_seeds={'right':(104,891,40,24),'left':(585,886,40,24)}
    values_for_model=[[.5]*10]
    for t,value in zip(times,values):
        cap.set(cv2.CAP_PROP_POS_MSEC,(t+offset)*1000);ok,frame=cap.read()
        if not ok:raise ValueError('Missing waist validation frame')
        frame,quality=register_legs(frame);g=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY);observed={}
        for side,(x,y,w,h) in wrist_seeds.items():
            template=waist_gray[y-h//2:y+h//2,x-w//2:x+w//2];pad=100;x0=max(0,x-w//2-pad);y0=y-h//2-pad
            search=g[y0:y+h//2+pad,x0:min(720,x+w//2+pad)]
            _,score,_,location=cv2.minMaxLoc(cv2.matchTemplate(search,template,cv2.TM_CCOEFF_NORMED))
            observed[side]={'xy':[x0+location[0]+w//2,y0+location[1]+h//2],'score':score}
        cv2.imwrite(str(OUT/f'waist-heldout-{t}.jpg'),frame)
        waist_samples.append({'reference_s':t,'value':value,'observed':observed,'registration':quality})
        p=[.5]*10;p[5]=value;values_for_model.append(p)
    cap.release();predicted=model(values_for_model);errors=[]
    for sample,p in zip(waist_samples,predicted[1:]):
        sample['errors']={}
        for side in ['left','right']:
            expected=(np.array(p['arms'][side]['wrist'])-predicted[0]['arms'][side]['wrist'])/(.66*217/275)
            observed=np.array(sample['observed'][side]['xy'])-ref[side+'_wrist']['xy']
            error=float(np.linalg.norm(expected-observed));errors.append(error);sample['errors'][side]=round(error,3)
    report={'shoulder_independent_recording':shoulder,'waist_heldout_motion':{'mean_error_px':float(np.mean(errors)),'max_error_px':float(max(errors)),'samples':waist_samples},
      'limitations':['Source pixel scales differ between shoulder and waist reports','Template centers are visual landmarks','Audio synchronization after the two accepted shoulder labels is extrapolated; waist label match was rejected','Waist shoulder/nose annotations have manual uncertainty, not independently validated here']}
    (OUT/'supplemental-validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'shoulder_mean_px':shoulder['mean_error_px'],'shoulder_max_px':shoulder['max_error_px'],'waist_mean_px':float(np.mean(errors)),'waist_max_px':float(max(errors))}))


if __name__=='__main__':main()
