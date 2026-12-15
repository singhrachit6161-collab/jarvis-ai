"""Weather from Open-Meteo (free, no API key)."""

from __future__ import annotations

import time
from typing import Any

import httpx

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WMO = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Heavy freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Rain showers", 81: "Heavy rain showers", 82: "Violent rain showers",
    85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm", 96: "Thunderstorm with hail",
    99: "Severe thunderstorm with hail",
}
ICONS = {0: "☀", 1: "🌤", 2: "⛅", 3: "☁", 45: "🌫", 48: "🌫", 95: "⛈", 96: "⛈", 99: "⛈"}


class WeatherError(Exception):
    pass


class WeatherService:
    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout
        self._geo_cache: dict[str, dict[str, Any]] = {}
        self._cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}

    def geocode(self, city: str) -> dict[str, Any]:
        key = city.strip().lower()
        if key in self._geo_cache:
            return self._geo_cache[key]
        try:
            r = httpx.get(GEOCODE_URL, params={"name": city, "count": 1, "language": "en"}, timeout=self.timeout)
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise WeatherError(f"Weather service unreachable ({exc.__class__.__name__}).") from None
        results = r.json().get("results") or []
        if not results:
            raise WeatherError(f"I couldn't find a place called '{city}'.")
        loc = results[0]
        self._geo_cache[key] = loc
        return loc

    def current(self, city: str, units: str = "metric", max_age: float = 600) -> dict[str, Any]:
        cache_key = (city.lower(), units)
        if cache_key in self._cache and time.time() - self._cache[cache_key][0] < max_age:
            return self._cache[cache_key][1]
        loc = self.geocode(city)
        params = {
            "latitude": loc["latitude"], "longitude": loc["longitude"], "timezone": "auto",
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
            "forecast_days": 3,
        }
        if units == "imperial":
            params.update(temperature_unit="fahrenheit", wind_speed_unit="mph")
        try:
            r = httpx.get(FORECAST_URL, params=params, timeout=self.timeout)
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise WeatherError(f"Weather service unreachable ({exc.__class__.__name__}).") from None
        data = r.json()
        cur, daily = data["current"], data["daily"]
        code = int(cur["weather_code"])
        t_unit = "°F" if units == "imperial" else "°C"
        result = {
            "place": ", ".join(x for x in (loc.get("name"), loc.get("admin1"), loc.get("country")) if x),
            "temperature": round(cur["temperature_2m"]),
            "feels_like": round(cur["apparent_temperature"]),
            "humidity": cur["relative_humidity_2m"],
            "wind": round(cur["wind_speed_10m"]),
            "wind_unit": "mph" if units == "imperial" else "km/h",
            "unit": t_unit,
            "condition": WMO.get(code, "Unknown"),
            "icon": ICONS.get(code, "🌧" if 51 <= code <= 82 else "❄" if 71 <= code <= 86 else "☁"),
            "forecast": [
                {"date": d, "max": round(mx), "min": round(mn), "rain_chance": p, "condition": WMO.get(int(c), "")}
                for d, mx, mn, p, c in zip(
                    daily["time"], daily["temperature_2m_max"], daily["temperature_2m_min"],
                    daily["precipitation_probability_max"], daily["weather_code"],
                )
            ],
            "source": "Open-Meteo (live)",
        }
        self._cache[cache_key] = (time.time(), result)
        return result

    def describe(self, city: str, units: str = "metric") -> str:
        w = self.current(city, units)
        today = w["forecast"][0] if w["forecast"] else None
        text = (
            f"[Live data from Open-Meteo] {w['place']}: {w['condition']}, {w['temperature']}{w['unit']} "
            f"(feels like {w['feels_like']}{w['unit']}), humidity {w['humidity']}%, wind {w['wind']} {w['wind_unit']}."
        )
        if today:
            text += f" Today: high {today['max']}{w['unit']}, low {today['min']}{w['unit']}, rain chance {today['rain_chance']}%."
        return text
