"""
Motion for the GUI: short ease-out transitions, never decoration.

Readings glide to their new value, the nav underline slides to the chosen
tab, choices fade into their selected look and pages fade in. Everything
finishes within half a second. Set OPENOMEN_REDUCE_MOTION=1 to
turn it all off.
"""

import os

from PySide6.QtCore import QEasingCurve, QObject, QVariantAnimation
from PySide6.QtGui import QColor

ENABLED = os.environ.get("OPENOMEN_REDUCE_MOTION", "") not in ("1", "true", "yes")

READING_MS = 450   # bars and numbers following a new poll
STATE_MS = 160     # hover and selection changes
SLIDE_MS = 220     # nav underline
PAGE_MS = 180      # page fade-in


class Tween(QObject):
    """
    A list of numbers that eases from where it is now to a new target. The
    owner reads values() while painting; every step calls the owner's
    update(). None is allowed and switches over at once (no reading yet).
    """

    def __init__(self, owner, duration=READING_MS, values=()):
        super().__init__(owner)
        self.owner = owner
        self._from = list(values)
        self._to = list(values)
        self._t = 1.0
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setDuration(duration)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self._step)

    def _step(self, t):
        self._t = float(t)
        self.owner.update()

    def values(self):
        t = self._t
        return [b if a is None or b is None else a + (b - a) * t for a, b in zip(self._from, self._to)]

    def value(self, index=0):
        values = self.values()
        return values[index] if index < len(values) else None

    def target(self):
        return list(self._to)

    def set(self, values, animate=True):
        values = list(values)
        if values == self._to:
            return
        current = self.values()
        self.anim.stop()
        if not (ENABLED and animate) or len(current) != len(values):
            self._from = self._to = values
            self._t = 1.0
            self.owner.update()
            return
        self._from, self._to, self._t = current, values, 0.0
        self.anim.start()


def mix(a, b, t):
    """ Blend two QColors; t = 0 gives a, 1 gives b. """
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t), round(a.alpha() + (b.alpha() - a.alpha()) * t))
