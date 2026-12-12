"""Palettes and GTK CSS for the weather panel.

Two hand-tuned themes live here: the deep-blue glass look and the warm
ivory look from the reference shots.  Everything else in the app only asks
for a ``Palette`` dict, so switching themes is a single CSS reload plus a
redraw of the cairo canvases.
"""

from __future__ import annotations

import re
from string import Template
from typing import Any

DARK: dict[str, Any] = {
    "name": "dark",
    "sky_top": "#1d2634",
    "sky_mid": "#34465a",
    "sky_bottom": "#71889a",
    "sky_horizon": "#93a4ac",
    "mountain_far": "#465c70",
    "mountain_mid": "#33475a",
    "mountain_near": "#222f3e",
    "star": "#dfe9ff",
    "glow": "#ffd78a",
    "cloud_light": "#f3f8ff",
    "cloud_mid": "#d7e3ef",
    "cloud_shade": "#a9bccd",
    "hero": "#f8fbff",
    "hero_dim": "rgba(238,246,255,0.66)",
    "hero_faint": "rgba(238,246,255,0.42)",
    "card": "rgba(20,30,43,0.90)",
    "card_border": "rgba(255,255,255,0.07)",
    "text": "#eef4fb",
    "text_dim": "rgba(230,239,248,0.62)",
    "text_faint": "rgba(230,239,248,0.40)",
    "chip": "rgba(255,255,255,0.075)",
    "chip_hover": "rgba(255,255,255,0.13)",
    "chip_text": "rgba(235,243,252,0.66)",
    "chip_active": "rgba(214,223,255,0.95)",
    "chip_active_text": "#1b2431",
    "accent": "#bccaff",
    "accent_soft": "rgba(188,202,255,0.12)",
    "high_line": "#c7b4f6",
    "low_line": "#8fa9cc",
    "band_top": "rgba(199,180,246,0.24)",
    "band_bottom": "rgba(143,169,204,0.015)",
    "grid": "rgba(255,255,255,0.07)",
    "precip_bar": "rgba(127,200,240,0.20)",
    "precip_text": "#8fd3f4",
    "popover": "#18222f",
    "popover_border": "rgba(255,255,255,0.10)",
    "input": "rgba(255,255,255,0.07)",
    "input_text": "#eef4fb",
    "map_dot": "#bccaff",
    "rain": "#9bd7f6",
    "snow": "#eaf5ff",
    "sun": "#ffd574",
    "sun_core": "#fff3c4",
    "moon": "#f4e6c2",
    "thunder": "#ffd166",
    "window_border": "rgba(255,255,255,0.12)",
}

LIGHT: dict[str, Any] = {
    "name": "light",
    "sky_top": "#91a6a7",
    "sky_mid": "#b8c7c6",
    "sky_bottom": "#e4eae4",
    "sky_horizon": "#f4f0e8",
    "mountain_far": "#c2d0cf",
    "mountain_mid": "#aabbb9",
    "mountain_near": "#93a7a4",
    "star": "#ffffff",
    "glow": "#fff3cf",
    "cloud_light": "#e9f1f2",
    "cloud_mid": "#d3e0e2",
    "cloud_shade": "#8aa1a5",
    "hero": "#ffffff",
    "hero_dim": "rgba(255,255,255,0.86)",
    "hero_faint": "rgba(255,255,255,0.64)",
    "card": "rgba(249,246,239,0.94)",
    "card_border": "rgba(255,255,255,0.55)",
    "text": "#2d3534",
    "text_dim": "rgba(45,53,52,0.64)",
    "text_faint": "rgba(45,53,52,0.43)",
    "chip": "rgba(45,53,52,0.065)",
    "chip_hover": "rgba(45,53,52,0.12)",
    "chip_text": "rgba(45,53,52,0.66)",
    "chip_active": "#5b6033",
    "chip_active_text": "#f7f3e9",
    "accent": "#6d7139",
    "accent_soft": "rgba(109,113,57,0.10)",
    "high_line": "#8d9152",
    "low_line": "#404a45",
    "band_top": "rgba(141,145,82,0.20)",
    "band_bottom": "rgba(141,145,82,0.015)",
    "grid": "rgba(45,53,52,0.10)",
    "precip_bar": "rgba(104,148,168,0.20)",
    "precip_text": "#5f8fa5",
    "popover": "#f8f4ec",
    "popover_border": "rgba(0,0,0,0.08)",
    "input": "rgba(45,53,52,0.06)",
    "input_text": "#2d3534",
    "map_dot": "#6d7139",
    "rain": "#7fb6cf",
    "snow": "#ffffff",
    "sun": "#ffc85c",
    "sun_core": "#fff0b8",
    "moon": "#f2dfae",
    "thunder": "#e9a93f",
    "window_border": "rgba(255,255,255,0.45)",
}

PALETTES = {"dark": DARK, "light": LIGHT}


def palette(name: str) -> dict[str, Any]:
    return PALETTES.get(name, DARK)


# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------

_RGBA_RE = re.compile(
    r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)"
)


def rgba(value: str, alpha: float | None = None) -> tuple[float, float, float, float]:
    """Convert a ``#rrggbb`` / ``rgba(...)`` string to cairo floats."""
    if not value:
        return (0.0, 0.0, 0.0, 1.0)
    value = value.strip()
    match = _RGBA_RE.match(value)
    if match:
        r, g, b = (float(match.group(i)) / 255.0 for i in (1, 2, 3))
        a = float(match.group(4)) if match.group(4) is not None else 1.0
        return (r, g, b, a if alpha is None else alpha)
    if value.startswith("#"):
        raw = value[1:]
        if len(raw) == 3:
            r, g, b = (int(ch * 2, 16) / 255.0 for ch in raw)
            a = 1.0
        elif len(raw) in (6, 8):
            r, g, b = (int(raw[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
            a = int(raw[6:8], 16) / 255.0 if len(raw) == 8 else 1.0
        else:
            return (0.0, 0.0, 0.0, 1.0)
        return (r, g, b, a if alpha is None else alpha)
    return (0.0, 0.0, 0.0, 1.0)


# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------

CSS_TEMPLATE = Template(
    """
window.weather-window,
window.weather-window > contents {
    background-color: transparent;
}

.root {
    background-color: transparent;
    font-family: "Adwaita Sans", "Source Han Sans CN", sans-serif;
}

.city {
    font-size: 16px;
    font-weight: 600;
    color: $hero;
}

.updated {
    font-size: 10.5px;
    color: $hero_dim;
}

.offline-chip {
    font-size: 9.5px;
    font-weight: 600;
    color: #f2cd7d;
    background-color: rgba(242, 205, 125, 0.13);
    border: 1px solid rgba(242, 205, 125, 0.22);
    border-radius: 6px;
    padding: 1px 6px;
}

.condition {
    font-size: 14px;
    font-weight: 500;
    color: $hero;
}

.temp {
    font-size: 90px;
    font-weight: 450;
    color: $hero;
}

.meta {
    font-size: 11.5px;
    color: $hero_dim;
}

.footer {
    font-size: 9px;
    color: $hero_faint;
}

.card {
    background-color: $card;
    border: 1px solid $card_border;
    border-radius: 22px;
    padding: 11px 14px 2px 14px;
}

.card-title {
    font-size: 13px;
    font-weight: 600;
    color: $text;
}

.card-title-icon {
    color: $text_dim;
}

button.icon-btn {
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    min-width: 28px;
    min-height: 28px;
    padding: 3px;
    border-radius: 14px;
    color: $hero;
    outline: none;
}

button.icon-btn:hover {
    background-color: rgba(255, 255, 255, 0.10);
}

button.icon-btn:active {
    background-color: rgba(255, 255, 255, 0.18);
}

.card button.icon-btn {
    color: $text_dim;
}

.card button.icon-btn:hover {
    background-color: $chip;
}

button.loc-btn {
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 2px 7px;
    border-radius: 10px;
    color: $hero;
    outline: none;
}

button.loc-btn:hover {
    background-color: rgba(255, 255, 255, 0.08);
}

button.tab-btn {
    background-color: $chip;
    background-image: none;
    color: $chip_text;
    border: none;
    box-shadow: none;
    border-radius: 999px;
    padding: 3px 11px;
    min-width: 0;
    min-height: 0;
    font-size: 11px;
    font-weight: 500;
    outline: none;
}

button.tab-btn:hover {
    background-color: $chip_hover;
}

button.tab-btn:checked {
    background-color: $chip_active;
    color: $chip_active_text;
}

button.tab-btn label {
    color: $chip_text;
}

button.tab-btn:checked label {
    color: $chip_active_text;
}

popover {
    background: transparent;
}

popover > contents {
    background-color: $popover;
    border: 1px solid $popover_border;
    border-radius: 16px;
    padding: 12px;
    box-shadow: 0 12px 34px rgba(0, 0, 0, 0.32);
}

popover > arrow {
    background-color: $popover;
}

.location-heading {
    font-size: 11px;
    font-weight: 600;
    color: $text_dim;
}

.location-current {
    font-size: 10.5px;
    color: $text_faint;
}

entry {
    background-color: $input;
    background-image: none;
    color: $input_text;
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 5px 9px;
    font-size: 12px;
    outline: none;
    box-shadow: none;
}

entry:focus {
    border-color: $accent;
}

entry text {
    color: $input_text;
}

entry image {
    color: $text_dim;
}

button.menu-item {
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    border-radius: 8px;
    padding: 6px 10px;
    color: $text;
    font-size: 12px;
    outline: none;
}

button.menu-item:hover {
    background-color: $chip;
}

button.menu-item label {
    color: $text;
}

button.city-result {
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    border-radius: 10px;
    padding: 6px 8px;
    outline: none;
}

button.city-result:hover {
    background-color: $chip;
}

.city-result-name {
    font-size: 12px;
    color: $text;
}

.city-result-sub {
    font-size: 10px;
    color: $text_faint;
}

.search-status {
    font-size: 10px;
    color: $text_faint;
}

scrolledwindow.hourly-scroll {
    background: transparent;
}

scrolledwindow.hourly-scroll scrollbar {
    min-width: 4px;
    min-height: 4px;
    background: transparent;
}

scrolledwindow.hourly-scroll scrollbar slider {
    min-width: 4px;
    min-height: 4px;
    border-radius: 2px;
    background-color: $chip;
}

scrolledwindow.hourly-scroll scrollbar trough {
    background: transparent;
}

scrolledwindow.hourly-scroll undershoot,
scrolledwindow.hourly-scroll overshoot {
    background: transparent;
}
.page-stack,
.settings-stack {
    background-color: transparent;
}

.settings-heading {
    font-size: 18px;
    font-weight: 600;
    color: $hero;
}

.settings-panel {
    background-color: $popover;
    border: 1px solid $popover_border;
    border-radius: 22px;
    padding: 10px 12px;
}

.settings-panel .settings-card {
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 4px 2px;
}

.settings-card {
    background-color: $card;
    border: 1px solid $card_border;
    border-radius: 20px;
    padding: 14px 16px;
}

.settings-row-title {
    font-size: 14px;
    font-weight: 600;
    color: $text;
}

.settings-row-sub {
    font-size: 10.5px;
    color: $text_dim;
}

.field-label {
    font-size: 10.5px;
    color: $text_dim;
}

.settings-hint {
    font-size: 10px;
    color: $text_faint;
}

.settings-ok {
    color: #7fd3a0;
}

.settings-error {
    color: #ef9a9a;
}

button.settings-tab {
    font-size: 11.5px;
    padding: 4px 14px;
}

button.segment-btn {
    background-color: $chip;
    background-image: none;
    color: $chip_text;
    border: none;
    box-shadow: none;
    border-radius: 999px;
    padding: 5px 14px;
    min-width: 0;
    min-height: 0;
    font-size: 11.5px;
    font-weight: 500;
    outline: none;
}

button.segment-btn:hover {
    background-color: $chip_hover;
}

button.segment-btn:checked {
    background-color: $chip_active;
    color: $chip_active_text;
}

button.segment-btn label {
    color: $chip_text;
}

button.segment-btn:checked label {
    color: $chip_active_text;
}

button.save-btn {
    background-color: $chip_active;
    background-image: none;
    color: $chip_active_text;
    border: none;
    box-shadow: none;
    border-radius: 999px;
    padding: 6px 16px;
    min-height: 0;
    font-size: 11.5px;
    font-weight: 600;
    outline: none;
}

button.save-btn:hover {
    background-color: $accent;
    color: $chip_active_text;
}

button.save-btn label {
    color: $chip_active_text;
}

button.ghost-btn {
    background-color: $chip;
    background-image: none;
    color: $text;
    border: none;
    box-shadow: none;
    border-radius: 999px;
    padding: 6px 14px;
    min-height: 0;
    font-size: 11.5px;
    outline: none;
}

button.ghost-btn:hover {
    background-color: $chip_hover;
}

button.ghost-btn label {
    color: $text;
}

.about-name {
    font-size: 26px;
    font-weight: 600;
    color: $text;
}

.about-version {
    font-size: 10px;
    color: $text_faint;
}

.about-desc {
    font-size: 11.5px;
    color: $text_dim;
}

.about-key {
    font-size: 10px;
    color: $text_faint;
}

.about-value {
    font-size: 10.5px;
    color: $text;
}

button.link-btn {
    background: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    color: $accent;
    padding: 0;
    min-height: 0;
    font-size: 10.5px;
    outline: none;
}

button.link-btn:hover {
    color: $text;
}

button.link-btn label {
    color: $accent;
}

scrolledwindow.settings-scroll,
scrolledwindow.settings-scroll viewport {
    background: transparent;
}

scrolledwindow.settings-scroll scrollbar {
    min-width: 4px;
    min-height: 4px;
    background: transparent;
}

scrolledwindow.settings-scroll scrollbar slider {
    min-width: 4px;
    min-height: 4px;
    border-radius: 2px;
    background-color: $chip;
}

scrolledwindow.settings-scroll scrollbar trough {
    background: transparent;
}

scrolledwindow.settings-scroll undershoot,
scrolledwindow.settings-scroll overshoot {
    background: transparent;
}
"""
)


def build_css(p: dict[str, Any]) -> str:
    values = {key: value for key, value in p.items() if isinstance(value, str)}
    return CSS_TEMPLATE.substitute(values)
