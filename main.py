#!/usr/bin/env python3
"""A small glass weather panel designed to live as a floating niri window."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

import weather_api  # noqa: E402
from config import (  # noqa: E402
    APP_ID,
    APP_NAME,
    APP_TITLE,
    APP_VERSION,
    CONFIG_FILE,
    DEFAULT_API,
    load_config,
    save_config,
    set_location,
)
from weather_canvas import DailyCanvas, HeroIcon, HourlyCanvas, SkyView  # noqa: E402
from weather_theme import build_css, palette  # noqa: E402

SOCKET_PATH = Path(os.environ.get("XDG_RUNTIME_DIR", f"/tmp")) / f"sereinweather-{os.getuid()}.sock"


def notify_running(command: str = "toggle") -> bool:
    """Send a command to an already running panel."""
    if not SOCKET_PATH.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(0.4)
            client.connect(str(SOCKET_PATH))
            client.sendall((command + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


class InstanceServer:
    """Tiny single-instance channel (no session bus required)."""

    def __init__(self, on_toggle, on_settings) -> None:
        self._on_toggle = on_toggle
        self._on_settings = on_settings
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._closed = False
        try:
            SOCKET_PATH.unlink()
        except FileNotFoundError:
            pass
        self._sock.bind(str(SOCKET_PATH))
        os.chmod(SOCKET_PATH, 0o600)
        self._sock.listen(4)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while not self._closed:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            with conn:
                try:
                    data = conn.recv(64)
                except OSError:
                    continue
            text = data.decode("utf-8", "ignore").strip()
            if text.startswith("settings"):
                tab = text.split(":", 1)[1] if ":" in text else "appearance"
                GLib.idle_add(self._on_settings, tab)
            elif text:
                GLib.idle_add(self._on_toggle)

    def close(self) -> None:
        self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass
        try:
            SOCKET_PATH.unlink()
        except FileNotFoundError:
            pass


class WeatherWindow:
    def __init__(self, app: Gtk.Application) -> None:
        self.app = app
        self.config = load_config()
        self.palette = palette(self.config.get("theme", "dark"))
        self.data: weather_api.Weather | None = None
        self.daily_mode = self.config.get("daily_mode", "weather")
        if self.daily_mode not in ("weather", "air", "wind"):
            self.daily_mode = "weather"
        self.hourly_mode = self.config.get("hourly_mode", "weather")
        if self.hourly_mode not in ("weather", "air", "wind"):
            self.hourly_mode = "weather"
        self._hero_kind = "partly-cloudy"
        self._loading = False
        self._request_id = 0
        self._search_source: int | None = None
        self._search_token = 0
        self._syncing_theme = False
        self._api_save_pending = False
        self.settings_page: Gtk.Box | None = None
        self.settings_stack: Gtk.Stack | None = None
        self.settings_tab_buttons: dict[str, Gtk.ToggleButton] = {}

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            self.css,
            900,
        )
        self.css.load_from_string(build_css(self.palette))

        self.win = Gtk.ApplicationWindow(application=app)
        self.win.set_title(APP_TITLE)
        self.win.set_default_size(432, 792)
        self.win.set_decorated(False)
        self.win.set_resizable(True)
        self.win.add_css_class("weather-window")
        self.win.set_icon_name("weather-few-clouds")

        self._build()

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.win.add_controller(key)

        self.win.connect("destroy", self._on_destroy)
        self.win.present()

        self._load_cache()

        self.refresh()
        GLib.timeout_add_seconds(600, self._auto_refresh)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        self.sky = SkyView()

        overlay = Gtk.Overlay()
        overlay.set_child(self.sky)

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.root.add_css_class("root")
        self.root.set_margin_top(10)
        self.root.set_margin_bottom(10)
        self.root.set_margin_start(14)
        self.root.set_margin_end(14)

        self._build_header()
        self._build_status()
        self._build_hero()
        self._build_daily_card()
        self._build_hourly_card()

        self.root.append(Gtk.Box(vexpand=True))

        footer = Gtk.Label(label="SereinWeather  ·  Open-Meteo  ·  每 10 分钟自动刷新")
        footer.add_css_class("footer")
        footer.set_halign(Gtk.Align.CENTER)
        self.root.append(footer)

        self.stack = Gtk.Stack()
        self.stack.add_css_class("page-stack")
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(180)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.add_named(self.root, "weather")
        self.stack.set_visible_child_name("weather")
        overlay.add_overlay(self.stack)
        self.win.set_child(overlay)

    def _icon_button(self, icon_name: str, tooltip: str, callback) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("icon-btn")
        image = Gtk.Image.new_from_icon_name(icon_name)
        image.set_pixel_size(16)
        button.set_child(image)
        button.set_tooltip_text(tooltip)
        button.connect("clicked", callback)
        return button

    def _build_header(self) -> None:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        header.set_margin_start(2)
        header.set_margin_end(2)
        header.set_margin_bottom(2)

        self.loc_button = Gtk.Button()
        self.loc_button.add_css_class("loc-btn")
        loc_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pin = Gtk.Image.new_from_icon_name("find-location-symbolic")
        pin.set_pixel_size(14)
        pin.set_opacity(0.8)
        self.city_label = Gtk.Label(label=self.config["location"].get("name", "位置"))
        self.city_label.add_css_class("city")
        self.city_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.city_label.set_max_width_chars(14)
        edit = Gtk.Image.new_from_icon_name("document-edit-symbolic")
        edit.set_pixel_size(12)
        edit.set_opacity(0.45)
        loc_box.append(pin)
        loc_box.append(self.city_label)
        loc_box.append(edit)
        self.loc_button.set_child(loc_box)
        self.loc_button.set_tooltip_text("切换城市")
        self.loc_button.connect("clicked", lambda *_: self._open_location_popover())

        dark = self.palette["name"] == "dark"
        self.theme_button = self._icon_button(
            "weather-clear-symbolic" if dark else "weather-clear-night-symbolic",
            "切换到浅色主题" if dark else "切换到深色主题",
            lambda *_: self._toggle_theme(),
        )
        self.refresh_button = self._icon_button("view-refresh-symbolic", "刷新天气", lambda *_: self.refresh())
        self.settings_button = self._icon_button("emblem-system-symbolic", "设置", lambda *_: self._open_settings())
        self.close_button = self._icon_button("window-close-symbolic", "关闭", lambda *_: self.win.destroy())

        header.append(self.loc_button)
        header.append(Gtk.Box(hexpand=True))
        header.append(self.theme_button)
        header.append(self.refresh_button)
        header.append(self.settings_button)
        header.append(self.close_button)

        window_handle = Gtk.WindowHandle()
        window_handle.set_child(header)
        self.root.append(window_handle)

    def _build_status(self) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.set_margin_start(8)
        row.set_margin_top(1)
        self.updated_label = Gtk.Label(label="更新于 --:--")
        self.updated_label.add_css_class("updated")
        self.updated_label.set_halign(Gtk.Align.START)
        self.offline_label = Gtk.Label(label="缓存")
        self.offline_label.add_css_class("offline-chip")
        self.offline_label.set_tooltip_text("网络不可用，显示上一次成功获取的数据")
        self.offline_label.set_visible(False)
        row.append(self.updated_label)
        row.append(self.offline_label)
        self.root.append(row)

    def _build_hero(self) -> None:
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        hero.set_halign(Gtk.Align.CENTER)
        hero.set_margin_top(6)
        hero.set_margin_bottom(6)

        self.condition_label = Gtk.Label(label="正在获取天气")
        self.condition_label.add_css_class("condition")
        self.condition_label.set_halign(Gtk.Align.CENTER)

        self.temp_label = Gtk.Label(label="--")
        self.temp_label.add_css_class("temp")
        self.temp_label.set_halign(Gtk.Align.CENTER)

        self.hero_icon = HeroIcon(80)
        self.hero_icon.set_halign(Gtk.Align.START)
        self.hero_icon.set_valign(Gtk.Align.START)
        self.hero_icon.set_margin_top(8)
        self.hero_icon.set_margin_start(2)

        temp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        temp_row.set_halign(Gtk.Align.CENTER)
        temp_row.append(self.temp_label)
        temp_row.append(self.hero_icon)

        self.feels_label = Gtk.Label(label="体感温度：--")
        self.feels_label.add_css_class("meta")
        self.feels_label.set_halign(Gtk.Align.CENTER)
        self.highlow_label = Gtk.Label(label="最高 --° · 最低 --°")
        self.highlow_label.add_css_class("meta")
        self.highlow_label.set_halign(Gtk.Align.CENTER)
        self.highlow_label.set_margin_top(2)

        hero.append(self.condition_label)
        hero.append(temp_row)
        hero.append(self.feels_label)
        hero.append(self.highlow_label)
        self.root.append(hero)

    def _build_card_header(self, title: str, icon_name: str) -> Gtk.Box:
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(13)
        icon.add_css_class("card-title-icon")
        label = Gtk.Label(label=title)
        label.add_css_class("card-title")
        head.append(icon)
        head.append(label)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        head.append(spacer)

        more = self._icon_button("view-more-symbolic", "更多", lambda *_: None)
        self._attach_more_menu(more)
        head.append(more)
        return head

    def _attach_more_menu(self, button: Gtk.Button) -> None:
        popover = Gtk.Popover()
        popover.set_parent(button)
        try:
            popover.set_has_arrow(False)
        except AttributeError:
            pass

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_size_request(148, -1)

        def add(label: str, callback) -> None:
            item = Gtk.Button(label=label)
            item.add_css_class("menu-item")
            item.set_halign(Gtk.Align.FILL)
            item.connect("clicked", lambda *_: (popover.popdown(), callback()))
            box.append(item)

        add("刷新数据", self.refresh)
        add("浮动 / 平铺切换", self._toggle_floating)
        add("切换主题", self._toggle_theme)
        add("设置", self._open_settings)
        add("更改城市", self._open_location_popover)
        popover.set_child(box)
        button.connect("clicked", lambda *_: popover.popup())

    def _build_tabs(self, labels: list[tuple[str, str]], callback, current: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        row.set_margin_top(8)
        row.set_margin_bottom(3)
        first: Gtk.ToggleButton | None = None
        buttons: list[Gtk.ToggleButton] = []
        for label, mode in labels:
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("tab-btn")
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", lambda btn, m=mode: callback(m) if btn.get_active() else None)
            row.append(button)
            buttons.append(button)
        active = next((b for b, (_, mode) in zip(buttons, labels) if mode == current), first)
        if active is not None:
            active.set_active(True)
        return row

    def _toggle_floating(self) -> None:
        try:
            subprocess.run(
                ["niri", "msg", "action", "toggle-window-floating"],
                check=False,
                timeout=3,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass

    def _build_daily_card(self) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.add_css_class("card")
        card.set_margin_top(6)

        self.daily_canvas = DailyCanvas()
        self.daily_canvas.set_palette(self.palette)

        card.append(self._build_card_header("每日预报", "x-office-calendar-symbolic"))
        card.append(self._build_tabs(
            [("天气情况", "weather"), ("空气质量", "air"), ("风况", "wind")],
            self._set_daily_mode,
            self.daily_mode,
        ))
        card.append(self.daily_canvas)
        self.daily_card = card
        self.root.append(card)

    def _build_hourly_card(self) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.add_css_class("card")
        card.set_margin_top(8)

        self.hourly_canvas = HourlyCanvas()
        self.hourly_canvas.set_palette(self.palette)

        card.append(self._build_card_header("逐小时预报", "alarm-symbolic"))
        card.append(self._build_tabs(
            [("天气情况", "weather"), ("空气质量", "air"), ("风况", "wind")],
            self._set_hourly_mode,
            self.hourly_mode,
        ))

        self.hourly_scroll = Gtk.ScrolledWindow()
        self.hourly_scroll.add_css_class("hourly-scroll")
        self.hourly_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.hourly_scroll.set_overlay_scrolling(True)
        self.hourly_scroll.set_propagate_natural_width(False)
        self.hourly_scroll.set_size_request(180, 158)
        self.hourly_scroll.set_hexpand(True)
        self.hourly_scroll.set_child(self.hourly_canvas)

        scroll_ctl = Gtk.EventControllerScroll()
        scroll_ctl.set_flags(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll_ctl.connect("scroll", self._on_hourly_scroll)
        self.hourly_scroll.add_controller(scroll_ctl)

        card.append(self.hourly_scroll)
        self.hourly_card = card
        self.root.append(card)

    def _on_hourly_scroll(self, controller, dx: float, dy: float) -> bool:
        adjustment = self.hourly_scroll.get_hadjustment()
        if adjustment is None:
            return False
        adjustment.set_value(adjustment.get_value() + dy * 54)
        return True

    # ------------------------------------------------------------------
    # Card modes
    # ------------------------------------------------------------------

    def _set_daily_mode(self, mode: str) -> None:
        self.daily_mode = mode
        self.daily_canvas.set_mode(mode)
        if self.config.get("daily_mode") != mode:
            self.config["daily_mode"] = mode
            save_config(self.config)

    def _set_hourly_mode(self, mode: str) -> None:
        self.hourly_mode = mode
        self.hourly_canvas.set_mode(mode)
        if self.config.get("hourly_mode") != mode:
            self.config["hourly_mode"] = mode
            save_config(self.config)

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------

    def _toggle_theme(self) -> None:
        self._set_theme("light" if self.config.get("theme", "dark") == "dark" else "dark")

    def _set_theme(self, name: str) -> None:
        if name not in ("light", "dark"):
            return
        if self.config.get("theme") != name:
            self.config["theme"] = name
            save_config(self.config)
        self._apply_theme()

    def _apply_theme(self) -> None:
        self.palette = palette(self.config.get("theme", "dark"))
        self.css.load_from_string(build_css(self.palette))
        dark = self.config.get("theme", "dark") == "dark"
        image = Gtk.Image.new_from_icon_name("weather-clear-symbolic" if dark else "weather-clear-night-symbolic")
        image.set_pixel_size(16)
        self.theme_button.set_child(image)
        self.theme_button.set_tooltip_text("切换到浅色主题" if dark else "切换到深色主题")
        self.sky.set_palette(self.palette)
        self.hero_icon.set_data(self._hero_kind, self.palette)
        self.daily_canvas.set_palette(self.palette)
        self.hourly_canvas.set_palette(self.palette)
        self._sync_theme_buttons()
        if getattr(self, "about_icon", None) is not None:
            self.about_icon.set_data("partly-cloudy", self.palette)

    def _sync_theme_buttons(self) -> None:
        if not hasattr(self, "theme_light_button"):
            return
        self._syncing_theme = True
        try:
            target = self.theme_light_button if self.config.get("theme") == "light" else self.theme_dark_button
            target.set_active(True)
        finally:
            self._syncing_theme = False

    def _on_theme_segment(self, button: Gtk.ToggleButton, name: str) -> None:
        if self._syncing_theme or not button.get_active():
            return
        self._set_theme(name)

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------

    def _load_cache(self) -> None:
        cached = weather_api.load_cached(self.config["location"])
        if cached is not None:
            self._apply_data(cached, show_stale=False)

    def refresh(self, force: bool = False) -> None:
        if self._loading and not force:
            return
        self._request_id += 1
        request_id = self._request_id
        self._loading = True
        self.refresh_button.set_sensitive(False)
        self.updated_label.set_text("正在更新…")
        city = dict(self.config["location"])
        api = dict(self.config.get("api") or DEFAULT_API)

        def worker() -> None:
            try:
                data = weather_api.fetch_weather(city, api)
            except Exception as exc:  # noqa: BLE001 - network errors end up in the UI
                print(f"sereinweather: update failed: {exc}", file=sys.stderr)
                GLib.idle_add(self._refresh_failed, request_id)
                return
            GLib.idle_add(self._refresh_done, data, request_id)

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_done(self, data: weather_api.Weather, request_id: int) -> bool:
        if request_id != self._request_id:
            return False
        self._loading = False
        self.refresh_button.set_sensitive(True)
        self._apply_data(data)
        if self._api_save_pending:
            self._api_save_pending = False
            self._set_api_status("已保存，刷新完成", ok=True)
        return False

    def _refresh_failed(self, request_id: int) -> bool:
        if request_id != self._request_id:
            return False
        self._loading = False
        self.refresh_button.set_sensitive(True)
        if self._api_save_pending:
            self._api_save_pending = False
            self._set_api_status("已保存，但刷新失败", ok=False)
        if self.data is not None:
            self.updated_label.set_text(f"更新于 {self.data.fetched_at:%H:%M}")
            self.offline_label.set_visible(True)
            self.offline_label.set_text("离线")
        else:
            self.updated_label.set_text("更新失败")
            self.condition_label.set_text("暂时无法获取天气")
            self.temp_label.set_text("--")
            self.feels_label.set_text("检查网络后点击刷新")
            self.highlow_label.set_text("")
        return False

    def _apply_data(self, data: weather_api.Weather, show_stale: bool = True) -> None:
        self.data = data
        self.city_label.set_text(data.city)
        self._update_window_title()
        self.updated_label.set_text(f"更新于 {data.fetched_at:%H:%M}")
        self.updated_label.set_tooltip_text(f"天气观测时间 {data.updated:%m-%d %H:%M}")
        if hasattr(self, "coords_label"):
            self.coords_label.set_text(
                f"{data.latitude:.4f}, {data.longitude:.4f}  ·  数据 Open-Meteo"
            )
        self.offline_label.set_visible(bool(data.stale) and show_stale)
        if data.stale:
            self.offline_label.set_text(data.note or "缓存")

        self.condition_label.set_text(data.condition)
        self.temp_label.set_text(str(data.current.temp))
        self.feels_label.set_text(f"体感温度：{data.current.feels}°")
        today = data.today
        if today is not None:
            self.highlow_label.set_text(f"最高 {today.tmax}° · 最低 {today.tmin}°")
        else:
            self.highlow_label.set_text("")

        self._hero_kind = weather_api.icon_kind(data.current.code, data.current.is_day)
        self.hero_icon.set_data(self._hero_kind, self.palette)
        self.sky.set_weather(data.current.code, data.current.is_day, self.palette)
        self.daily_canvas.set_days(data.days, today.day if today else None, self.palette, self.daily_mode)
        self.hourly_canvas.set_hours(data.hours, today.day if today else None, self.palette, self.hourly_mode)

    def refresh_if_stale(self, minutes: int = 5) -> None:
        if self.data is None or self.data.stale:
            self.refresh()
            return
        age = (datetime.now() - self.data.fetched_at).total_seconds()
        if age > minutes * 60:
            self.refresh()

    def _auto_refresh(self) -> bool:
        if self.win.get_visible() and not self._loading:
            self.refresh()
        return True

    # ------------------------------------------------------------------
    # Location popover
    # ------------------------------------------------------------------

    def _build_location_popover(self) -> None:
        self.location_popover = Gtk.Popover()
        self.location_popover.set_parent(self.loc_button)
        self.location_popover.set_size_request(292, -1)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        heading = Gtk.Label(label="切换城市", xalign=0)
        heading.add_css_class("location-heading")
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("搜索城市，如 上海 / Tokyo")
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.search_status = Gtk.Label(label="输入城市名开始搜索", xalign=0)
        self.search_status.add_css_class("search-status")

        self.coords_label = Gtk.Label(
            label=f"{self.config['location']['latitude']:.4f}, {self.config['location']['longitude']:.4f}  ·  数据 Open-Meteo",
            xalign=0,
        )
        self.coords_label.add_css_class("location-current")

        box.append(heading)
        box.append(self.search_entry)
        box.append(self.results_box)
        box.append(self.search_status)
        box.append(self.coords_label)
        self.location_popover.set_child(box)

    def _open_location_popover(self) -> None:
        if not hasattr(self, "location_popover"):
            self._build_location_popover()
        self.location_popover.popup()
        self.search_entry.grab_focus()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        if self._search_source is not None:
            GLib.source_remove(self._search_source)
            self._search_source = None
        query = entry.get_text().strip()
        self._search_token += 1
        token = self._search_token
        if not query:
            self._clear_results()
            self.search_status.set_text("输入城市名开始搜索")
            return
        self.search_status.set_text("搜索中…")
        self._search_source = GLib.timeout_add(320, self._start_search, query, token)

    def _start_search(self, query: str, token: int) -> bool:
        self._search_source = None

        api = dict(self.config.get("api") or DEFAULT_API)

        def worker() -> None:
            try:
                results = weather_api.search_cities(query, api=api)
            except Exception:  # noqa: BLE001
                GLib.idle_add(self._show_search_error, token)
                return
            GLib.idle_add(self._show_results, results, token)

        threading.Thread(target=worker, daemon=True).start()
        return False

    def _show_search_error(self, token: int) -> bool:
        if token == self._search_token:
            self.search_status.set_text("搜索失败，请检查网络")
        return False

    def _show_results(self, results: list[dict[str, Any]], token: int) -> bool:
        if token != self._search_token:
            return False
        self._clear_results()
        if not results:
            self.search_status.set_text("没有找到匹配的城市")
            return False
        self.search_status.set_text("")
        for result in results[:6]:
            button = Gtk.Button()
            button.add_css_class("city-result")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name = Gtk.Label(label=result["name"], xalign=0)
            name.add_css_class("city-result-name")
            sub_text = " · ".join(part for part in (result.get("admin1"), result.get("country")) if part)
            sub = Gtk.Label(label=sub_text, xalign=0)
            sub.add_css_class("city-result-sub")
            sub.set_ellipsize(Pango.EllipsizeMode.END)
            row.append(name)
            row.append(sub)
            button.set_child(row)
            button.connect("clicked", lambda _b, r=result: self._choose_city(r))
            self.results_box.append(button)
        return False

    def _clear_results(self) -> None:
        child = self.results_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.results_box.remove(child)
            child = nxt

    def _choose_city(self, result: dict[str, Any]) -> None:
        set_location(self.config, result)
        save_config(self.config)
        self.location_popover.popdown()
        self.search_entry.set_text("")
        self._clear_results()
        self.search_status.set_text("输入城市名开始搜索")
        self.refresh(force=True)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def _open_settings(self, tab: str = "appearance") -> None:
        if self.settings_page is None:
            self._build_settings_page()
        self.stack.set_visible_child_name("settings")
        self.sky.set_paused(True)
        self._select_settings_tab(tab)
        self._update_window_title()
        self.settings_back.grab_focus()

    def _close_settings(self) -> None:
        self.stack.set_visible_child_name("weather")
        self.sky.set_paused(False)
        self._update_window_title()

    def _update_window_title(self) -> None:
        if self.stack.get_visible_child_name() == "settings":
            self.win.set_title(f"{APP_TITLE} · 设置")
        elif self.data is not None:
            self.win.set_title(f"{self.data.city} · {APP_TITLE}")
        else:
            self.win.set_title(APP_TITLE)

    def _select_settings_tab(self, tab: str) -> None:
        if self.settings_stack is None:
            return
        if tab not in ("appearance", "api", "about"):
            tab = "appearance"
        self.settings_stack.set_visible_child_name(tab)
        button = self.settings_tab_buttons.get(tab)
        if button is not None and not button.get_active():
            button.set_active(True)

    def _settings_label(self, text: str, css: str, wrap: bool = False) -> Gtk.Label:
        label = Gtk.Label(label=text, xalign=0)
        label.add_css_class(css)
        if wrap:
            label.set_wrap(True)
            label.set_max_width_chars(42)
        return label

    def _settings_card(self) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("settings-card")
        return card

    def _build_settings_page(self) -> None:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_top(10)
        page.set_margin_bottom(10)
        page.set_margin_start(14)
        page.set_margin_end(14)
        page.set_hexpand(True)
        page.set_vexpand(True)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        header.set_margin_start(2)
        header.set_margin_end(2)
        self.settings_back = self._icon_button(
            "go-previous-symbolic", "返回天气", lambda *_: self._close_settings()
        )
        title = Gtk.Label(label="设置")
        title.add_css_class("settings-heading")
        title.set_margin_start(4)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        header.append(self.settings_back)
        header.append(title)
        header.append(spacer)
        header.append(
            self._icon_button("window-close-symbolic", "关闭", lambda *_: self.win.destroy())
        )
        header_handle = Gtk.WindowHandle()
        header_handle.set_child(header)
        page.append(header_handle)

        self.settings_stack = Gtk.Stack()
        self.settings_stack.add_css_class("settings-stack")
        self.settings_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.settings_stack.set_transition_duration(140)
        self.settings_stack.add_named(self._build_appearance_page(), "appearance")
        self.settings_stack.add_named(self._build_api_page(), "api")
        self.settings_stack.add_named(self._build_about_page(), "about")

        tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        tabs.set_margin_top(10)
        tabs.set_margin_bottom(8)
        first: Gtk.ToggleButton | None = None
        for label, key in (("外观", "appearance"), ("API", "api"), ("关于", "about")):
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("tab-btn")
            button.add_css_class("settings-tab")
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", lambda btn, k=key: self._on_settings_tab(btn, k))
            tabs.append(button)
            self.settings_tab_buttons[key] = button
        page.append(tabs)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.add_css_class("settings-panel")
        panel.set_vexpand(True)

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("settings-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_overlay_scrolling(True)
        scroll.set_child(self.settings_stack)
        scroll.set_vexpand(True)
        panel.append(scroll)
        page.append(panel)

        self.settings_page = page
        self.stack.add_named(page, "settings")
        if first is not None:
            first.set_active(True)
        self._sync_theme_buttons()
        if getattr(self, "about_icon", None) is not None:
            self.about_icon.set_data("partly-cloudy", self.palette)

    def _on_settings_tab(self, button: Gtk.ToggleButton, tab: str) -> None:
        if button.get_active() and self.settings_stack is not None:
            self.settings_stack.set_visible_child_name(tab)

    def _segment_button(self, label: str, icon_name: str, theme: str) -> Gtk.ToggleButton:
        button = Gtk.ToggleButton()
        button.add_css_class("segment-btn")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        image = Gtk.Image.new_from_icon_name(icon_name)
        image.set_pixel_size(14)
        box.append(image)
        box.append(Gtk.Label(label=label))
        button.set_child(box)
        button.connect("toggled", lambda btn: self._on_theme_segment(btn, theme))
        return button

    def _build_appearance_page(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.set_margin_top(2)
        page.set_margin_bottom(10)

        card = self._settings_card()
        card.append(self._settings_label("主题", "settings-row-title"))
        card.append(self._settings_label("选择浅色或深色外观，修改会立即生效并保存。", "settings-row-sub", wrap=True))

        segment = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        segment.set_halign(Gtk.Align.START)
        segment.set_margin_top(2)
        self.theme_light_button = self._segment_button("浅色", "weather-clear-symbolic", "light")
        self.theme_dark_button = self._segment_button("深色", "weather-clear-night-symbolic", "dark")
        self.theme_dark_button.set_group(self.theme_light_button)
        segment.append(self.theme_light_button)
        segment.append(self.theme_dark_button)
        card.append(segment)
        page.append(card)

        hint = self._settings_label(
            "主题只影响 SereinWeather 自己的界面，不会修改系统 GTK 主题。",
            "settings-hint",
            wrap=True,
        )
        hint.set_margin_start(4)
        hint.set_margin_end(4)
        page.append(hint)

        window_card = self._settings_card()
        window_card.append(self._settings_label("窗口", "settings-row-title"))
        window_card.append(
            self._settings_label(
                "默认卡在 niri 平铺布局里；也可以用 Mod+T 在平铺和浮动之间切换。",
                "settings-row-sub",
                wrap=True,
            )
        )
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_margin_top(2)
        refresh = Gtk.Button(label="立即刷新")
        refresh.add_css_class("ghost-btn")
        refresh.connect("clicked", lambda *_: self.refresh())
        floating = Gtk.Button(label="浮动 / 平铺")
        floating.add_css_class("ghost-btn")
        floating.connect("clicked", lambda *_: self._toggle_floating())
        actions.append(refresh)
        actions.append(floating)
        window_card.append(actions)
        page.append(window_card)

        shortcuts = self._settings_label(
            "快捷键：Mod+Shift+W 显示 / 隐藏  ·  Ctrl+, 设置", "settings-hint", wrap=True
        )
        shortcuts.set_margin_start(4)
        page.append(shortcuts)
        return page

    def _api_field(self, parent: Gtk.Box, label: str, key: str, placeholder: str) -> Gtk.Entry:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(self._settings_label(label, "field-label"))
        if key == "api_key":
            entry: Gtk.Entry = Gtk.PasswordEntry()
            entry.set_show_peek_icon(True)
            entry.set_property("placeholder-text", placeholder)
        else:
            entry = Gtk.Entry()
            entry.set_placeholder_text(placeholder)
        entry.set_hexpand(True)
        entry.set_size_request(-1, 34)
        entry.set_text(self.config.get("api", {}).get(key, "") or "")
        box.append(entry)
        parent.append(box)
        return entry

    def _build_api_page(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.set_margin_top(2)
        page.set_margin_bottom(10)

        card = self._settings_card()
        card.append(self._settings_label("天气 API", "settings-row-title"))
        card.append(
            self._settings_label(
                "默认使用 Open-Meteo，无需 Key。自定义服务需要返回与 Open-Meteo 相同的 JSON 结构。",
                "settings-row-sub",
                wrap=True,
            )
        )

        self.api_entries: dict[str, Gtk.Entry] = {}
        self.api_entries["forecast_url"] = self._api_field(
            card,
            "天气预报 API",
            "forecast_url",
            DEFAULT_API["forecast_url"],
        )
        self.api_entries["air_url"] = self._api_field(
            card,
            "空气质量 API（可留空）",
            "air_url",
            DEFAULT_API["air_url"],
        )
        self.api_entries["geocode_url"] = self._api_field(
            card,
            "城市搜索 API",
            "geocode_url",
            DEFAULT_API["geocode_url"],
        )
        self.api_entries["api_key"] = self._api_field(
            card,
            "API Key（可选）",
            "api_key",
            "留空表示不需要 Key",
        )
        card.append(
            self._settings_label(
                "Key 会以 apikey 查询参数附加到请求，并只保存在本机配置文件中。",
                "settings-hint",
                wrap=True,
            )
        )
        page.append(card)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_margin_top(2)
        reset = Gtk.Button(label="恢复默认")
        reset.add_css_class("ghost-btn")
        reset.connect("clicked", lambda *_: self._reset_api_fields())
        save = Gtk.Button(label="保存并刷新")
        save.add_css_class("save-btn")
        save.connect("clicked", lambda *_: self._save_api())
        actions.append(reset)
        actions.append(save)
        page.append(actions)

        self.api_status = self._settings_label("", "settings-hint", wrap=True)
        self.api_status.set_margin_start(4)
        page.append(self.api_status)
        return page

    def _set_api_status(self, text: str, ok: bool | None = None) -> None:
        if not hasattr(self, "api_status"):
            return
        self.api_status.set_text(text)
        self.api_status.remove_css_class("settings-ok")
        self.api_status.remove_css_class("settings-error")
        if ok is True:
            self.api_status.add_css_class("settings-ok")
        elif ok is False:
            self.api_status.add_css_class("settings-error")

    @staticmethod
    def _valid_api_url(url: str) -> bool:
        try:
            parsed = urlparse(url)
        except ValueError:
            return False
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)

    def _save_api(self) -> None:
        values = {key: entry.get_text().strip() for key, entry in self.api_entries.items()}
        if not self._valid_api_url(values["forecast_url"]):
            self._set_api_status("天气预报 API 需要有效的 http(s) URL。", ok=False)
            return
        if values["air_url"] and not self._valid_api_url(values["air_url"]):
            self._set_api_status("空气质量 API 需要有效的 http(s) URL，或留空。", ok=False)
            return
        if not self._valid_api_url(values["geocode_url"]):
            self._set_api_status("城市搜索 API 需要有效的 http(s) URL。", ok=False)
            return
        self.config["api"] = values
        save_config(self.config)
        self._api_save_pending = True
        self._set_api_status("已保存，正在刷新…", ok=None)
        self.refresh(force=True)

    def _reset_api_fields(self) -> None:
        for key, entry in self.api_entries.items():
            entry.set_text(DEFAULT_API.get(key, ""))
        self._set_api_status("已填入 Open-Meteo 默认配置，点击「保存并刷新」生效。", ok=None)

    def _about_row(self, label: str, value: str, selectable: bool = False) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        key = self._settings_label(label, "about-key")
        key.set_size_request(58, -1)
        val = self._settings_label(value, "about-value", wrap=True)
        val.set_hexpand(True)
        val.set_selectable(selectable)
        row.append(key)
        row.append(val)
        return row

    def _build_about_page(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.set_margin_top(2)
        page.set_margin_bottom(10)

        card = self._settings_card()
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.about_icon = HeroIcon(64)
        self.about_icon.set_data("partly-cloudy", self.palette)
        top.append(self.about_icon)

        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        names.set_valign(Gtk.Align.CENTER)
        name = Gtk.Label(label=APP_NAME, xalign=0)
        name.add_css_class("about-name")
        version = Gtk.Label(label=f"v{APP_VERSION}  ·  niri weather window", xalign=0)
        version.add_css_class("about-version")
        names.append(name)
        names.append(version)
        top.append(names)
        card.append(top)

        card.append(
            self._settings_label(
                "晴空里落下的细雨，落在 niri 的窗口里。玻璃卡片、天空、曲线与图标均由代码实时绘制。",
                "about-desc",
                wrap=True,
            )
        )

        for label, value in (
            ("作者", "AuroralHesperus"),
            ("数据", "Open-Meteo  ·  WMO 天气码  ·  US AQI"),
            ("引擎", "GTK4  ·  PyGObject  ·  Cairo"),
        ):
            card.append(self._about_row(label, value))

        links = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        open_meteo = Gtk.LinkButton.new_with_label("https://open-meteo.com/", "Open-Meteo")
        open_meteo.add_css_class("link-btn")
        niri = Gtk.LinkButton.new_with_label("https://github.com/YaLTeR/niri", "niri")
        niri.add_css_class("link-btn")
        links.append(open_meteo)
        links.append(niri)
        card.append(links)
        page.append(card)

        detail = self._settings_card()
        detail.append(self._about_row("应用 ID", APP_ID, selectable=True))
        detail.append(self._about_row("配置文件", str(CONFIG_FILE), selectable=True))
        page.append(detail)

        footer = self._settings_label("Made for niri  ·  Open-Meteo data", "settings-hint")
        footer.set_halign(Gtk.Align.CENTER)
        footer.set_margin_top(2)
        page.append(footer)
        return page

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def _on_key(self, controller, keyval, keycode, state) -> bool:
        if keyval == Gdk.KEY_Escape:
            if self.stack.get_visible_child_name() == "settings":
                self._close_settings()
            elif hasattr(self, "location_popover") and self.location_popover.get_visible():
                self.location_popover.popdown()
            else:
                self.win.set_visible(False)
            return True
        if keyval == Gdk.KEY_comma and state & Gdk.ModifierType.CONTROL_MASK:
            self._open_settings()
            return True
        return False

    def _on_destroy(self, *_args) -> None:
        self.app.release()


class WeatherApp(Gtk.Application):
    def __init__(self, start_settings: str | None = None) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.window: WeatherWindow | None = None
        self.start_settings = start_settings

    def do_activate(self) -> None:
        if self.window is None:
            self.window = WeatherWindow(self)
            if self.start_settings:
                GLib.idle_add(self.window._open_settings, self.start_settings)
        else:
            self.window.win.present()

    def settings_from_ipc(self, tab: str) -> bool:
        if self.window is None:
            return False
        self.window.win.present()
        self.window._open_settings(tab)
        return False

    def toggle_from_ipc(self) -> bool:
        if self.window is None:
            return False
        window = self.window.win
        if window.get_visible():
            if hasattr(self.window, "location_popover"):
                self.window.location_popover.popdown()
            window.set_visible(False)
        else:
            window.present()
            self.window.refresh_if_stale()
        return False

    def release(self) -> None:
        self.window = None
        self.quit()


def main() -> int:
    start_settings: str | None = None
    args = [sys.argv[0]]
    for arg in sys.argv[1:]:
        if arg == "--settings":
            start_settings = "appearance"
        elif arg.startswith("--settings="):
            start_settings = arg.split("=", 1)[1] or "appearance"
        else:
            args.append(arg)

    command = f"settings:{start_settings}" if start_settings else "toggle"
    if notify_running(command):
        return 0

    app = WeatherApp(start_settings=start_settings)
    server = InstanceServer(app.toggle_from_ipc, app.settings_from_ipc)
    try:
        return app.run(args)
    finally:
        server.close()


if __name__ == "__main__":
    raise SystemExit(main())
