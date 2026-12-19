"""Draws icon.ico (two swap arrows on a red rounded square). Run by build.bat."""
from pathlib import Path

from PIL import Image, ImageDraw

S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, S - 8, S - 8), radius=56, fill=(214, 50, 56, 255))

white = (255, 255, 255, 255)
# top arrow, pointing right
d.rectangle((52, 78, 170, 106), fill=white)
d.polygon([(160, 50), (210, 92), (160, 134)], fill=white)
# bottom arrow, pointing left
d.rectangle((86, 150, 204, 178), fill=white)
d.polygon([(96, 122), (46, 164), (96, 206)], fill=white)

out = Path(__file__).with_name("icon.ico")
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(f"wrote {out}")
