"""Show recorded, previous and current frontal faces at the same pixel scale."""
from pathlib import Path
import argparse
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison'
parser=argparse.ArgumentParser();parser.add_argument('--before',default='face-v6-before.png');parser.add_argument('--after',default='face-v7-front.png');parser.add_argument('--out',default='face-v7-comparison.png');args=parser.parse_args()
reference=Image.open(OUT/'face-build/face.jpg').convert('RGB').resize((400,420))
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',19)
small=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',12)
board=Image.new('RGB',(1240,492),'#fafbf9');draw=ImageDraw.Draw(board)
board.paste(reference,(10,42));draw.text((16,10),'录像参考',fill='#263d46',font=font)
for k,(name,title) in enumerate([(args.before,'修改前'),(args.after,'重新捏形后')],start=1):
    image=Image.open(OUT/name).convert('RGB');w,h=image.size
    # Current face camera: half-height 1.48, zoom 4.7, target Y 2.32.
    factor=h/(2.96/4.7)/352.56
    x0=w/2-104.5*factor
    y0=h/2-((1.05+553/352.56)-2.32)*h/(2.96/4.7)
    crop=image.transform((400,420),Image.Transform.AFFINE,(factor/2,0,x0,0,factor/2,y0),Image.Resampling.BICUBIC)
    board.paste(crop,(10+k*410,42));draw.text((16+k*410,10),title,fill='#263d46',font=font)
draw.text((16,468),'仅缩放裁剪对齐；五角度拟合为近似重建，不能替代外形相似度验收。',fill='#52605b',font=small)
board.save(OUT/args.out)
print(OUT/args.out)
