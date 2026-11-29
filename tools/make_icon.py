from __future__ import annotations
from pathlib import Path
from PIL import Image, ImageDraw

VIOLET = (139, 92, 246)
VIOLET_DARK = (91, 33, 182)
WHITE = (255, 255, 255)
GREY = (221, 214, 254)

def draw(size):
    scale = 8
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=VIOLET)
    d.rounded_rectangle([int(s * 0.035)] * 2 + [s - int(s * 0.035)] * 2,
                        radius=int(s * 0.19), outline=VIOLET_DARK, width=int(s * 0.012))
    # clipboard body
    d.rounded_rectangle([int(s*0.26), int(s*0.24), int(s*0.74), int(s*0.80)],
                        radius=int(s*0.05), fill=WHITE)
    # clip at the top
    d.rounded_rectangle([int(s*0.40), int(s*0.16), int(s*0.60), int(s*0.30)],
                        radius=int(s*0.03), fill=GREY)
    # three history lines
    d.rectangle([int(s*0.34), int(s*0.40), int(s*0.66), int(s*0.45)], fill=VIOLET)
    d.rectangle([int(s*0.34), int(s*0.52), int(s*0.66), int(s*0.57)], fill=GREY)
    d.rectangle([int(s*0.34), int(s*0.64), int(s*0.56), int(s*0.69)], fill=GREY)
    return img.resize((size, size), Image.LANCZOS)

def main():
    root = Path(__file__).resolve().parent.parent
    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    master = draw(1024)
    master.save(assets / "clipstack.ico", sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
    (root / "docs").mkdir(exist_ok=True)
    master.resize((256,256), Image.LANCZOS).save(root / "docs" / "icon.png")
    print("icon written")

if __name__ == "__main__":
    main()
