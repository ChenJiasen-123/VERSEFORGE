"""Register fixed legs, leaving the turning upper body free to move."""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison/video-730a70b7'
base=cv2.imread(str(OUT/'waist-return.jpg'))
gray=cv2.cvtColor(base,cv2.COLOR_BGR2GRAY)
mask=np.zeros_like(gray);mask[930:1270,230:490]=255
sift=cv2.SIFT_create(nfeatures=2400,contrastThreshold=.008)
key0,desc0=sift.detectAndCompute(gray,mask)
matcher=cv2.BFMatcher()


def register(frame):
    target_mask=np.zeros_like(gray);target_mask[850:1270,150:550]=255
    key,desc=sift.detectAndCompute(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),target_mask)
    candidates=[a for a,b in matcher.knnMatch(desc0,desc,k=2) if a.distance<.75*b.distance]
    unique={}
    for match in sorted(candidates,key=lambda m:m.distance):unique.setdefault(match.trainIdx,match)
    matches=list(unique.values())
    src=np.float32([key[m.trainIdx].pt for m in matches]);dst=np.float32([key0[m.queryIdx].pt for m in matches])
    affine,inliers=cv2.estimateAffinePartial2D(src,dst,method=cv2.RANSAC,ransacReprojThreshold=2)
    if affine is None or int(inliers.sum())<12 or not .5<np.linalg.det(affine[:,:2])<1.8:
        raise ValueError('Insufficient stationary lower-body matches')
    residual=np.linalg.norm(cv2.transform(src.reshape(-1,1,2),affine).reshape(-1,2)-dst,axis=1)
    return cv2.warpAffine(frame,affine,(720,1280)),{'inliers':int(inliers.sum()),'median_residual_px':float(np.median(residual[inliers.ravel().astype(bool)])),'affine':affine.tolist()}


def main():
    sheet=Image.new('RGB',(5*360,650),'#eee');draw=ImageDraw.Draw(sheet);records=[]
    landmarks=[]
    seeds={'right_elbow':(166,736,36,50),'left_elbow':(517,736,36,50),
           'right_wrist':(104,891,40,24),'left_wrist':(585,886,40,24)}
    for index,phase in enumerate(['probe-low','probe-high','low','high','return']):
        image,quality=register(cv2.imread(str(OUT/f'waist-{phase}.jpg')))
        cv2.imwrite(str(OUT/f'waist-{phase}-registered.jpg'),image)
        rgb=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB));rgb.thumbnail((360,620));sheet.paste(rgb,(index*360,28))
        draw.text((index*360+5,5),f'{phase}: fixed-leg residual {quality["median_residual_px"]:.2f}px',fill='black')
        records.append({'phase':phase,**quality})
        marks={}
        target=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        for name,(x,y,w,h) in seeds.items():
            template=gray[y-h//2:y+h//2,x-w//2:x+w//2]
            pad=100 if 'wrist' in name else 85
            x0=max(0,x-w//2-pad);y0=max(0,y-h//2-pad)
            search=target[y0:y+h//2+pad,x0:min(720,x+w//2+pad)]
            _,score,_,location=cv2.minMaxLoc(cv2.matchTemplate(search,template,cv2.TM_CCOEFF_NORMED))
            marks[name]={'xy':[x0+location[0]+w//2,y0+location[1]+h//2],'score':round(score,3)}
        landmarks.append({'phase':phase,'landmarks':marks})
    sheet.save(OUT/'waist-registered.jpg')
    (OUT/'waist-registration.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
    (OUT/'waist-arm-landmarks.json').write_text(json.dumps(landmarks,indent=2),encoding='utf-8')
    print(json.dumps(records))


if __name__=='__main__':main()
