from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .config import ROOT

def make_thumbnail(story: dict, kind: str, path: Path):
    w,h=(1280,720)
    im=Image.new("RGB",(w,h),(7,12,32))
    d=ImageDraw.Draw(im)
    for y in range(h):
        c=int(12+35*y/h)
        d.line((0,y,w,y),fill=(6,c,c+35))
    d.ellipse((850,80,1200,430),outline=(20,120,210),width=12)
    d.ellipse((910,140,1140,370),outline=(225,30,145),width=7)
    d.line((130,500,520,170),fill=(35,220,245),width=22)
    d.line((520,170,740,480),fill=(245,60,180),width=22)
    d.ellipse((90,110,220,240),outline=(245,250,255),width=18)
    d.ellipse((650,270,780,400),outline=(245,250,255),width=18)
    try: f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",66)
    except OSError: f=ImageFont.load_default()
    title=(story.get("title") or "THE NEXT FIGHT").upper()[:34]
    d.rounded_rectangle((42,535,1238,680),radius=24,fill=(2,5,18),outline=(30,190,240),width=4)
    d.text((75,565),title,font=f,fill=(255,255,255),stroke_width=2,stroke_fill=(5,10,25))
    d.text((48,35),"THESTICKRIOT  •  RIFTBOUND",font=ImageFont.load_default(),fill=(90,225,255))
    path.parent.mkdir(parents=True,exist_ok=True)
    im.save(path,quality=94)
    return path
