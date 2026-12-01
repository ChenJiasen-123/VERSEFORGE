"""Cache unaltered head crops from the existing five waist-view frames."""
import json
from pathlib import Path
from PIL import Image

ROOT=Path(__file__).resolve().parents[2]
BUILD=ROOT/'var/simulator-comparison/face-build'
observations=json.loads((ROOT/'experiments/simulator_comparison/waist_front_annotations.json').read_text())
views=[]
for row in observations['knots']:
    x,y=row['head_center'];crop=[round(x-115),round(y-105),230,230]
    name='view-'+row['phase']+'.jpg'
    image=Image.open(ROOT/('var/simulator-comparison/video-730a70b7/waist-'+row['phase']+'-registered.jpg'))
    image.crop((crop[0],crop[1],crop[0]+230,crop[1]+230)).save(BUILD/name,quality=98)
    views.append({'phase':row['phase'],'crop':crop,'image':name,'native_waist':row['value']})
(BUILD/'views.json').write_text(json.dumps(views),encoding='utf-8')
print('Cached',len(views),'existing recorded views')
