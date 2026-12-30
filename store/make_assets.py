"""스토어 패키지에 들어가는 아이콘을 만든다: python store/make_assets.py"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "assets"
NAVY, YELLOW, BLUE, PALE = (27, 37, 89, 255), (255, 228, 92, 255), (51, 67, 143, 255), (169, 180, 228, 255)
S = 1024


def icon():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, S - 1, S - 1), 190, fill=NAVY)
    lo, hi, thick, length = 150, 874, 70, 190
    for x, y, sx, sy in ((lo, lo, 1, 1), (hi, lo, -1, 1), (lo, hi, 1, -1), (hi, hi, -1, -1)):
        for w, h in ((length, thick), (thick, length)):
            (x0, x1), (y0, y1) = sorted((x, x + sx * w)), sorted((y, y + sy * h))
            d.rectangle((x0, y0, x1, y1), fill=YELLOW)
    d.rounded_rectangle((312, 250, 712, 774), 30, fill="white")
    d.rounded_rectangle((372, 326, 572, 370), 10, fill=NAVY)
    d.rectangle((360, 436, 664, 520), fill=YELLOW)
    d.rounded_rectangle((372, 462, 636, 494), 16, fill=BLUE)
    for y, right in ((580, 652), (660, 560)):
        d.rounded_rectangle((372, y, right, y + 34), 17, fill=PALE)
    return im


def fit(size, ratio):
    """투명한 바탕 가운데에 아이콘을 놓는다. ratio는 짧은 변 대비 아이콘 크기."""
    w, h = size
    n = round(min(w, h) * ratio)
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    canvas.alpha_composite(ART.resize((n, n), Image.LANCZOS), ((w - n) // 2, (h - n) // 2))
    return canvas


ART = icon()
OUT.mkdir(exist_ok=True)
for name, size, ratio in (("StoreLogo", (50, 50), 1), ("Square44x44Logo", (44, 44), 1),
                          ("Square150x150Logo", (150, 150), 0.66), ("Wide310x150Logo", (310, 150), 0.66)):
    fit(size, ratio).save(OUT / f"{name}.scale-100.png")
    fit((size[0] * 2, size[1] * 2), ratio).save(OUT / f"{name}.scale-200.png")
for n in (16, 24, 32, 48, 256):  # 작업 표시줄과 시작 메뉴에 쓰인다
    for suffix in ("", "_altform-unplated"):
        fit((n, n), 1).save(OUT / f"Square44x44Logo.targetsize-{n}{suffix}.png")
