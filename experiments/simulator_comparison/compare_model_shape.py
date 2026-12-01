"""Render a transparent, fixed-scale comparison of the photo and 3D screenshot.

The reference stays a static recorded image; it is never deformed to the model.
"""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison'
observed=json.loads((ROOT/'experiments/simulator_comparison/robot_shape_observations.json').read_text())
source=Image.open(ROOT/observed['reference']).convert('RGB')
model=Image.open(OUT/'recorded-v6-front.png').convert('RGB')
width,height=model.size
panel_width=470
left=(width-panel_width)//2
pixels_per_model_unit=height/2.96
scale=pixels_per_model_unit/observed['projection']['pixels_per_model_unit']
# Inverse of the documented source-pixel -> model-world -> screen transform.
x_offset=344.5+(left-width/2)/scale
y_offset=838+(1.05-1.2)*352.56-height/(2*scale)
reference=source.transform((panel_width,height),Image.Transform.AFFINE,
    (1/scale,0,x_offset,0,1/scale,y_offset),Image.Resampling.BICUBIC,fillcolor=(147,149,145))
board=Image.new('RGB',(panel_width*2+30,height+96),'#fafbf9')
board.paste(reference,(10,50));board.paste(model.crop((left,0,left+panel_width,height)),(panel_width+20,50))
draw=ImageDraw.Draw(board);font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20);small=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',13)
draw.text((20,12),'录像参考',fill='#263d46',font=font)
draw.text((panel_width+30,12),'当前三维模型 · 中位',fill='#263d46',font=font)
draw.text((20,height+58),'同一投影比例；原录像只缩放与裁剪。侧向深度仍为估计，外形尚未完全匹配。',fill='#52605b',font=small)
board.save(OUT/'recorded-v6-comparison.png')
print(OUT/'recorded-v6-comparison.png')
