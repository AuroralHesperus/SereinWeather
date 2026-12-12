"""Cairo scenes for the panel: sky, weather icon, daily and hourly charts."""

from __future__ import annotations

import math
import random
from datetime import date
from typing import Any

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import GLib, Gtk, Pango, PangoCairo  # noqa: E402

from weather_api import aqi_info, icon_kind, weather_info  # noqa: E402
from weather_icons import draw_compass_arrow, draw_weather_icon  # noqa: E402
from weather_theme import rgba  # noqa: E402

FONT = "Adwaita Sans, Source Han Sans CN"
TAU = math.pi * 2
RADIUS = 26


# ---------------------------------------------------------------------------
# Small drawing helpers
# ---------------------------------------------------------------------------


def _color(cr: cairo.Context, value: str, alpha: float | None = None) -> None:
    cr.set_source_rgba(*rgba(value, alpha))


def _text(
    cr: cairo.Context,
    value: Any,
    x: float,
    y: float,
    size: float,
    color: str,
    weight: Pango.Weight = Pango.Weight.NORMAL,
    align: str = "left",
    baseline: str = "top",
    alpha: float | None = None,
) -> tuple[int, int]:
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription()
    desc.set_family(FONT)
    desc.set_absolute_size(size * Pango.SCALE)
    desc.set_weight(weight)
    layout.set_font_description(desc)
    layout.set_text(str(value), -1)
    w, h = layout.get_pixel_size()
    if align == "center":
        x -= w / 2
    elif align == "right":
        x -= w
    if baseline == "middle":
        y -= h / 2
    elif baseline == "bottom":
        y -= h
    _color(cr, color, alpha)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, layout)
    return w, h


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


def _day_name(day: date, today: date | None) -> str:
    if today is not None and day == today:
        return "今天"
    if today is not None and (day - today).days == 1:
        return "明天"
    return "周" + "一二三四五六日"[day.weekday()]


def _smooth_path(cr: cairo.Context, points: list[tuple[float, float]]) -> None:
    if not points:
        return
    cr.move_to(*points[0])
    for i in range(1, len(points) - 1):
        x, y = points[i]
        nx, ny = points[i + 1]
        cr.curve_to(
            (x + nx) / 2 if i == 0 else x,
            y,
            x,
            y,
            (x + nx) / 2,
            (y + ny) / 2,
        )
    cr.line_to(*points[-1])


# ---------------------------------------------------------------------------
# Sky
# ---------------------------------------------------------------------------


class SkyView(Gtk.DrawingArea):
    def __init__(self) -> None:
        super().__init__()
        self.palette: dict[str, Any] = {}
        self.code = 0
        self.is_day = True
        self._timer: int | None = None
        self._animated = False
        self._paused = False
        self._clock = 0.0
        self._cache: cairo.ImageSurface | None = None
        self._cache_key: tuple[Any, ...] | None = None
        self._stars = self._make_stars()
        self._rain = self._make_rain(52)
        self._snow = self._make_snow(46)
        self.set_draw_func(self._draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    @staticmethod
    def _make_stars() -> list[tuple[float, float, float, float, float]]:
        rng = random.Random(21)
        return [
            (rng.random(), rng.random() * 0.52, rng.uniform(0.6, 1.5), rng.uniform(0.18, 0.8), rng.uniform(0, TAU))
            for _ in range(54)
        ]

    @staticmethod
    def _make_rain(count: int) -> list[tuple[float, float, float, float]]:
        rng = random.Random(7)
        return [
            (rng.random(), rng.random(), rng.uniform(0.10, 0.30), rng.uniform(9, 24)) for _ in range(count)
        ]

    @staticmethod
    def _make_snow(count: int) -> list[tuple[float, float, float, float, float]]:
        rng = random.Random(11)
        return [
            (rng.random(), rng.random(), rng.uniform(0.035, 0.075), rng.uniform(0.8, 2.2), rng.uniform(0, TAU))
            for _ in range(count)
        ]

    def set_weather(self, code: int, is_day: bool, palette: dict[str, Any]) -> None:
        self.code = int(code)
        self.is_day = bool(is_day)
        self.palette = palette
        _, kind = weather_info(code)
        self._animated = kind in (
            "rain", "heavy-rain", "drizzle", "showers", "snow", "thunder", "sleet",
        )
        self._cache = None
        if self._animated and self.get_mapped() and not self._paused:
            self._start_animation()
        elif not self._animated or self._paused:
            self._stop_animation()
        self.queue_draw()

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        if self._paused:
            self._stop_animation()
        elif self._animated and self.get_mapped():
            self._start_animation()

    def set_palette(self, palette: dict[str, Any]) -> None:
        self.palette = palette
        self._cache = None
        self.queue_draw()

    def _start_animation(self) -> None:
        if self._timer is None:
            self._clock = GLib.get_monotonic_time() / 1_000_000.0
            self._timer = GLib.timeout_add(60, self._tick)

    def _stop_animation(self) -> None:
        if self._timer is not None:
            GLib.source_remove(self._timer)
            self._timer = None

    def _on_map(self, *_args) -> None:
        if self._animated and not self._paused:
            self._start_animation()

    def _on_unmap(self, *_args) -> None:
        self._stop_animation()

    def _tick(self) -> bool:
        if self._paused or not self.get_mapped():
            return True
        self._clock = GLib.get_monotonic_time() / 1_000_000.0
        self.queue_draw()
        return True

    def _static_surface(self, w: float, h: float) -> cairo.ImageSurface:
        p = self.palette
        key = (int(round(w)), int(round(h)), p.get("name"), self.code, self.is_day)
        if self._cache is not None and self._cache_key == key:
            return self._cache

        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, int(round(w))), max(1, int(round(h))))
        cr = cairo.Context(surface)
        self._draw_background(cr, w, h, p)
        self._cache = surface
        self._cache_key = key
        return surface

    def _draw_background(self, cr: cairo.Context, w: float, h: float, p: dict[str, Any]) -> None:
        cr.save()
        _round_rect(cr, 0, 0, w, h, RADIUS)
        cr.clip()

        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgba(0.0, *rgba(p["sky_top"]))
        grad.add_color_stop_rgba(0.42, *rgba(p["sky_mid"]))
        grad.add_color_stop_rgba(0.78, *rgba(p["sky_bottom"]))
        grad.add_color_stop_rgba(1.0, *rgba(p["sky_horizon"]))
        cr.set_source(grad)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        _, kind = weather_info(self.code)

        if not self.is_day and kind in ("clear-night", "partly-cloudy-night"):
            for x, y, r, a, phase in self._stars:
                twinkle = 0.72 + 0.28 * math.sin(phase)
                cr.set_source_rgba(*rgba(p["star"], a * twinkle))
                cr.arc(x * w, y * h, r, 0, TAU)
                cr.fill()

        glow_alpha = 0.0
        if self.is_day and kind in ("clear", "mostly-clear", "partly-cloudy", "showers"):
            glow_alpha = 0.34
        elif not self.is_day and kind in ("clear-night", "partly-cloudy-night"):
            glow_alpha = 0.20
        if glow_alpha:
            gx, gy = w * 0.74, h * 0.16
            g = cairo.RadialGradient(gx, gy, 8, gx, gy, w * 0.62)
            g.add_color_stop_rgba(0.0, *rgba(p["glow"], glow_alpha))
            g.add_color_stop_rgba(0.45, *rgba(p["glow"], glow_alpha * 0.28))
            g.add_color_stop_rgba(1.0, *rgba(p["glow"], 0.0))
            cr.set_source(g)
            cr.rectangle(0, 0, w, h)
            cr.fill()

        self._draw_ridge(
            cr, w, h, 0.60,
            [
                (0.0, 0.585), (0.10, 0.545), (0.22, 0.60), (0.33, 0.52),
                (0.46, 0.605), (0.60, 0.545), (0.72, 0.60), (0.85, 0.535), (1.0, 0.58),
            ],
            p["mountain_far"],
            0.7,
        )
        self._draw_ridge(
            cr, w, h, 0.71,
            [
                (0.0, 0.70), (0.08, 0.64), (0.19, 0.72), (0.30, 0.63),
                (0.43, 0.72), (0.56, 0.64), (0.68, 0.725), (0.81, 0.65), (1.0, 0.70),
            ],
            p["mountain_mid"],
            0.85,
        )
        self._draw_ridge(
            cr, w, h, 0.82,
            [
                (0.0, 0.80), (0.12, 0.74), (0.26, 0.82), (0.38, 0.745),
                (0.52, 0.83), (0.66, 0.75), (0.78, 0.825), (0.90, 0.755), (1.0, 0.80),
            ],
            p["mountain_near"],
            1.0,
        )

        mist = cairo.LinearGradient(0, h * 0.50, 0, h * 0.76)
        mist.add_color_stop_rgba(0.0, *rgba(p["sky_horizon"], 0.0))
        mist.add_color_stop_rgba(0.55, *rgba(p["sky_horizon"], 0.16))
        mist.add_color_stop_rgba(1.0, *rgba(p["sky_horizon"], 0.0))
        cr.set_source(mist)
        cr.rectangle(0, h * 0.50, w, h * 0.26)
        cr.fill()

        shade = cairo.LinearGradient(0, 0, 0, h * 0.34)
        shade.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, 0.22)
        shade.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
        cr.set_source(shade)
        cr.rectangle(0, 0, w, h * 0.34)
        cr.fill()
        cr.restore()

    def _draw(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if not self.palette or width <= 0 or height <= 0:
            return
        p = self.palette
        w, h = float(width), float(height)

        surface = self._static_surface(w, h)
        cr.set_source_surface(surface, 0, 0)
        cr.paint()

        _, kind = weather_info(self.code)
        if kind in ("rain", "heavy-rain", "drizzle", "showers", "thunder", "sleet"):
            self._draw_rain(cr, w, h, p, kind)
        elif kind == "snow":
            self._draw_snow(cr, w, h, p)

        # glass rim
        _round_rect(cr, 0.6, 0.6, w - 1.2, h - 1.2, RADIUS - 0.5)
        cr.set_line_width(1.1)
        _color(cr, p["window_border"], 1.0)
        cr.stroke()

    def _draw_ridge(
        self,
        cr: cairo.Context,
        w: float,
        h: float,
        base: float,
        controls: list[tuple[float, float]],
        color: str,
        alpha: float,
    ) -> None:
        cr.move_to(0, h)
        cr.line_to(0, h * controls[0][1])
        points = [(x * w, y * h) for x, y in controls]
        for i in range(1, len(points) - 1):
            x, y = points[i]
            nx, ny = points[i + 1]
            px, py = points[i - 1]
            cr.curve_to(
                x - (nx - px) * 0.10,
                y,
                x + (nx - px) * 0.10,
                y + (ny - py) * 0.10,
                (x + nx) / 2,
                (y + ny) / 2,
            )
        cr.line_to(w, h * controls[-1][1])
        cr.line_to(w, h)
        cr.close_path()
        grad = cairo.LinearGradient(0, h * base, 0, h)
        grad.add_color_stop_rgba(0.0, *rgba(color, alpha))
        grad.add_color_stop_rgba(1.0, *rgba(color, alpha * 0.92))
        cr.set_source(grad)
        cr.fill()

    def _draw_rain(self, cr: cairo.Context, w: float, h: float, p: dict[str, Any], kind: str) -> None:
        count = 30 if kind == "drizzle" else 56
        for idx, (x, y, alpha, length) in enumerate(self._rain[:count]):
            yy = (y + self._clock * (0.16 + (idx % 5) * 0.025)) % 1.08 - 0.04
            py = yy * h
            _line(
                cr,
                x * w,
                py,
                x * w - 2.6,
                py + length,
                max(0.7, length * 0.055),
                p["rain"],
                alpha * 0.8,
            )

    def _draw_snow(self, cr: cairo.Context, w: float, h: float, p: dict[str, Any]) -> None:
        for idx, (x, y, speed, size, phase) in enumerate(self._snow):
            yy = (y + self._clock * speed) % 1.06 - 0.03
            xx = x + math.sin(self._clock * 0.7 + phase) * 0.012
            cr.set_source_rgba(*rgba(p["snow"], 0.55 if idx % 3 else 0.38))
            cr.arc(xx * w, yy * h, size, 0, TAU)
            cr.fill()

# ---------------------------------------------------------------------------
# Hero icon
# ---------------------------------------------------------------------------


class HeroIcon(Gtk.DrawingArea):
    def __init__(self, size: int = 82) -> None:
        super().__init__()
        self._size = size
        self.kind = "partly-cloudy"
        self.palette: dict[str, Any] = {}
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def set_data(self, kind: str, palette: dict[str, Any]) -> None:
        self.kind = kind
        self.palette = palette
        self.queue_draw()

    def _draw(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if not self.palette:
            return
        draw_weather_icon(cr, self.kind, 0, 0, min(width, height), self.palette)


# ---------------------------------------------------------------------------
# Daily forecast canvas
# ---------------------------------------------------------------------------


class DailyCanvas(Gtk.DrawingArea):
    def __init__(self) -> None:
        super().__init__()
        self.days: list[Any] = []
        self.mode = "weather"
        self.palette: dict[str, Any] = {}
        self.today: date | None = None
        self.set_size_request(-1, 174)
        self.set_draw_func(self._draw)

    def set_days(self, days: list[Any], today: date | None, palette: dict[str, Any], mode: str) -> None:
        self.days = days
        self.today = today
        self.palette = palette
        self.mode = mode
        self.queue_draw()

    def set_palette(self, palette: dict[str, Any]) -> None:
        self.palette = palette
        self.queue_draw()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.queue_draw()

    def _draw(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if not self.palette or not self.days:
            return
        p = self.palette
        n = min(len(self.days), 7)
        if n == 0:
            return
        days = self.days[:n]
        colw = width / n

        for i, day in enumerate(days):
            x = i * colw
            cx = x + colw / 2
            if self.today is not None and day.day == self.today:
                _round_rect(cr, x + 1.0, 2.0, colw - 2.0, height - 8.0, 12)
                _color(cr, p["accent_soft"])
                cr.fill()

            _text(cr, _day_name(day.day, self.today), cx, 7, 13, p["text"], Pango.Weight.MEDIUM, "center")
            _text(cr, f"{day.day.month}/{day.day.day}", cx, 25, 10, p["text_faint"], align="center")

            if self.mode == "weather":
                self._draw_weather_column(cr, day, cx, p)
            elif self.mode == "air":
                self._draw_air_column(cr, day, cx, p)
            else:
                self._draw_wind_column(cr, day, cx, p, colw)

        if self.mode == "weather":
            self._draw_temp_chart(cr, days, colw, p)
        elif self.mode == "air":
            self._draw_air_chart(cr, days, colw, p)
        else:
            self._draw_wind_chart(cr, days, colw, p)

    # -- columns -----------------------------------------------------------

    def _draw_weather_column(self, cr: cairo.Context, day: Any, cx: float, p: dict[str, Any]) -> None:
        draw_weather_icon(cr, icon_kind(day.code, True), cx - 15, 38, 30, p)
        _text(cr, f"{day.tmax}°", cx, 76, 17, p["text"], align="center")
        _text(cr, f"{day.precip_prob}%", cx, 133, 9.5, p["precip_text"] if day.precip_prob else p["text_faint"], align="center")
        _text(cr, f"{day.tmin}°", cx, 147, 11, p["text_faint"], align="center")

    def _draw_air_column(self, cr: cairo.Context, day: Any, cx: float, p: dict[str, Any]) -> None:
        label, color = aqi_info(day.aqi)
        if day.aqi is None:
            _text(cr, "—", cx, 52, 21, p["text_faint"], Pango.Weight.MEDIUM, "center")
            return
        _text(cr, day.aqi, cx, 50, 22, color, Pango.Weight.SEMIBOLD, "center")
        _text(cr, label, cx, 79, 9.2, color, align="center")

    def _draw_wind_column(self, cr: cairo.Context, day: Any, cx: float, p: dict[str, Any], colw: float) -> None:
        draw_compass_arrow(cr, cx, 52, 13, day.wind_dir, p)
        _text(cr, f"{day.wind_max:.0f}", cx, 72, 16, p["text"], align="center")
        _text(cr, f"{weather_info(day.code)[0]}", cx, 93, 9.2, p["text_faint"], align="center")
        _text(cr, wind_dir_short(day.wind_dir), cx, 106, 9.2, p["text_dim"], align="center")

    # -- charts ------------------------------------------------------------

    def _draw_temp_chart(self, cr: cairo.Context, days: list[Any], colw: float, p: dict[str, Any]) -> None:
        top, bottom = 100.0, 132.0
        highs = [d.tmax for d in days]
        lows = [d.tmin for d in days]
        lo = min(lows) - 1.0
        hi = max(highs) + 1.0
        span = max(1.0, hi - lo)
        n = len(days)

        for i in range(1, n):
            _line(cr, i * colw, top - 5, i * colw, bottom + 2, 0.8, p["grid"], 0.75)

        def y_of(value: float) -> float:
            return bottom - (value - lo) / span * (bottom - top)

        high_pts = [(i * colw + colw / 2, y_of(v)) for i, v in enumerate(highs)]
        low_pts = [(i * colw + colw / 2, y_of(v)) for i, v in enumerate(lows)]

        cr.new_path()
        _smooth_path(cr, high_pts)
        for x, y in reversed(low_pts):
            cr.line_to(x, y)
        cr.close_path()
        band = cairo.LinearGradient(0, top, 0, bottom)
        band.add_color_stop_rgba(0.0, *rgba(p["band_top"]))
        band.add_color_stop_rgba(1.0, *rgba(p["band_bottom"]))
        cr.set_source(band)
        cr.fill()

        cr.new_path()
        _smooth_path(cr, high_pts)
        _color(cr, p["high_line"])
        cr.set_line_width(1.8)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

        cr.new_path()
        _smooth_path(cr, low_pts)
        _color(cr, p["low_line"])
        cr.set_line_width(1.5)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

        for x, y in high_pts:
            cr.set_source_rgba(*rgba(p["high_line"]))
            cr.arc(x, y, 2.1, 0, TAU)
            cr.fill()
        for x, y in low_pts:
            cr.set_source_rgba(*rgba(p["low_line"]))
            cr.arc(x, y, 1.8, 0, TAU)
            cr.fill()

    def _draw_air_chart(self, cr: cairo.Context, days: list[Any], colw: float, p: dict[str, Any]) -> None:
        top, bottom = 98.0, 156.0
        bw = min(16.0, colw * 0.32)
        max_aqi = 300.0
        for i, day in enumerate(days):
            cx = i * colw + colw / 2
            _round_rect(cr, cx - bw / 2, top, bw, bottom - top, bw / 2)
            _color(cr, p["chip"], 0.8)
            cr.fill()
            if day.aqi is None:
                continue
            fraction = max(0.04, min(1.0, day.aqi / max_aqi))
            fill_h = (bottom - top) * fraction
            _, color = aqi_info(day.aqi)
            grad = cairo.LinearGradient(0, bottom - fill_h, 0, bottom)
            grad.add_color_stop_rgba(0.0, *rgba(color, 0.95))
            grad.add_color_stop_rgba(1.0, *rgba(color, 0.45))
            cr.set_source(grad)
            _round_rect(cr, cx - bw / 2, bottom - fill_h, bw, fill_h, bw / 2)
            cr.fill()
            _text(cr, day.aqi, cx, bottom - fill_h - 14, 9.5, color, Pango.Weight.MEDIUM, "center")

    def _draw_wind_chart(self, cr: cairo.Context, days: list[Any], colw: float, p: dict[str, Any]) -> None:
        top, bottom = 120.0, 158.0
        bw = min(18.0, colw * 0.34)
        max_wind = max([d.wind_max for d in days] + [10.0])
        for i, day in enumerate(days):
            cx = i * colw + colw / 2
            _round_rect(cr, cx - bw / 2, top, bw, bottom - top, bw / 2)
            _color(cr, p["chip"], 0.8)
            cr.fill()
            fraction = max(0.03, min(1.0, day.wind_max / max_wind))
            fill_h = (bottom - top) * fraction
            _round_rect(cr, cx - bw / 2, bottom - fill_h, bw, fill_h, bw / 2)
            _color(cr, p["accent"], 0.7)
            cr.fill()


def wind_dir_short(degrees: float) -> str:
    names = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]
    return names[int((float(degrees or 0) % 360) / 45.0 + 0.5) % 8]


# ---------------------------------------------------------------------------
# Hourly forecast canvas
# ---------------------------------------------------------------------------


class HourlyCanvas(Gtk.DrawingArea):
    COL = 50.0

    def __init__(self) -> None:
        super().__init__()
        self.hours: list[Any] = []
        self.mode = "weather"
        self.palette: dict[str, Any] = {}
        self.today: date | None = None
        self.set_size_request(int(self.COL * 24), 158)
        self.set_draw_func(self._draw)
        self.set_hexpand(False)

    def set_hours(self, hours: list[Any], today: date | None, palette: dict[str, Any], mode: str) -> None:
        self.hours = hours
        self.today = today
        self.palette = palette
        self.mode = mode
        self.set_size_request(int(self.COL * max(1, len(hours))), 158)
        self.queue_draw()

    def set_palette(self, palette: dict[str, Any]) -> None:
        self.palette = palette
        self.queue_draw()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.queue_draw()

    def _draw(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if not self.palette or not self.hours:
            return
        p = self.palette
        colw = self.COL
        n = len(self.hours)

        for i, hour in enumerate(self.hours):
            cx = i * colw + colw / 2
            label = "现在" if i == 0 else hour.time.strftime("%H:%M")
            _text(cr, label, cx, 5, 10.2, p["text_dim"], align="center")
            draw_weather_icon(cr, icon_kind(hour.code, hour.is_day), cx - 12, 23, 24, p)
            if self.mode == "weather":
                color = p["precip_text"] if hour.precip_prob >= 20 else p["text_faint"]
                _text(cr, f"{hour.precip_prob}%", cx, 55, 9.2, color, align="center")
            elif self.mode == "air":
                _text(cr, "AQI", cx, 55, 9.2, p["text_faint"], align="center")
            else:
                _text(cr, f"{hour.wind_speed:.0f} km/h", cx, 55, 9.2, p["text_faint"], align="center")

        if self.mode == "weather":
            self._draw_temp_curve(cr, colw, p)
        elif self.mode == "air":
            self._draw_air_bars(cr, colw, p)
        else:
            self._draw_wind_curve(cr, colw, p)

    def _draw_temp_curve(self, cr: cairo.Context, colw: float, p: dict[str, Any]) -> None:
        top, bottom = 80.0, 122.0
        temps = [h.temp for h in self.hours]
        lo = min(temps) - 1.0
        hi = max(temps) + 1.0
        span = max(1.0, hi - lo)

        def y_of(value: float) -> float:
            return bottom - (value - lo) / span * (bottom - top)

        # precipitation probability bars behind the curve
        for i, hour in enumerate(self.hours):
            if hour.precip_prob <= 0:
                continue
            bh = (bottom - top) * (hour.precip_prob / 100.0) * 0.72
            cx = i * colw + colw / 2
            _round_rect(cr, cx - 9, bottom - bh, 18, bh, 4.5)
            _color(cr, p["precip_bar"])
            cr.fill()

        points = [(i * colw + colw / 2, y_of(h.temp)) for i, h in enumerate(self.hours)]

        cr.new_path()
        cr.move_to(points[0][0], bottom)
        for x, y in points:
            cr.line_to(x, y)
        cr.line_to(points[-1][0], bottom)
        cr.close_path()
        grad = cairo.LinearGradient(0, top, 0, bottom)
        grad.add_color_stop_rgba(0.0, *rgba(p["band_top"]))
        grad.add_color_stop_rgba(1.0, *rgba(p["band_bottom"]))
        cr.set_source(grad)
        cr.fill()

        cr.new_path()
        _smooth_path(cr, points)
        _color(cr, p["high_line"])
        cr.set_line_width(2.0)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

        for (x, y), hour in zip(points, self.hours):
            cr.set_source_rgba(*rgba(p["high_line"]))
            cr.arc(x, y, 2.2, 0, TAU)
            cr.fill()
            label_y = max(64.0, y - 15)
            _text(cr, f"{hour.temp}°", x, label_y, 10.5, p["text"], Pango.Weight.MEDIUM, "center")

    def _draw_air_bars(self, cr: cairo.Context, colw: float, p: dict[str, Any]) -> None:
        top, bottom = 76.0, 140.0
        bw = 22.0
        for i, hour in enumerate(self.hours):
            cx = i * colw + colw / 2
            _round_rect(cr, cx - bw / 2, top, bw, bottom - top, 5)
            _color(cr, p["chip"], 0.75)
            cr.fill()
            if hour.aqi is None:
                continue
            fraction = max(0.05, min(1.0, hour.aqi / 300.0))
            fill_h = (bottom - top) * fraction
            _, color = aqi_info(hour.aqi)
            grad = cairo.LinearGradient(0, bottom - fill_h, 0, bottom)
            grad.add_color_stop_rgba(0.0, *rgba(color, 0.95))
            grad.add_color_stop_rgba(1.0, *rgba(color, 0.42))
            cr.set_source(grad)
            _round_rect(cr, cx - bw / 2, bottom - fill_h, bw, fill_h, 5)
            cr.fill()
            _text(cr, hour.aqi, cx, 146, 9.5, color, Pango.Weight.MEDIUM, "center")

    def _draw_wind_curve(self, cr: cairo.Context, colw: float, p: dict[str, Any]) -> None:
        top, bottom = 78.0, 122.0
        speeds = [h.wind_speed for h in self.hours]
        lo = 0.0
        hi = max(speeds + [5.0]) * 1.1

        def y_of(value: float) -> float:
            return bottom - (value - lo) / max(1.0, hi - lo) * (bottom - top)

        points = [(i * colw + colw / 2, y_of(h.wind_speed)) for i, h in enumerate(self.hours)]
        cr.new_path()
        cr.move_to(points[0][0], bottom)
        for x, y in points:
            cr.line_to(x, y)
        cr.line_to(points[-1][0], bottom)
        cr.close_path()
        grad = cairo.LinearGradient(0, top, 0, bottom)
        grad.add_color_stop_rgba(0.0, *rgba(p["accent_soft"]))
        grad.add_color_stop_rgba(1.0, *rgba(p["accent"], 0.0))
        cr.set_source(grad)
        cr.fill()

        cr.new_path()
        _smooth_path(cr, points)
        _color(cr, p["accent"])
        cr.set_line_width(1.8)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.stroke()
        for (x, y), hour in zip(points, self.hours):
            cr.set_source_rgba(*rgba(p["accent"]))
            cr.arc(x, y, 2.1, 0, TAU)
            cr.fill()
            _text(cr, f"{hour.wind_speed:.0f}", x, max(64.0, y - 14), 10.0, p["text_dim"], align="center")
            draw_compass_arrow(cr, x, 138, 6.5, hour.wind_dir, p, with_disc=False, alpha=0.8)
