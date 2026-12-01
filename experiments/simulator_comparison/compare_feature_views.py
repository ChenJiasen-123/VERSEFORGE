"""Crop identical nose/mouth regions from recordings and fixed-camera renders."""
import argparse
import json
from pathlib import Path

from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'var/simulator-comparison'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--before',required=True);parser.add_argument('--after',required=True);args=parser.parse_args()
    views=json.loads((OUT/'face-build/multi-view-landmarks.json').read_text())
    canvases=[Image.open(OUT/f'face-{revision}-matched-canvas.png').convert('RGB') for revision in [args.before,args.after]]
    board=Image.new('RGB',(1300,730),'#fafbf9');draw=ImageDraw.Draw(board);font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',15)
    for column,view in enumerate(views):
        points=[view['landmarks'][i] for i in [1,2,61,291,17]]
        cx=sum(p['x']*230 for p in points)/len(points);cy=sum(p['y']*230 for p in points)/len(points)
        box=(round(cx-35),round(cy-28),round(cx+35),round(cy+28))
        images=[Image.open(OUT/'face-build'/view['image']).convert('RGB')]+[canvas.crop((column*238,0,column*238+230,230)) for canvas in canvases]
        for row,(image,label) in enumerate(zip(images,['实拍',args.before,args.after])):
            x=column*260+4;y=8+row*238
            draw.text((x+4,y),view['phase']+' · '+label,font=font,fill='#263d46')
            board.paste(image.crop(box).resize((252,202)),(x,y+25))
    draw.text((8,715),'同列相同裁剪与缩放，原照片未形变；模型沿用固定近似相机。',font=font,fill='#52605b')
    board.save(OUT/f'nose-mouth-{args.before}-{args.after}.png')


if __name__=='__main__':main()
