"""
The OpenOMEN mark, as plain geometry.

A cut-corner "O" whose top wall is opened by the red slash: the slash is the
slanted bar from the top bar, the cuts are the chamfer from the instrument
panels, and together they read as a power symbol. Everything is in a 256-unit
square; the app paints it with QPainter (widgets.Mark) and branding/build.py
writes the SVG/PNG assets from the same points, so the two never drift.
"""

import math

SIZE = 256

_LO, _HI = 24, 232   # outer edges of the O
_WALL = 40           # wall thickness
_CUT = 72            # chamfer on the top-left and bottom-right corners
_SLANT = 1 / 3       # slash leans 1 unit right per 3 up, like the top bar mark
_SLASH_X = 160       # slash's left edge where it meets y = 0
_SLASH_W = 40
_SLASH_Y = (0, 104)  # slash runs from above the O to inside it
_GAP = 11            # clear space between slash and O
_SHIFT = 12          # moves the whole mark down so it sits centered in SIZE


def _edge_x(x_at_0, y):
    return x_at_0 - _SLANT * y


def _o_points():
    lo, hi, wall, cut = _LO, _HI, _WALL, _CUT
    inner_lo, inner_hi = lo + wall, hi - wall
    inner_cut = cut - wall * (2 - math.sqrt(2))   # same 45-degree cut, offset inward
    left = _SLASH_X - _GAP                        # gap edges, at y = 0
    right = _SLASH_X + _SLASH_W + _GAP
    return [
        # outer edge, clockwise from the gap's right side
        (_edge_x(right, lo), lo), (hi, lo), (hi, hi - cut), (hi - cut, hi),
        (lo, hi), (lo, lo + cut), (lo + cut, lo), (_edge_x(left, lo), lo),
        # back through the gap, then the inner edge counter-clockwise
        (_edge_x(left, inner_lo), inner_lo), (inner_lo + inner_cut, inner_lo),
        (inner_lo, inner_lo + inner_cut), (inner_lo, inner_hi),
        (inner_hi - inner_cut, inner_hi), (inner_hi, inner_hi - inner_cut),
        (inner_hi, inner_lo), (_edge_x(right, inner_lo), inner_lo),
    ]


def _slash_points():
    top, bottom = _SLASH_Y
    x0, x1 = _SLASH_X, _SLASH_X + _SLASH_W
    return [(_edge_x(x0, top), top), (_edge_x(x1, top), top),
            (_edge_x(x1, bottom), bottom), (_edge_x(x0, bottom), bottom)]


def _shifted(points):
    return [(round(x, 2), round(y + _SHIFT, 2)) for x, y in points]


# The two shapes of the mark, as (x, y) points in a SIZE x SIZE square.
O_SHAPE = _shifted(_o_points())
SLASH = _shifted(_slash_points())
