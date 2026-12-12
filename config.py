"""Persistent configuration for SereinWeather, the niri weather window."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_ID = "dev.auroralhesperus.SereinWeather"
APP_TITLE = "SereinWeather"
APP_NAME = "SereinWeather"
APP_VERSION = "1.0"

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "sereinweather"
CONFIG_FILE = CONFIG_DIR / "config.json"
LEGACY_CONFIG_FILE = (
    Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    / "niri-weather"
    / "config.json"
)
CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "sereinweather"

DEFAULT_LOCATION: dict[str, Any] = {
    "name": "天津",
    "latitude": 39.14222,
    "longitude": 117.17667,
    "admin1": "天津市",
    "country": "中国",
}

DEFAULT_API: dict[str, str] = {
    "forecast_url": "https://api.open-meteo.com/v1/forecast",
    "air_url": "https://air-quality-api.open-meteo.com/v1/air-quality",
    "geocode_url": "https://geocoding-api.open-meteo.com/v1/search",
    "api_key": "",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "location": dict(DEFAULT_LOCATION),
    "theme": "dark",  # dark | light
    "daily_mode": "weather",  # weather | air | wind
    "hourly_mode": "weather",
    "api": dict(DEFAULT_API),
}


def _merge(default: dict[str, Any], loaded: dict[str, Any]) -> dict[str, Any]:
    out = dict(default)
    out["location"] = dict(default["location"])
    out["api"] = dict(default["api"])
    for key, value in (loaded or {}).items():
        if key == "location" and isinstance(value, dict):
            out["location"].update({k: v for k, v in value.items() if v is not None})
        elif key == "api" and isinstance(value, dict):
            out["api"].update({k: v for k, v in value.items() if v is not None})
        else:
            out[key] = value
    return out


def _read(path: Path) -> dict[str, Any] | None:
    try:
        with path.open("r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        return loaded if isinstance(loaded, dict) else None
    except (OSError, ValueError):
        return None


def load_config() -> dict[str, Any]:
    loaded = _read(CONFIG_FILE)
    if loaded is not None:
        return _merge(DEFAULT_CONFIG, loaded)

    # One-time migration from the app's previous working name.
    legacy = _read(LEGACY_CONFIG_FILE)
    if legacy is not None:
        cfg = _merge(DEFAULT_CONFIG, legacy)
        try:
            save_config(cfg)
        except OSError:
            pass
        return cfg

    return _merge(DEFAULT_CONFIG, {})


def save_config(cfg: dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    tmp.chmod(0o600)
    tmp.replace(CONFIG_FILE)


def set_location(cfg: dict[str, Any], result: dict[str, Any]) -> None:
    cfg["location"] = {
        "name": result.get("name") or "未知",
        "latitude": float(result["latitude"]),
        "longitude": float(result["longitude"]),
        "admin1": result.get("admin1") or "",
        "country": result.get("country") or "",
    }
