"""Mascotte minimal: due santi parassiti che scroccano al coffee break.

Stile minimal flat vector: 3 colori su fondo avorio, tanto spazio negativo,
figure geometriche pulite che arraffano cornetti, arancini catanesi a punta e caffè.
`python -m scroccum.mascot` rigenera `assets/scroccum.png`.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = (245, 240, 230)
RED = (140, 28, 44)
MUS = (224, 165, 38)
INK = (30, 30, 30)
CREAM = (255, 252, 245)


def _font(size: int, bold: bool = True) -> ImageFont.ImageFont:
    names = (
        ["DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"]
        if bold else ["DejaVuSans.ttf", "arial.ttf", "LiberationSans-Regular.ttf"]
    )
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _spaced(d: ImageDraw.ImageDraw, cx: int, y: int, text: str, font, fill, spacing: int) -> None:
    widths = [d.textlength(ch, font=font) for ch in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x = cx - total / 2
    for ch, w in zip(text, widths):
        d.text((x, y), ch, font=font, fill=fill)
        x += w + spacing


def render(size: int = 1024) -> Image.Image:
    S = 2048  # rendering 2x supersampled per bordi ultra-nitidi
    img = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(img)
    W = 26

    # linea pavimento minimal
    d.line([(180, 1460), (1868, 1460)], fill=INK, width=10)

    # ── tavolo del coffee break al centro ──
    d.polygon([(640, 1030), (1440, 1030), (1405, 1270), (675, 1270)], fill=RED)
    d.rectangle([610, 1000, 1470, 1032], fill=INK)
    d.line([(715, 1270), (715, 1460)], fill=INK, width=16)
    d.line([(1365, 1270), (1365, 1460)], fill=INK, width=16)
    _spaced(d, 1040, 1120, "COFFEE BREAK", _font(46), CREAM, 10)

    # vassoio 1: cornetti
    d.ellipse([675, 972, 865, 1004], fill=CREAM, outline=INK, width=6)
    for x0 in (700, 772):
        d.pieslice([x0, 916, x0 + 82, 996], 180, 360, fill=MUS)
        d.line([(x0 + 28, 924), (x0 + 28, 956)], fill=BG, width=5)
        d.line([(x0 + 54, 924), (x0 + 54, 956)], fill=BG, width=5)

    # vassoio 2: arancini catanesi (rigorosamente a punta!)
    d.ellipse([892, 972, 1082, 1004], fill=CREAM, outline=INK, width=6)
    for cx in (937, 987, 1037):
        d.polygon([(cx - 25, 984), (cx + 25, 984), (cx, 912)], fill=MUS)
        d.ellipse([cx - 25, 970, cx + 25, 996], fill=MUS)

    # tazzine + thermos del caffè
    for x in (1112, 1172):
        d.rounded_rectangle([x, 944, x + 42, 998], radius=8, fill=CREAM, outline=INK, width=6)
    d.rounded_rectangle([1265, 755, 1385, 1000], radius=30, fill=MUS)
    d.rectangle([1295, 725, 1355, 757], fill=INK)
    d.line([(1265, 925), (1230, 925), (1230, 948)], fill=INK, width=11)
    for i, x in enumerate((1295, 1325, 1355)):  # vapore
        d.arc([x - 14, 645 - i * 6, x + 14, 705 - i * 6], 90, 270, fill=INK, width=6)

    # ── parassita #1 (sinistra, bordeaux): in punta di piedi, sfila un cornetto e imbocca il tupperware ──
    d.ellipse([350, 495, 520, 555], outline=MUS, width=12)                             # aureola
    d.rounded_rectangle([345, 760, 515, 1145], radius=75, fill=RED)                    # busto
    d.ellipse([345, 575, 515, 745], fill=INK)                                          # testa
    for ex in (452, 492):                                                              # occhi furtivi →
        d.ellipse([ex - 15, 640, ex + 15, 670], fill=CREAM)
        d.ellipse([ex - 2, 648, ex + 12, 662], fill=INK)
    d.line([(398, 1135), (382, 1455)], fill=INK, width=W)                              # gamba d'appoggio
    d.line([(352, 1455), (400, 1455)], fill=INK, width=W)
    d.line([(462, 1135), (538, 1345), (595, 1440)], fill=INK, width=W, joint="curve")  # gamba in punta
    for y, x0 in ((1408, 626), (1380, 636), (1352, 646)):                              # linee movimento furtivo
        d.line([(x0, y), (x0 + 44, y - 6)], fill=INK, width=8)
    # braccio anteriore che afferra un cornetto a mezz'aria
    d.line([(498, 845), (625, 885), (705, 912)], fill=INK, width=W, joint="curve")
    d.ellipse([689, 896, 723, 930], fill=INK)
    # braccio posteriore con tupperware/sacchetto pieno di bottino
    d.line([(365, 855), (285, 965), (295, 1045)], fill=INK, width=W, joint="curve")
    d.line([(295, 1045), (295, 1085)], fill=INK, width=10)                             # manico sacchetto
    d.rounded_rectangle([235, 1082, 355, 1192], radius=16, fill=CREAM, outline=INK, width=8)
    d.rectangle([228, 1072, 362, 1094], fill=RED)                                      # coperchio tupperware
    d.ellipse([277, 1022, 313, 1058], fill=INK)                                        # mano sul manico

    # ── parassita #2 (destra, senape): sguardo innocente, arraffa arancino + caffè dietro la schiena ──
    d.ellipse([1555, 480, 1725, 540], outline=RED, width=12)                           # aureola
    d.rounded_rectangle([1555, 750, 1725, 1130], radius=75, fill=MUS)                  # busto
    d.ellipse([1555, 560, 1725, 730], fill=INK)                                        # testa
    for ex in (1585, 1625):                                                            # occhi furtivi ←
        d.ellipse([ex - 15, 625, ex + 15, 655], fill=CREAM)
        d.ellipse([ex - 12, 633, ex + 2, 647], fill=INK)
    d.line([(1602, 1122), (1588, 1455)], fill=INK, width=W)
    d.line([(1682, 1122), (1696, 1455)], fill=INK, width=W)
    d.line([(1555, 1455), (1602, 1455)], fill=INK, width=W)
    d.line([(1685, 1455), (1735, 1455)], fill=INK, width=W)
    # braccio lunghissimo che pesca dal tavolo
    d.line([(1570, 845), (1380, 895), (1145, 922)], fill=INK, width=W, joint="curve")
    d.ellipse([1127, 905, 1161, 939], fill=INK)
    # braccio dietro la schiena con arancino trafugato nel tovagliolo
    d.line([(1710, 845), (1795, 945), (1775, 1030)], fill=INK, width=W, joint="curve")
    d.rounded_rectangle([1748, 1025, 1836, 1105], radius=14, fill=CREAM, outline=INK, width=7)
    d.polygon([(1772, 1032), (1812, 1032), (1792, 982)], fill=MUS)                     # arancino nel tovagliolo
    d.ellipse([1757, 1012, 1793, 1048], fill=INK)                                      # mano

    # ── tipografia liturgica minimal ──
    _spaced(d, S // 2, 1575, "VIVAT PARASITUS", _font(108), INK, 14)
    _spaced(d, S // 2, 1720, "DEUS EUM BENEDICAT", _font(56, bold=False), RED, 18)

    return img.resize((size, size), Image.LANCZOS)


def ensure_mascot(path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        render().save(path, optimize=True)
    return path


if __name__ == "__main__":
    from .config import MASCOT_PATH
    MASCOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    render().save(MASCOT_PATH, optimize=True)
    print(f"Mascotte salvata in {MASCOT_PATH}")
