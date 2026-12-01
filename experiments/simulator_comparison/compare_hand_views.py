"""Arrange unmodified screenshots to review the rebuilt hand from three sides."""
from pathlib import Path
import argparse
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison'
parser=argparse.ArgumentParser();parser.add_argument('--prefix',default='hand-v9');args=parser.parse_args()
panel_width,panel_height=420,590
board=Image.new('RGB',(panel_width*3+40,panel_height+82),'#fafbf9')
draw=ImageDraw.Draw(board);font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20)
small=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',13)
for column,(phase,label) in enumerate([('back','掌背'),('side','侧面厚度'),('palm','掌面与拇指')]):
    image=Image.open(OUT/f'{args.prefix}-{phase}.png').convert('RGB');width,height=image.size
    crop=image.crop((width//2-210,30,width//2+210,620)).resize((panel_width,panel_height))
    x=10+column*(panel_width+10);board.paste(crop,(x,42));draw.text((x+10,10),label,fill='#263d46',font=font)
draw.text((20,panel_height+54),'实拍约束下重建的三维手部；厚度为估计，未宣称扫描精度或独立手指驱动。',fill='#52605b',font=small)
board.save(OUT/f'{args.prefix}-three-views.png');print(OUT/f'{args.prefix}-three-views.png')
