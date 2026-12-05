""" Widget kit: chamfered instruments, peak-hold scales, core columns, choices, nav. """

from collections import deque

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import brand, motion, theme
from .motion import Tween, mix

PEAK_WINDOW = 80  # samples kept for peak-hold (~2 minutes at 1.5 s)


# ------------------------------------------------------------------ helpers

def label(text="", object_name=None, wrap=False):
    w = QLabel(text)
    if object_name:
        w.setObjectName(object_name)
    w.setWordWrap(wrap)
    return w


def section(text):
    return label(text, "Section")


def hairline():
    line = QFrame()
    line.setObjectName("Hairline")
    line.setFixedHeight(1)
    return line


def vline():
    line = QFrame()
    line.setObjectName("Hairline")
    line.setFixedWidth(1)
    return line


def set_color(widget, hex_color):
    widget.setStyleSheet(f"color: {hex_color};")


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def chamfer_path(rect, cut=theme.CHAMFER):
    """ Rectangle with the top-left corner cut at 45°. """
    poly = QPolygonF([
        QPointF(rect.left() + cut, rect.top()),
        QPointF(rect.right(), rect.top()),
        QPointF(rect.right(), rect.bottom()),
        QPointF(rect.left(), rect.bottom()),
        QPointF(rect.left(), rect.top() + cut),
    ])
    path = QPainterPath()
    path.addPolygon(poly)
    path.closeSubpath()
    return path


# ------------------------------------------------------------------ steady numbers

def _digit_cell(metrics):
    return max(metrics.horizontalAdvance(d) for d in "0123456789")


def tabular_width(metrics, text):
    """ Width of text when every digit gets the width of the widest one. """
    cell = _digit_cell(metrics)
    return sum(cell if ch.isdigit() else metrics.horizontalAdvance(ch) for ch in text)


def draw_tabular(p, rect, text, align=Qt.AlignLeft):
    """
    Draw text with fixed-width digits. Chakra Petch has no tabular figures, so
    without this a reading like 2715 -> 2403 shifts sideways on every update.
    """
    metrics = QFontMetricsF(p.font())
    cell = _digit_cell(metrics)
    width = tabular_width(metrics, text)
    if align & Qt.AlignRight:
        x = rect.right() - width
    elif align & Qt.AlignHCenter:
        x = rect.center().x() - width / 2
    else:
        x = rect.left()
    baseline = rect.center().y() + (metrics.ascent() - metrics.descent()) / 2
    for ch in text:
        advance = metrics.horizontalAdvance(ch)
        if ch.isdigit():
            p.drawText(QPointF(x + (cell - advance) / 2, baseline), ch)
            x += cell
        else:
            p.drawText(QPointF(x, baseline), ch)
            x += advance


class Numeral(QWidget):
    """ A label-like reading in the display font whose digits don't shift as they change. """

    def __init__(self, text="", point_size=15, parent=None):
        super().__init__(parent)
        self.text = text
        self.display_font = theme.display_font(point_size, QFont.DemiBold)
        self.metrics = QFontMetricsF(self.display_font)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setFixedHeight(int(self.metrics.height()) + 2)

    def setText(self, text):
        if text != self.text:
            self.text = text
            self.updateGeometry()
            self.update()

    def sizeHint(self):
        return QSize(int(tabular_width(self.metrics, self.text)) + 2, self.height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setFont(self.display_font)
        p.setPen(QColor(theme.WHITE))
        draw_tabular(p, QRectF(self.rect()), self.text, Qt.AlignLeft)


# ------------------------------------------------------------------ chamfered panel

class ChamferPanel(QFrame):
    """ Gunmetal panel with the OMEN cut corner. Reserved for live instruments. """

    def __init__(self, parent=None, margins=(22, 14, 22, 12)):
        super().__init__(parent)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(12)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(chamfer_path(QRectF(self.rect())), QColor(theme.GUNMETAL))


# ------------------------------------------------------------------ peak-hold scale

class ScaleMeter(QWidget):
    """
    Horizontal instrument with one row per reading: name, big numeral, a bar on a
    ticked scale, and a peak-hold tick for the highest value of the last ~2 minutes.
    Readings glide to each new value; hovering a row shows its peak value.
    """

    LABEL_W = 56
    ROW_H = 52

    def __init__(self, minimum, maximum, tick_step, unit, tick_format=str, value_format="{:.0f}",
                 color_fn=None, fill_fn=None, auto_max_step=None, parent=None):
        super().__init__(parent)
        self.minimum, self.maximum = minimum, maximum
        self.tick_step = tick_step
        self.unit = unit
        self.tick_format = tick_format
        self.value_format = value_format
        self.color_fn = color_fn or (lambda _v: theme.WHITE)
        self.fill_fn = fill_fn or (lambda _v: theme.BAR)
        self.auto_max_step = auto_max_step  # grow the scale in these steps if a value exceeds it
        self.rows = []  # dicts: name, detail, history
        self.shown = Tween(self)  # the readings as drawn, easing toward the latest values
        self.hover_row = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.big = theme.display_font(theme.HERO_PT, QFont.DemiBold)
        self.name_font = theme.display_font(10.5, QFont.DemiBold)
        self.small = theme.font(theme.BODY, theme.CAPTION_PT)
        self.numeral_w = tabular_width(QFontMetricsF(self.big), "8888") + 8
        self._resize()

    def _resize(self):
        self.setFixedHeight(max(1, len(self.rows)) * self.ROW_H + 24)

    def set_rows(self, names):
        if [r["name"] for r in self.rows] == list(names):
            return
        self.rows = [{"name": n, "detail": "", "history": deque(maxlen=PEAK_WINDOW)} for n in names]
        self.shown.set([None] * len(self.rows), animate=False)
        self._resize()
        self.update()

    def set_value(self, index, value, detail=""):
        row = self.rows[index]
        row["detail"] = detail
        if value is not None:
            row["history"].append(value)
            if self.auto_max_step and value > self.maximum:
                step = self.auto_max_step
                self.maximum = int(-(-value // step) * step)
        targets = self.shown.target()
        targets[index] = value
        self.shown.set(targets)
        self.update()

    def sizeHint(self):
        return QSize(600, self.height())

    def mouseMoveEvent(self, event):
        row = int(event.position().y() // self.ROW_H)
        row = row if 0 <= row < len(self.rows) else None
        if row != self.hover_row:
            self.hover_row = row
            self.update()

    def leaveEvent(self, event):
        self.hover_row = None
        self.update()
        super().leaveEvent(event)

    def _x(self, value, left, width):
        span = (self.maximum - self.minimum) or 1
        return left + (min(max(value, self.minimum), self.maximum) - self.minimum) / span * width

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left = self.LABEL_W + self.numeral_w
        width = self.width() - left - 4
        bar_h = 6
        shown = self.shown.values()

        for i, row in enumerate(self.rows):
            top = i * self.ROW_H
            mid = top + self.ROW_H / 2 + 2
            value = shown[i] if i < len(shown) else None

            p.setFont(self.name_font)
            p.setPen(QColor(theme.STEEL))
            p.drawText(QRectF(0, top, self.LABEL_W, self.ROW_H), Qt.AlignLeft | Qt.AlignVCenter, row["name"])

            p.setFont(self.big)
            p.setPen(QColor(self.color_fn(value) if value is not None else theme.DIM))
            text = self.value_format.format(value) if value is not None else "–"
            draw_tabular(p, QRectF(self.LABEL_W, top, self.numeral_w - 10, self.ROW_H), text, Qt.AlignRight)

            # track
            track = QRectF(left, mid - bar_h / 2, width, bar_h)
            p.fillRect(track, QColor(theme.GUNMETAL_2))
            # fill with a slanted leading edge
            if value is not None:
                x = self._x(value, left, width)
                if x > left + 2:
                    slant = min(bar_h * 0.6, x - left)
                    fill = QPolygonF([QPointF(left, track.top()), QPointF(x, track.top()),
                                      QPointF(x - slant, track.bottom()), QPointF(left, track.bottom())])
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(self.fill_fn(value)))
                    p.drawPolygon(fill)
            # peak hold: the tick always, its value while the row is hovered
            if row["history"]:
                peak = max(row["history"])
                px = self._x(peak, left, width)
                p.setPen(QPen(QColor(theme.WHITE), 2))
                p.drawLine(QPointF(px, track.top() - 5), QPointF(px, track.bottom() + 2))
                if self.hover_row == i:
                    p.setFont(self.small)
                    p.setPen(QColor(theme.STEEL))
                    peak_text = f"Peak {self.value_format.format(peak)}"
                    tw = QFontMetricsF(self.small).horizontalAdvance(peak_text)
                    tx = min(max(px - tw / 2, left), left + width - tw)
                    p.drawText(QPointF(tx, track.top() - 9), peak_text)
            if row["detail"]:
                p.setFont(self.small)
                p.setPen(QColor(theme.DIM))
                p.drawText(QRectF(left, track.bottom() + 5, width, 16), Qt.AlignRight | Qt.AlignTop,
                           row["detail"])

        # scale ticks under the last row
        base = len(self.rows) * self.ROW_H + 2
        p.setFont(self.small)
        tick = self.minimum
        while tick <= self.maximum + 1e-9:
            x = self._x(tick, left, width)
            p.setPen(QPen(QColor(theme.ETCH), 1))
            p.drawLine(QPointF(x, base - 6), QPointF(x, base))
            p.setPen(QColor(theme.DIM))
            text = self.tick_format(tick)
            tw = QFontMetricsF(self.small).horizontalAdvance(text)
            p.drawText(QPointF(min(max(x - tw / 2, left), left + width - tw), base + 16), text)
            tick += self.tick_step
        p.setPen(QColor(theme.DIM))
        p.drawText(QRectF(0, base, left - 12, 20), Qt.AlignRight | Qt.AlignVCenter, self.unit)


# ------------------------------------------------------------------ bars

class Meter(QWidget):
    """ Flat 4 px usage bar (0-100) that glides to each new value. """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.shown = Tween(self, values=[0.0])
        self.setFixedHeight(4)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_value(self, value):
        self.shown.set([max(0.0, min(100.0, float(value or 0)))])

    def paintEvent(self, _event):
        p = QPainter(self)
        r = QRectF(self.rect())
        p.fillRect(r, QColor(theme.GUNMETAL_2))
        value = self.shown.value()
        if value > 0:
            p.fillRect(QRectF(r.left(), r.top(), max(2, r.width() * value / 100), r.height()),
                       QColor(theme.BAR))


class CoreColumns(QWidget):
    """ One vertical column per CPU thread, filled from the bottom by its load. """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cores = []
        self.shown = Tween(self)
        self.setFixedHeight(72)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.small = theme.font(theme.BODY, 8.5)

    def set_cores(self, cores):
        self.cores = cores or []
        self.shown.set([c["usage_pct"] for c in self.cores])
        self.setToolTip("\n".join(
            f"Thread {c['cpu']}: {c['usage_pct']:.0f}%" + (f", {c['freq_mhz'] / 1000:.2f} GHz" if c.get("freq_mhz") else "")
            for c in self.cores))

    def paintEvent(self, _event):
        if not self.cores:
            return
        p = QPainter(self)
        n = len(self.cores)
        gap = 3
        col_w = (self.width() - gap * (n - 1)) / n
        area_h = self.height() - 18
        p.setFont(self.small)
        for i, (core, usage) in enumerate(zip(self.cores, self.shown.values())):
            x = i * (col_w + gap)
            p.fillRect(QRectF(x, 0, col_w, area_h), QColor(theme.GUNMETAL_2))
            h = area_h * usage / 100
            if h >= 1:
                p.fillRect(QRectF(x, area_h - h, col_w, h), QColor(theme.BAR))
            p.setPen(QColor(theme.DIM))
            p.drawText(QRectF(x, area_h + 2, col_w, 16), Qt.AlignHCenter | Qt.AlignTop, str(core["cpu"]))


# ------------------------------------------------------------------ keyboard focus

KEYBOARD_REASONS = (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason)


class KeyboardFocusMixin:
    """ Draw focus indicators only when focus arrived from the keyboard, not from a click or startup. """

    _keyboard_focus = False

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in KEYBOARD_REASONS
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self._keyboard_focus = False
        super().focusOutEvent(event)

    def show_focus(self):
        return self.hasFocus() and self._keyboard_focus


# ------------------------------------------------------------------ choices

class ChoiceBlock(KeyboardFocusMixin, QAbstractButton):
    """
    A selectable option (profile, mode, lighting profile). Every option in the
    app uses this one box. Unselected: etched outline. Selected: a raised plate
    with the cut corner and a red outline; that is the only selected marker.
    Hover and selection fade in rather than switching.
    """

    def __init__(self, title, description="", detail="", compact=False, swatches=None, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.title = title
        self.description = description
        self.detail = detail
        self.compact = compact
        self.swatches = swatches or []
        self.title_font = theme.display_font(11 if compact else 13)
        self.body_font = theme.font()
        self.small = theme.font(theme.BODY, theme.CAPTION_PT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        # title row, up to two lines of description, then the small detail line
        self.setFixedHeight(38 if compact else 48 + (40 if description else 0) + (24 if detail else 0))
        self.state = Tween(self, motion.STATE_MS, values=[0.0, 0.0])   # selected, hovered
        self.toggled.connect(lambda _on: self._animate())

    def _animate(self):
        hovered = self.isEnabled() and self.underMouse()
        self.state.set([1.0 if self.isChecked() else 0.0, 1.0 if hovered else 0.0])

    def sizeHint(self):
        return QSize(QFontMetricsF(self.title_font).horizontalAdvance(self.title) + 40 if self.compact else 240,
                     self.height())

    def enterEvent(self, event):
        super().enterEvent(event)
        self._animate()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._animate()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.EnabledChange:
            self._animate()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        selected, hovered = self.state.values()

        path = chamfer_path(r, theme.CHOICE_CHAMFER * selected)
        plate = QColor(theme.RAISED)
        plate.setAlphaF(selected)
        p.fillPath(path, plate)
        edge = mix(QColor(theme.ETCH), QColor(theme.DIM), hovered)
        if self.show_focus() and not self.isChecked():
            edge = QColor(theme.STEEL)
        p.setPen(QPen(mix(edge, QColor(theme.RED), selected), 1))
        p.drawPath(path)
        if self.show_focus() and self.isChecked():
            p.setPen(QPen(QColor(theme.WHITE), 1, Qt.DotLine))
            p.drawRect(r.adjusted(3, 3, -3, -3))

        if self.compact:
            p.setFont(self.title_font)
            text = mix(QColor(theme.STEEL), QColor(theme.WHITE), max(selected, hovered))
            p.setPen(text if self.isEnabled() else QColor(theme.DIM))
            p.drawText(r, Qt.AlignCenter, self.title)
            return

        pad = 18
        inner = r.adjusted(pad, 12, -pad, -12)
        p.setFont(self.title_font)
        p.setPen(QColor(theme.WHITE if self.isEnabled() else theme.DIM))
        p.drawText(QRectF(inner.left(), inner.top(), inner.width(), 24), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        if self.swatches:
            size, gap = 14, 3
            x = inner.right() - len(self.swatches) * (size + gap) + gap
            for i, color in enumerate(self.swatches):
                cell = QRectF(x + i * (size + gap), inner.top() + 5, size, size)
                p.fillRect(cell, QColor(color))
                p.setPen(QPen(QColor(theme.ETCH), 1))
                p.drawRect(cell)
        if self.description:
            p.setFont(self.body_font)
            p.setPen(QColor(theme.STEEL))
            p.drawText(QRectF(inner.left(), inner.top() + 28, inner.width(), 40),
                       Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, self.description)
        if self.detail:
            p.setFont(self.small)
            p.setPen(QColor(theme.DIM))
            p.drawText(QRectF(inner.left(), inner.bottom() - 16, inner.width(), 16),
                       Qt.AlignLeft | Qt.AlignBottom, self.detail)


# ------------------------------------------------------------------ navigation

class NavButton(KeyboardFocusMixin, QAbstractButton):
    """ Top-bar tab: Chakra Petch label. The red underline is NavIndicator, shared by all tabs. """

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.nav_font = theme.display_font(11.5)
        width = QFontMetricsF(self.nav_font).horizontalAdvance(text)
        self.setFixedSize(int(width) + 28, 56)
        self.hover = Tween(self, motion.STATE_MS, values=[0.0])
        self.toggled.connect(lambda _on: self.update())

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setFont(self.nav_font)
        lit = 1.0 if self.isChecked() else self.hover.value()
        p.setPen(mix(QColor(theme.STEEL), QColor(theme.WHITE), lit))
        p.drawText(r, Qt.AlignCenter, self.text())
        if self.show_focus():
            p.setPen(QPen(QColor(theme.STEEL), 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r.adjusted(4, 12, -4, -12))

    def enterEvent(self, event):
        self.hover.set([1.0])
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hover.set([0.0])
        super().leaveEvent(event)


class NavIndicator(QWidget):
    """ The slanted red underline under the current tab; slides when the tab changes. """

    HEIGHT = 3

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.anim = QPropertyAnimation(self, b"geometry", self)
        self.anim.setDuration(motion.SLIDE_MS)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)

    def move_under(self, button, animate=True):
        g = button.geometry()
        target = QRect(g.left() + 10, g.bottom() - self.HEIGHT + 1, g.width() - 20, self.HEIGHT)
        self.anim.stop()
        if animate and motion.ENABLED and self.isVisible() and self.width() > 0:
            self.anim.setStartValue(self.geometry())
            self.anim.setEndValue(target)
            self.anim.start()
        else:
            self.setGeometry(target)
        self.show()
        self.raise_()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        h = r.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.RED))
        p.drawPolygon(QPolygonF([QPointF(r.left() + h + 1, r.top()), QPointF(r.right(), r.top()),
                                 QPointF(r.right() - h - 1, r.bottom()), QPointF(r.left(), r.bottom())]))


class Mark(QWidget):
    """ The OpenOMEN mark (brand.py): cut-corner O opened by the red slash. """

    def __init__(self, size=26, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.scale(self.width() / brand.SIZE, self.height() / brand.SIZE)
        for points, color in ((brand.O_SHAPE, theme.WHITE), (brand.SLASH, theme.RED)):
            p.setBrush(QColor(color))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))


# ------------------------------------------------------------------ notice

class Notice(QFrame):
    """ A warning that shouldn't be skimmed past: amber edge, gunmetal ground, heading + body. """

    def __init__(self, title="", text="", parent=None):
        super().__init__(parent)
        self.setObjectName("Notice")
        self.setAttribute(Qt.WA_StyledBackground, True)
        col = QVBoxLayout(self)
        col.setContentsMargins(20, 14, 20, 16)
        col.setSpacing(4)
        self.title = label(title, "NoticeTitle", wrap=True)
        self.body = label(text, "NoticeBody", wrap=True)
        self.body.setTextFormat(Qt.RichText)
        col.addWidget(self.title)
        col.addWidget(self.body)

    def set_text(self, title, text):
        self.title.setText(title)
        self.body.setText(text)


# ------------------------------------------------------------------ status line

class StatusLine(QWidget):
    """ A row of readings separated by etched vertical hairlines. """

    def __init__(self, names, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(22)
        self.values = {}
        self.subs = {}
        for i, name in enumerate(names):
            if i:
                layout.addWidget(vline())
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(label(name, "Caption"))
            value = Numeral("–")
            sub = label("", "Steel")
            col.addWidget(value)
            col.addWidget(sub)
            layout.addLayout(col)
            self.values[name] = value
            self.subs[name] = sub
        layout.addStretch(1)

    def set(self, name, value, sub=""):
        self.values[name].setText(value)
        self.subs[name].setText(sub)


# ------------------------------------------------------------------ key/value

class KeyValueGrid(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(20)
        self.grid.setVerticalSpacing(8)
        self.grid.setColumnStretch(1, 1)

    def set_rows(self, rows):
        clear_layout(self.grid)
        for i, (key, value) in enumerate(rows):
            v = label(str(value), wrap=True)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.grid.addWidget(label(key, "Steel"), i, 0, Qt.AlignTop)
            self.grid.addWidget(v, i, 1)


# ------------------------------------------------------------------ keyboard

KEYCAP = "#0A0A0C"


class KeyboardPreview(QWidget):
    """
    Laptop keyboard split into the 4 lighting zones, left to right. Lit keys
    glow in their zone's color; colors and on/off fade rather than switch.
    Dimmed when the laptop has no lighting control (it's only a preview then).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colors = Tween(self, motion.STATE_MS * 2, values=[0.0] * 12)  # r, g, b per zone
        self.lit = Tween(self, motion.STATE_MS * 2, values=[0.0])
        self.available = True
        self.setFixedHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_state(self, colors, lit):
        rgb = []
        for c in colors:
            q = QColor(c)
            rgb += [q.red(), q.green(), q.blue()]
        self.colors.set(rgb)
        self.lit.set([1.0 if lit else 0.0])

    def set_available(self, available):
        if available != self.available:
            self.available = available
            self.update()

    def _keys(self, area, zone_colors):
        rows = [15, 14, 13, 12, 9]
        gap = 5
        row_h = (area.height() - gap * (len(rows) - 1)) / len(rows)
        zone_w = area.width() / 4
        for r, count in enumerate(rows):
            y = area.top() + r * (row_h + gap)
            widths = [1.0] * count
            if r == len(rows) - 1:
                widths[count // 2] = 5.0  # spacebar
            unit = (area.width() - gap * (count - 1)) / sum(widths)
            x = area.left()
            for w in widths:
                key_w = unit * w
                zone = max(0, min(3, int((x + key_w / 2 - area.left()) // zone_w)))
                yield QRectF(x, y, key_w, row_h), zone_colors[zone]
                x += key_w + gap

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.available:
            p.setOpacity(0.45)
        deck = QRectF(self.rect()).adjusted(0, 0, -1, -1)
        p.fillPath(chamfer_path(deck), QColor(theme.GUNMETAL))
        rgb = self.colors.values()
        zone_colors = [QColor(*(max(0, min(255, round(v))) for v in rgb[i * 3:i * 3 + 3])) for i in range(4)]
        lit = self.lit.value()
        keys = list(self._keys(deck.adjusted(20, 20, -20, -20), zone_colors))

        p.setPen(Qt.NoPen)
        if lit > 0:
            # soft light spilling around each key, drawn first so the keys sit on top
            for rect, color in keys:
                for spread, alpha in ((4, 14), (2, 26)):
                    glow = QColor(color)
                    glow.setAlpha(round(alpha * lit))
                    p.setBrush(glow)
                    p.drawRoundedRect(rect.adjusted(-spread, -spread, spread, spread), spread, spread)
        for rect, color in keys:
            p.setPen(Qt.NoPen)
            p.setBrush(mix(QColor(KEYCAP), color, 0.30 * lit))
            p.drawRoundedRect(rect, 2, 2)
            edge = QColor(color)
            edge.setAlpha(110)
            p.setPen(QPen(mix(QColor(theme.ETCH), edge, lit), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)
