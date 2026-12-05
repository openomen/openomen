"""
Builds the OpenOMEN brand assets from the mark in src/openomen/gui/brand.py.

    nix-shell --run 'QT_QPA_PLATFORM=offscreen python branding/build.py'

(or any Python with PySide6). Writes the SVGs and PNGs in branding/ and the
app icon in src/openomen/gui/icons/. The wordmark is Chakra Petch Bold turned
into outlines, so the SVGs look the same where the font isn't installed
(GitHub, browsers, icon themes).
"""

import os
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter, QPainterPath,
                           QPolygonF, QTransform)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from openomen.gui import brand, theme  # noqa: E402

OUT = os.path.join(ROOT, "branding")
ICONS = os.path.join(ROOT, "src", "openomen", "gui", "icons")
FONTS = os.path.join(ROOT, "src", "openomen", "gui", "fonts")

# Ink colors for each background the assets go on.
ON_DARK = {"o": theme.WHITE, "slash": theme.RED, "text": theme.WHITE, "sub": theme.STEEL}
ON_LIGHT = {"o": theme.GUNMETAL, "slash": theme.RED, "text": theme.GUNMETAL, "sub": "#55575E"}


def polygon_path(points, transform=QTransform()):
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
    path.closeSubpath()
    return transform.map(path)


def mark_shapes(ink, x=0.0, y=0.0, size=brand.SIZE):
    t = QTransform()
    t.translate(x, y)
    t.scale(size / brand.SIZE, size / brand.SIZE)
    return [(polygon_path(brand.O_SHAPE, t), ink["o"]), (polygon_path(brand.SLASH, t), ink["slash"])]


def text_path(text, pixel_size, family, weight=QFont.Bold):
    font = QFont(family)
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    path = QPainterPath()
    path.addText(QPointF(0, 0), font, text)
    return path


def wordmark_shapes(ink, family, height):
    """ Mark + "OpenOMEN", the capitals centered on the mark's O at 3/4 of its height. """
    mark = mark_shapes(ink, 0, 0, height)
    unit = height / brand.SIZE
    o_top, o_bottom = 36 * unit, 244 * unit        # the O's outer edges inside the mark
    cap = (o_bottom - o_top) * 0.75
    probe = text_path("O", 1000, family).boundingRect()   # baseline at y = 0
    scale = cap / probe.height()
    text = text_path("OpenOMEN", round(1000 * scale), family)
    baseline = (o_top + o_bottom) / 2 + cap / 2 + probe.bottom() * scale
    t = QTransform()
    t.translate(232 * unit + height * 0.16 - text.boundingRect().left(), baseline)
    return mark + [(t.map(text), ink["text"])]


def tagline_shapes(text, ink, family, pixel_size, x, baseline):
    path = text_path(text, pixel_size, family, QFont.Medium)
    t = QTransform()
    t.translate(x, baseline)
    return [(t.map(path), ink["sub"])]


def icon_shapes():
    """ App icon: the mark on a gunmetal tile with the brand's cut top-left corner. """
    tile = [(52, 8), (248, 8), (248, 248), (8, 248), (8, 52)]
    tile_path = polygon_path(tile)
    edge = polygon_path([(56, 16), (240, 16), (240, 240), (16, 240), (16, 56)])
    pad = 44
    return ([(tile_path, theme.GUNMETAL), (tile_path.subtracted(edge), theme.ETCH)]
            + mark_shapes(ON_DARK, pad, pad - 2, 256 - 2 * pad))


# ---------------------------------------------------------------- writers

def svg_d(path):
    parts = []
    for poly in path.toFillPolygons():
        pts = [poly[i] for i in range(poly.size())]
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts = pts[:-1]
        parts.append("M" + " L".join(f"{p.x():.2f} {p.y():.2f}" for p in pts) + " Z")
    return " ".join(parts)


def svg_d_curves(path):
    """ Path data that keeps the font's curves instead of flattening them. """
    out, i, n = [], 0, path.elementCount()
    while i < n:
        e = path.elementAt(i)
        if e.type == QPainterPath.MoveToElement:
            out.append(f"M{e.x:.2f} {e.y:.2f}")
        elif e.type == QPainterPath.LineToElement:
            out.append(f"L{e.x:.2f} {e.y:.2f}")
        elif e.type == QPainterPath.CurveToElement:
            c2, end = path.elementAt(i + 1), path.elementAt(i + 2)
            out.append(f"C{e.x:.2f} {e.y:.2f} {c2.x:.2f} {c2.y:.2f} {end.x:.2f} {end.y:.2f}")
            i += 2
        i += 1
    return " ".join(out) + " Z"


def write_svg(name, shapes, width, height, background=None, title="OpenOMEN", folder=OUT):
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" '
             f'width="{width:g}" height="{height:g}" role="img" aria-label="{title}">',
             f"  <title>{title}</title>"]
    if background:
        lines.append(f'  <rect width="{width:g}" height="{height:g}" fill="{background}"/>')
    for path, color in shapes:
        has_curves = any(path.elementAt(i).type == QPainterPath.CurveToElement
                         for i in range(path.elementCount()))
        d = svg_d_curves(path) if has_curves else svg_d(path)
        # Glyph outlines overlap, so they fill nonzero; polygon paths can have holes.
        rule = "nonzero" if has_curves else "evenodd"
        lines.append(f'  <path fill="{color}" fill-rule="{rule}" d="{d}"/>')
    lines.append("</svg>")
    with open(os.path.join(folder, name), "w") as f:
        f.write("\n".join(lines) + "\n")


def write_png(name, shapes, width, height, scale=1.0, background=None, folder=OUT):
    image = QImage(round(width * scale), round(height * scale), QImage.Format_ARGB32)
    image.fill(QColor(background) if background else Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(scale, scale)
    p.setPen(Qt.NoPen)
    for path, color in shapes:
        p.setBrush(QColor(color))
        p.drawPath(path)
    p.end()
    image.save(os.path.join(folder, name))


def bounds(shapes):
    rect = QRectF()
    for path, _color in shapes:
        rect = rect.united(path.boundingRect())
    return rect


def fit(shapes, pad_x, pad_y):
    """ Moves shapes to start at (pad_x, pad_y); returns them with the canvas size. """
    box = bounds(shapes)
    t = QTransform()
    t.translate(pad_x - box.left(), pad_y - box.top())
    return [(t.map(p), c) for p, c in shapes], box.width() + 2 * pad_x, box.height() + 2 * pad_y


def main():
    _app = QGuiApplication(sys.argv[:1])
    family = QFontDatabase.applicationFontFamilies(
        QFontDatabase.addApplicationFont(os.path.join(FONTS, "ChakraPetch-Bold.ttf")))[0]
    body = QFontDatabase.applicationFontFamilies(
        QFontDatabase.addApplicationFont(os.path.join(FONTS, "Barlow-Medium.ttf")))[0]

    # The mark alone.
    for suffix, ink in (("dark", ON_DARK), ("light", ON_LIGHT)):
        write_svg(f"openomen-mark-{suffix}.svg", mark_shapes(ink), 256, 256)
    write_png("openomen-mark-dark.png", mark_shapes(ON_DARK), 256, 256, scale=2)

    # Mark + wordmark, for READMEs and the website.
    for suffix, ink in (("dark", ON_DARK), ("light", ON_LIGHT)):
        shapes, w, h = fit(wordmark_shapes(ink, family, 160), 0, 0)
        write_svg(f"openomen-logo-{suffix}.svg", shapes, round(w, 2), round(h, 2))
        write_png(f"openomen-logo-{suffix}.png", shapes, w, h, scale=2)

    # App icon, for the window and the desktop menu.
    icon = icon_shapes()
    write_svg("openomen-desktop.svg", icon, 256, 256, title="OpenOMEN", folder=ICONS)
    write_png("openomen-desktop.png", icon, 256, 256, folder=ICONS)
    write_png("openomen-icon-512.png", icon, 256, 256, scale=2)

    # GitHub social preview (Settings > Social preview), 1280 x 640.
    logo, w, h = fit(wordmark_shapes(ON_DARK, family, 150), 0, 0)
    x, y = (1280 - w) / 2, 640 / 2 - h / 2 - 30
    t = QTransform()
    t.translate(x, y)
    logo = [(t.map(p), c) for p, c in logo]
    tagline = "Fans, power and lighting for HP OMEN and Victus laptops on Linux"
    tag = text_path(tagline, 36, body, QFont.Medium)
    line = tagline_shapes(tagline, ON_DARK, body, 36,
                          (1280 - tag.boundingRect().width()) / 2, y + h + 80)
    stripe = polygon_path([(0, 628), (1280, 628), (1280, 640), (0, 640)])
    social = logo + line + [(stripe, theme.RED)]
    write_png("social-preview.png", social, 1280, 640, background=theme.BLACK)

    print("Wrote assets to", OUT, "and", ICONS)


if __name__ == "__main__":
    main()
