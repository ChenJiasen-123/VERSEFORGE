"""Register stationary chest and measure visible landmarks in isolated arm captures."""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison/video-fdc42b98'
base=cv2.imread(str(OUT/'02-return.jpg'))
gray=cv2.cvtColor(base,cv2.COLOR_BGR2GRAY)
mask=np.zeros(gray.shape,np.uint8);mask[90:516,195:345]=255
sift=cv2.SIFT_create(nfeatures=2000,contrastThreshold=.015)
key0,desc0=sift.detectAndCompute(gray,mask)
matcher=cv2.BFMatcher()
seeds={'right_elbow':(128,444,30,44),'left_elbow':(397,448,30,44),
       'right_wrist':(75,557,34,22),'left_wrist':(444,570,34,22)}


def register(frame, scale_bounds=(.6,1.8)):
    key,desc=sift.detectAndCompute(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),None)
    good=[a for a,b in matcher.knnMatch(desc,desc0,k=2) if a.distance<.7*b.distance]
    src=np.float32([key[m.queryIdx].pt for m in good]);dst=np.float32([key0[m.trainIdx].pt for m in good])
    affine,inliers=cv2.estimateAffinePartial2D(src,dst,method=cv2.RANSAC,ransacReprojThreshold=2)
    if affine is None or int(inliers.sum()) < 12 or not scale_bounds[0] < np.linalg.det(affine[:,:2]) < scale_bounds[1]:
        raise ValueError('Insufficient stable face/chest registration')
    residual=np.linalg.norm(cv2.transform(src.reshape(-1,1,2),affine).reshape(-1,2)-dst,axis=1)
    return cv2.warpAffine(frame,affine,(base.shape[1],base.shape[0])),float(np.median(residual[inliers.ravel().astype(bool)]))


def track(frame,seed):
    x,y,w,h=seed;pad=30 if h==44 else 75
    template=gray[y-h//2:y+h//2,x-w//2:x+w//2]
    target=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    x0=max(0,x-w//2-pad);y0=max(0,y-h//2-pad)
    search=target[y0:min(gray.shape[0],y+h//2+pad),x0:min(gray.shape[1],x+w//2+pad)]
    scores=cv2.matchTemplate(search,template,cv2.TM_CCOEFF_NORMED)
    _,score,_,loc=cv2.minMaxLoc(scores)
    return {'xy':[x0+loc[0]+w//2,y0+loc[1]+h//2],'score':round(score,4)}


def main():
    records=[];sheets=[Image.new('RGB',(900,4*330),'#eee') for _ in range(2)]
    for k in range(8):
        for j,phase in enumerate(['low','high','return']):
            name=f'{k+1:02d}-{phase}'
            frame,residual=register(cv2.imread(str(OUT/(name+'.jpg'))))
            marks={n:track(frame,s) for n,s in seeds.items()}
            cv2.imwrite(str(OUT/(name+'-registered.jpg')),frame)
            side='left' if k%2==0 else 'right'
            records.append({'channel':side+'_'+str(k//2+1),'phase':phase,'residual_px':round(residual,3),'landmarks':marks})
            for n in [side+'_elbow',side+'_wrist']:
                cv2.circle(frame,tuple(marks[n]['xy']),6,(0,0,255),2)
            cell=Image.fromarray(cv2.cvtColor(frame[285:720,:],cv2.COLOR_BGR2RGB));cell.thumbnail((300,300))
            sheet=sheets[k//4];x=j*300;y=k%4*330
            sheet.paste(cell,(x,y+27));ImageDraw.Draw(sheet).text((x+4,y+3),f'{name} {marks[side+"_wrist"]["score"]:.2f}',fill='black')
    for i,sheet in enumerate(sheets):sheet.save(OUT/f'tracked-{i+1}.jpg')
    (OUT/'landmarks.json').write_text(json.dumps({'reference':'02-return.jpg','shoulders':{'right':[161,319],'left':[378,325]},'frames':records},indent=2),encoding='utf-8')
    for k in range(8):
        rows=records[k*3:k*3+3];side='left' if k%2==0 else 'right'
        print(rows[0]['channel'],[{phase:r['landmarks'][side+'_'+phase]} for r in rows for phase in ['elbow','wrist']])


if __name__=='__main__':main()
