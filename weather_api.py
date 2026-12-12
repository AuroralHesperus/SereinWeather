"""Open-Meteo data access and models for the niri weather panel.

No API key is needed.  Both the forecast API and the air-quality API are
queried with ``timezone=auto`` so all timestamps are local to the place we
show.
"""

from __future__ import annotations

import json
import math
import os
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from config import DEFAULT_API  # noqa: E402

FORECAST_URL = DEFAULT_API["forecast_url"]
AIR_URL = DEFAULT_API["air_url"]
GEOCODE_URL = DEFAULT_API["geocode_url"]

CACHE_FILE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "sereinweather" / "last.json"
LEGACY_CACHE_FILE = (
    Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    / "niri-weather"
    / "last.json"
)

TIMEOUT = 12
USER_AGENT = "SereinWeather/1.0 (GTK4 niri weather panel)"


# ---------------------------------------------------------------------------
# WMO weather codes
# ---------------------------------------------------------------------------

WMO: dict[int, tuple[str, str]] = {
    0: ("晴", "clear"),
    1: ("大部晴朗", "mostly-clear"),
    2: ("多云", "partly-cloudy"),
    3: ("阴", "overcast"),
    45: ("雾", "fog"),
    48: ("雾凇", "fog"),
    51: ("小毛毛雨", "drizzle"),
    53: ("毛毛雨", "drizzle"),
    55: ("浓毛毛雨", "drizzle"),
    56: ("冻毛毛雨", "sleet"),
    57: ("冻毛毛雨", "sleet"),
    61: ("小雨", "rain"),
    63: ("中雨", "rain"),
    65: ("大雨", "heavy-rain"),
    66: ("冻雨", "sleet"),
    67: ("冻雨", "sleet"),
    71: ("小雪", "snow"),
    73: ("中雪", "snow"),
    75: ("大雪", "snow"),
    77: ("雪粒", "snow"),
    80: ("阵雨", "showers"),
    81: ("强阵雨", "showers"),
    82: ("暴雨", "heavy-rain"),
    85: ("阵雪", "snow"),
    86: ("强阵雪", "snow"),
    95: ("雷阵雨", "thunder"),
    96: ("雷雨冰雹", "thunder"),
    99: ("雷暴冰雹", "thunder"),
}

RAIN_KINDS = {"drizzle", "rain", "heavy-rain", "showers", "sleet", "thunder"}
SNOW_KINDS = {"snow"}
PRECIP_KINDS = RAIN_KINDS | SNOW_KINDS

AQI_LEVELS: list[tuple[int, str, str]] = [
    (50, "优", "#63c98a"),
    (100, "良", "#d8be55"),
    (150, "轻度污染", "#e39449"),
    (200, "中度污染", "#df6a63"),
    (300, "重度污染", "#a97ac9"),
    (10**9, "严重污染", "#b45b5b"),
]


def weather_info(code: int) -> tuple[str, str]:
    return WMO.get(int(code), ("未知", "partly-cloudy"))


def icon_kind(code: int, is_day: bool = True) -> str:
    _, kind = weather_info(code)
    if kind == "clear" and not is_day:
        return "clear-night"
    if kind in {"mostly-clear", "partly-cloudy"} and not is_day:
        return "partly-cloudy-night"
    return kind


def aqi_info(aqi: Optional[float]) -> tuple[str, str]:
    if aqi is None:
        return ("暂无数据", "#8b99a8")
    for limit, label, color in AQI_LEVELS:
        if aqi <= limit:
            return (label, color)
    return ("严重污染", "#b45b5b")


def wind_label(degrees: Optional[float]) -> str:
    if degrees is None:
        return "—"
    names = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]
    idx = int((float(degrees) % 360) / 45.0 + 0.5) % 8
    return names[idx]


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


@dataclass
class CurrentWeather:
    temp: int
    feels: int
    code: int
    is_day: bool
    humidity: int
    wind_speed: float
    wind_dir: float
    pressure: float
    precip: float
    aqi: Optional[int]
    pm25: Optional[float]


@dataclass
class HourlyWeather:
    time: datetime
    temp: int
    code: int
    is_day: bool
    precip_prob: int
    wind_speed: float
    wind_dir: float
    aqi: Optional[int]


@dataclass
class DailyWeather:
    day: date
    code: int
    tmax: int
    tmin: int
    feels_max: int
    feels_min: int
    precip_prob: int
    wind_max: float
    wind_dir: float
    uv: float
    sunrise: str
    sunset: str
    aqi: Optional[int]


@dataclass
class Weather:
    city: str
    admin1: str
    country: str
    latitude: float
    longitude: float
    elevation: float
    updated: datetime
    fetched_at: datetime
    current: CurrentWeather
    hours: list[HourlyWeather] = field(default_factory=list)
    days: list[DailyWeather] = field(default_factory=list)
    stale: bool = False
    note: str = ""

    @property
    def condition(self) -> str:
        return weather_info(self.current.code)[0]

    @property
    def today(self) -> Optional[DailyWeather]:
        return self.days[0] if self.days else None


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _get_json(url: str, params: dict[str, Any], api_key: str = "") -> dict[str, Any]:
    url = (url or "").strip()
    params = dict(params)
    if api_key:
        params["apikey"] = api_key
    query = urllib.parse.urlencode(params, doseq=True)
    separator = "&" if "?" in url else "?"
    req = urllib.request.Request(f"{url}{separator}{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        payload = resp.read()
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict) or data.get("error"):
        raise RuntimeError(data.get("reason", "接口返回异常"))
    return data


def _num(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        out = float(value)
        if math.isnan(out):
            return default
        return out
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 0) -> int:
    return int(round(_num(value, default)))


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _parse(
    forecast: dict[str, Any],
    air: Optional[dict[str, Any]],
    location: dict[str, Any],
    fetched_at: Optional[datetime] = None,
) -> Weather:
    cur = forecast["current"]
    hourly = forecast["hourly"]
    daily = forecast["daily"]

    current_dt = datetime.fromisoformat(cur["time"])
    start = current_dt.replace(minute=0, second=0, microsecond=0)

    aqi_hourly: dict[datetime, Optional[int]] = {}
    aqi_current: Optional[int] = None
    pm25_current: Optional[float] = None
    if air:
        ac = air.get("current") or {}
        aqi_current = _int(ac["us_aqi"]) if ac.get("us_aqi") is not None else None
        pm25_current = _num(ac["pm2_5"]) if ac.get("pm2_5") is not None else None
        ah = air.get("hourly") or {}
        for stamp, value in zip(ah.get("time", []), ah.get("us_aqi", [])):
            try:
                aqi_hourly[datetime.fromisoformat(stamp)] = None if value is None else _int(value)
            except ValueError:
                continue

    times = [datetime.fromisoformat(t) for t in hourly["time"]]
    hours: list[HourlyWeather] = []
    for idx, stamp in enumerate(times):
        if stamp < start:
            continue
        if len(hours) >= 24:
            break
        hours.append(
            HourlyWeather(
                time=stamp,
                temp=_int(hourly["temperature_2m"][idx]),
                code=_int(hourly["weather_code"][idx]),
                is_day=bool(hourly["is_day"][idx]),
                precip_prob=_int((hourly.get("precipitation_probability") or [0] * len(times))[idx]),
                wind_speed=_num((hourly.get("wind_speed_10m") or [0] * len(times))[idx]),
                wind_dir=_num((hourly.get("wind_direction_10m") or [0] * len(times))[idx]),
                aqi=aqi_hourly.get(stamp),
            )
        )

    days: list[DailyWeather] = []
    for idx, stamp in enumerate(daily["time"]):
        day = date.fromisoformat(stamp)
        day_aqi: Optional[int] = None
        values = [v for t, v in aqi_hourly.items() if t.date() == day and v is not None]
        if values:
            day_aqi = max(values)
        sunrise = str(daily.get("sunrise", [""] * len(daily["time"]))[idx] or "")
        sunset = str(daily.get("sunset", [""] * len(daily["time"]))[idx] or "")
        days.append(
            DailyWeather(
                day=day,
                code=_int(daily["weather_code"][idx]),
                tmax=_int(daily["temperature_2m_max"][idx]),
                tmin=_int(daily["temperature_2m_min"][idx]),
                feels_max=_int((daily.get("apparent_temperature_max") or daily["temperature_2m_max"])[idx]),
                feels_min=_int((daily.get("apparent_temperature_min") or daily["temperature_2m_min"])[idx]),
                precip_prob=_int((daily.get("precipitation_probability_max") or [0] * len(daily["time"]))[idx]),
                wind_max=_num((daily.get("wind_speed_10m_max") or [0] * len(daily["time"]))[idx]),
                wind_dir=_num((daily.get("wind_direction_10m_dominant") or [0] * len(daily["time"]))[idx]),
                uv=_num((daily.get("uv_index_max") or [0] * len(daily["time"]))[idx]),
                sunrise=sunrise[11:16] if len(sunrise) >= 16 else sunrise,
                sunset=sunset[11:16] if len(sunset) >= 16 else sunset,
                aqi=day_aqi,
            )
        )

    current = CurrentWeather(
        temp=_int(cur["temperature_2m"]),
        feels=_int(cur.get("apparent_temperature", cur["temperature_2m"])),
        code=_int(cur["weather_code"]),
        is_day=bool(cur.get("is_day", 1)),
        humidity=_int(cur.get("relative_humidity_2m", 0)),
        wind_speed=_num(cur.get("wind_speed_10m", 0)),
        wind_dir=_num(cur.get("wind_direction_10m", 0)),
        pressure=_num(cur.get("surface_pressure", 0)),
        precip=_num(cur.get("precipitation", 0)),
        aqi=aqi_current if aqi_current is not None else aqi_hourly.get(start),
        pm25=pm25_current,
    )

    return Weather(
        city=str(location.get("name") or "未知"),
        admin1=str(location.get("admin1") or ""),
        country=str(location.get("country") or ""),
        latitude=float(location["latitude"]),
        longitude=float(location["longitude"]),
        elevation=_num(forecast.get("elevation", 0)),
        updated=current_dt,
        fetched_at=fetched_at or datetime.now(),
        current=current,
        hours=hours,
        days=days,
    )


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


def _location_matches(a: dict[str, Any], b: dict[str, Any]) -> bool:
    try:
        return abs(float(a["latitude"]) - float(b["latitude"])) < 0.05 and abs(
            float(a["longitude"]) - float(b["longitude"])
        ) < 0.05
    except (KeyError, TypeError, ValueError):
        return False


def _save_cache(forecast: dict[str, Any], air: Optional[dict[str, Any]], location: dict[str, Any]) -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "saved": datetime.now().isoformat(timespec="seconds"),
            "location": location,
            "forecast": forecast,
            "air": air,
        }
        tmp = CACHE_FILE.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        tmp.replace(CACHE_FILE)
    except OSError:
        pass


def load_cached(location: dict[str, Any]) -> Optional[Weather]:
    path = CACHE_FILE if CACHE_FILE.exists() else LEGACY_CACHE_FILE
    try:
        with path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        cached_location = payload.get("location") or {}
        if not _location_matches(cached_location, location):
            return None
        saved = datetime.fromisoformat(payload["saved"])
        weather = _parse(payload["forecast"], payload.get("air"), cached_location, fetched_at=saved)
        weather.stale = True
        weather.note = "缓存"
        return weather
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def fetch_weather(location: dict[str, Any], api: Optional[dict[str, Any]] = None) -> Weather:
    """Fetch current conditions, 24 hours and 7 days.

    Raises if the network request fails and no cache is available.  A stale
    cache is returned (``stale=True``) when the network is down.
    """
    api = api or DEFAULT_API
    forecast_url = (api.get("forecast_url") or FORECAST_URL).strip()
    air_url = (api.get("air_url") or "").strip()
    api_key = (api.get("api_key") or "").strip()
    lat, lon = float(location["latitude"]), float(location["longitude"])
    forecast_params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "current": (
            "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,"
            "precipitation,weather_code,cloud_cover,surface_pressure,"
            "wind_speed_10m,wind_direction_10m"
        ),
        "hourly": (
            "temperature_2m,apparent_temperature,precipitation_probability,"
            "weather_code,wind_speed_10m,wind_direction_10m,is_day"
        ),
        "daily": (
            "weather_code,temperature_2m_max,temperature_2m_min,"
            "apparent_temperature_max,apparent_temperature_min,sunrise,sunset,"
            "uv_index_max,precipitation_probability_max,"
            "wind_speed_10m_max,wind_direction_10m_dominant"
        ),
        "timezone": "auto",
        "forecast_days": 7,
    }
    air_params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "current": "us_aqi,pm2_5,pm10,european_aqi",
        "hourly": "us_aqi,pm2_5",
        "timezone": "auto",
        "forecast_days": 7,
    }

    air_result: dict[str, Any] = {}
    air_thread: threading.Thread | None = None
    if air_url:
        def _fetch_air() -> None:
            try:
                air_result["data"] = _get_json(air_url, air_params, api_key)
            except Exception:
                pass

        air_thread = threading.Thread(target=_fetch_air, daemon=True)
        air_thread.start()

    try:
        forecast = _get_json(forecast_url, forecast_params, api_key)
    except Exception:
        cached = load_cached(location)
        if cached is not None:
            return cached
        raise

    air: Optional[dict[str, Any]] = None
    if air_thread is not None:
        air_thread.join(timeout=TIMEOUT + 1)
        air = air_result.get("data")

    _save_cache(forecast, air, location)
    return _parse(forecast, air, location)


def search_cities(
    query: str,
    count: int = 6,
    api: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    query = query.strip()
    if not query:
        return []
    api = api or DEFAULT_API
    geocode_url = (api.get("geocode_url") or GEOCODE_URL).strip()
    data = _get_json(
        geocode_url,
        {"name": query, "count": count, "language": "zh", "format": "json"},
        (api.get("api_key") or "").strip(),
    )
    results = data.get("results") or []
    out: list[dict[str, Any]] = []
    for item in results:
        out.append(
            {
                "name": item.get("name") or query,
                "admin1": item.get("admin1") or "",
                "country": item.get("country") or "",
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "timezone": item.get("timezone") or "",
            }
        )
    return out
