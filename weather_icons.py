"""Cairo weather icons, drawn from scratch so the panel needs no assets."""

from __future__ import annotations

import math
from typing import Any

import cairo

from weather_theme import rgba

TAU = math.pi * 2


def _color(cr: cairo.Context, value: str, alpha: float | None = None) -> None:
    r, g, b, a = rgba(value)
    cr.set_source_rgba(r, g, b, a * alpha)


def _round_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, abs(w) / 2, abs(h) / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


def _line(cr: cairo.Context, x1: float, y1: float, x2: float, y2: float, width: float, color: str, alpha: float = 1.0) -> None:
    cr.set_line_width(width)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    _color(cr, color, alpha)
    cr.move_to(x1, y1)
    cr.line_to(x2, y2)
    cr.stroke()


def _glow(cr: cairo.Context, cx: float, cy: float, radius: float, color: str, alpha: float) -> None:
    grad = cairo.RadialGradient(cx, cy, radius * 0.1, cx, cy, radius)
    grad.add_color_stop_rgba(0.0, *rgba(color, alpha))
    grad.add_color_stop_rgba(0.55, *rgba(color, alpha * 0.35))
    grad.add_color_stop_rgba(1.0, *rgba(color, 0.0))
    cr.set_source(grad)
    cr.arc(cx, cy, radius, 0, TAU)
    cr.fill()


def _sun(cr: cairo.Context, cx: float, cy: float, radius: float, p: dict[str, Any], rays: bool = True) -> None:
    _glow(cr, cx, cy, radius * 2.1, p["sun"], 0.34)
    if rays:
        for i in range(8):
            ang = i * TAU / 8 + math.pi / 8
            r0, r1 = radius * 1.36, radius * 1.92
            _line(
                cr,
                cx + math.cos(ang) * r0,
                cy + math.sin(ang) * r0,
                cx + math.cos(ang) * r1,
                cy + math.sin(ang) * r1,
                max(2.2, radius * 0.17),
                p["sun"],
                0.92,
            )
    grad = cairo.RadialGradient(cx - radius * 0.25, cy - radius * 0.3, radius * 0.1, cx, cy, radius)
    grad.add_color_stop_rgba(0.0, *rgba(p["sun_core"]))
    grad.add_color_stop_rgba(0.55, *rgba(p["sun"]))
    grad.add_color_stop_rgba(1.0, *rgba(p["sun"], 0.92))
    cr.set_source(grad)
    cr.arc(cx, cy, radius, 0, TAU)
    cr.fill()


def _moon(cr: cairo.Context, cx: float, cy: float, radius: float, p: dict[str, Any]) -> None:
    _glow(cr, cx, cy, radius * 2.4, p["moon"], 0.26)
    grad = cairo.LinearGradient(cx - radius, cy - radius, cx + radius, cy + radius)
    grad.add_color_stop_rgba(0.0, *rgba(p["moon"]))
    grad.add_color_stop_rgba(1.0, *rgba(p["sun"], 0.92))
    cr.set_source(grad)
    cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    cr.arc(cx, cy, radius, 0, TAU)
    cr.new_sub_path()
    cr.arc(cx + radius * 0.52, cy - radius * 0.34, radius * 0.92, 0, TAU)
    cr.fill()
    cr.set_fill_rule(cairo.FILL_RULE_WINDING)
    # two small companion stars
    for sx, sy, sr in (
        (cx + radius * 0.82, cy - radius * 0.9, radius * 0.09),
        (cx + radius * 1.05, cy + radius * 0.05, radius * 0.055),
    ):
        cr.set_source_rgba(*rgba(p["moon"], 0.75))
        cr.arc(sx, sy, sr, 0, TAU)
        cr.fill()


def _cloud(cr: cairo.Context, cx: float, cy: float, width: float, p: dict[str, Any], alpha: float = 1.0, shadow: bool = True) -> None:
    """Draw a soft cumulus cloud whose base bottom sits at cy + h/2."""
    s = width / 62.0
    height = 36 * s
    cr.save()
    cr.translate(cx, cy - height * 0.5)
    cr.scale(s, s)

    if shadow:
        cr.save()
        cr.translate(0, 4.5)
        cr.set_source_rgba(*rgba(p["cloud_shade"], 0.45 * alpha))
        _cloud_path(cr)
        cr.fill()
        cr.restore()

    # Outline first, fill second: the opaque cloud body covers the internal
    # circle/rectangle seams, leaving a clean silhouette stroke.
    if alpha >= 0.99:
        cr.set_line_width(2.4)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_source_rgba(*rgba(p["cloud_shade"], 0.55 * alpha))
        _cloud_path(cr)
        cr.stroke()

    grad = cairo.LinearGradient(0, -20, 0, 15)
    grad.add_color_stop_rgba(0.0, *rgba(p["cloud_light"], alpha))
    grad.add_color_stop_rgba(0.62, *rgba(p["cloud_mid"], alpha))
    grad.add_color_stop_rgba(1.0, *rgba(p["cloud_shade"], alpha))
    cr.set_source(grad)
    _cloud_path(cr)
    cr.fill()
    cr.restore()


def _cloud_path(cr: cairo.Context) -> None:
    # local coordinates: base 62 wide, bottom at y=14, top around y=-22
    _round_rect(cr, -31, 1, 62, 13, 6.5)
    cr.new_sub_path()
    cr.arc(-16, 2, 12.5, 0, TAU)
    cr.new_sub_path()
    cr.arc(2, -7, 17.5, 0, TAU)
    cr.new_sub_path()
    cr.arc(19, 3, 11.0, 0, TAU)


def _rain(cr: cairo.Context, pairs: list[tuple[float, float]], p: dict[str, Any], length: float = 14, width: float = 3.4, slant: float = 2.4) -> None:
    for x, y in pairs:
        _line(cr, x, y, x - slant, y + length, width, p["rain"], 0.95)


def _drops(cr: cairo.Context, points: list[tuple[float, float]], p: dict[str, Any], radius: float = 2.6) -> None:
    for x, y in points:
        cr.set_source_rgba(*rgba(p["rain"], 0.95))
        cr.arc(x, y, radius, 0, TAU)
        cr.fill()


def _flake(cr: cairo.Context, x: float, y: float, size: float, p: dict[str, Any], alpha: float = 0.95) -> None:
    for i in range(3):
        ang = i * math.pi / 3
        dx, dy = math.cos(ang) * size, math.sin(ang) * size
        _line(cr, x - dx, y - dy, x + dx, y + dy, max(1.2, size * 0.24), p["snow"], alpha)


def _flakes(cr: cairo.Context, points: list[tuple[float, float]], p: dict[str, Any], size: float = 3.4) -> None:
    for x, y in points:
        _flake(cr, x, y, size, p)


def _bolt(cr: cairo.Context, p: dict[str, Any]) -> None:
    path = [
        (55, 55),
        (42, 78),
        (52, 78),
        (46, 96),
        (66, 70),
        (55, 70),
    ]
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_source_rgba(*rgba(p["thunder"], 0.22))
    cr.set_line_width(7)
    cr.move_to(*path[0])
    for pt in path[1:]:
        cr.line_to(*pt)
    cr.close_path()
    cr.stroke()
    grad = cairo.LinearGradient(45, 55, 62, 96)
    grad.add_color_stop_rgba(0.0, *rgba(p["sun_core"]))
    grad.add_color_stop_rgba(1.0, *rgba(p["thunder"]))
    cr.set_source(grad)
    cr.move_to(*path[0])
    for pt in path[1:]:
        cr.line_to(*pt)
    cr.close_path()
    cr.fill()


def draw_weather_icon(
    cr: cairo.Context,
    kind: str,
    x: float,
    y: float,
    size: float,
    p: dict[str, Any],
    alpha: float = 1.0,
) -> None:
    """Draw a weather ``kind`` inside a ``size`` x ``size`` box at (x, y)."""
    cr.save()
    cr.translate(x, y)
    cr.scale(size / 100.0, size / 100.0)

    if kind in ("clear",):
        _sun(cr, 50, 50, 20, p)
    elif kind == "clear-night":
        _moon(cr, 48, 48, 24, p)
    elif kind == "mostly-clear":
        _sun(cr, 39, 39, 14.5, p)
        _cloud(cr, 56, 61, 58, p, alpha)
    elif kind == "partly-cloudy":
        _sun(cr, 36, 34, 13, p)
        _cloud(cr, 56, 62, 62, p, alpha)
    elif kind == "partly-cloudy-night":
        _moon(cr, 34, 34, 15, p)
        _cloud(cr, 56, 62, 62, p, alpha)
    elif kind == "overcast":
        _cloud(cr, 43, 50, 48, p, alpha * 0.68, shadow=False)
        _cloud(cr, 57, 65, 58, p, alpha)
    elif kind == "fog":
        _cloud(cr, 52, 46, 56, p, alpha, shadow=False)
        for i, (w, yy) in enumerate(((50, 70), (36, 80), (44, 90))):
            cr.set_line_width(3.2)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            _color(cr, p["cloud_shade"], 0.85 - i * 0.15)
            cr.move_to(50 - w / 2, yy)
            cr.line_to(50 + w / 2, yy)
            cr.stroke()
    elif kind == "drizzle":
        _cloud(cr, 52, 48, 58, p, alpha)
        _drops(cr, [(38, 73), (52, 78), (66, 73)], p, 2.4)
    elif kind in ("rain", "showers"):
        _cloud(cr, 52, 46, 58, p, alpha)
        if kind == "showers":
            _sun(cr, 79, 26, 8.5, p)
        _rain(cr, [(38, 68), (52, 71), (66, 68)], p, 16, 3.6)
    elif kind == "heavy-rain":
        _cloud(cr, 52, 44, 58, p, alpha)
        _rain(cr, [(35, 66), (47, 69), (59, 66), (71, 69)], p, 20, 4.0, 3.4)
    elif kind == "snow":
        _cloud(cr, 52, 46, 58, p, alpha)
        _flakes(cr, [(37, 76), (52, 82), (67, 76)], p, 3.8)
    elif kind == "sleet":
        _cloud(cr, 52, 46, 58, p, alpha)
        _rain(cr, [(38, 70), (64, 70)], p, 12, 3.2)
        for x, y in ((51, 82), (61, 86)):
            _flake(cr, x, y, 3.6, p)
    elif kind == "thunder":
        _cloud(cr, 52, 44, 58, p, alpha)
        _bolt(cr, p)
    else:
        _cloud(cr, 52, 56, 60, p, alpha)

    cr.restore()


def draw_compass_arrow(
    cr: cairo.Context,
    cx: float,
    cy: float,
    size: float,
    degrees: float,
    p: dict[str, Any],
    color: str | None = None,
    alpha: float = 1.0,
    with_disc: bool = True,
) -> None:
    """A small wind arrow. ``degrees`` is the meteorological (from) direction."""
    color = color or p["accent"]
    if with_disc:
        cr.set_source_rgba(*rgba(p["chip"], 0.9))
        cr.arc(cx, cy, size, 0, TAU)
        cr.fill()
    cr.save()
    cr.translate(cx, cy)
    cr.rotate(math.radians((degrees or 0) + 180.0))
    r = size * 0.62
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_line_width(max(1.5, size * 0.10))
    cr.set_source_rgba(*rgba(color, alpha))
    cr.move_to(0, r * 0.85)
    cr.line_to(0, -r * 0.35)
    cr.stroke()
    cr.set_source_rgba(*rgba(color, alpha))
    cr.move_to(0, -r * 1.0)
    cr.line_to(-r * 0.42, -r * 0.28)
    cr.line_to(r * 0.42, -r * 0.28)
    cr.close_path()
    cr.fill()
    cr.restore()


def draw_drop(cr: cairo.Context, x: float, y: float, size: float, color: str, alpha: float = 1.0) -> None:
    cr.save()
    cr.translate(x, y)
    cr.move_to(0, -size)
    cr.curve_to(size * 0.85, size * 0.15, size * 0.62, size, 0, size)
    cr.curve_to(-size * 0.62, size, -size * 0.85, size * 0.15, 0, -size)
    cr.close_path()
    cr.set_source_rgba(*rgba(color, alpha))
    cr.fill()
    cr.restore()
