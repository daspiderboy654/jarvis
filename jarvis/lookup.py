"""Live information from free sources that need no account: weather, news headlines and Wikipedia."""
import ctypes
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from . import startup
from .toolkit import tool

SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
       82: "heavy showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms",
       96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def _get(url: str, **params) -> bytes:
    request = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                     headers={"User-Agent": "jarvis-voice-assistant/1.0"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return response.read()


def fahrenheit() -> bool:
    """Whether Windows is set to US measurements."""
    value = ctypes.create_unicode_buffer(8)
    ctypes.windll.kernel32.GetLocaleInfoEx(None, 0x0D, value, 8)
    return value.value == "1"


def forecast(place: str) -> dict | None:
    found = json.loads(_get("https://geocoding-api.open-meteo.com/v1/search", name=place, count=1)).get("results")
    if not found:
        return None
    units = {"temperature_unit": "fahrenheit", "wind_speed_unit": "mph"} if fahrenheit() else {}
    data = json.loads(_get(
        "https://api.open-meteo.com/v1/forecast", latitude=found[0]["latitude"], longitude=found[0]["longitude"],
        current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        hourly="temperature_2m,weather_code,precipitation_probability", timezone="auto", forecast_days=3, **units))
    return {**data, "place": found[0]["name"], "country": found[0].get("country", "")}


_home = {"town": None, "at": 0.0, "weather": None}


def home_weather() -> dict | None:
    """Weather where the user lives, at most 15 minutes old. None if he hasn't been told where that is."""
    town = startup.load("home_town", None)
    if not town:
        return None
    if _home["town"] != town or time.time() - _home["at"] > 900:
        data = forecast(town)
        if not data:
            return None
        now, days = data["current"], data["daily"]
        _home.update(town=town, at=time.time(), weather={
            "place": data["place"], "temperature": round(now["temperature_2m"]), "sky": SKY.get(now["weather_code"], "hard to read"),
            "feels": round(now["apparent_temperature"]), "high": round(days["temperature_2m_max"][0]),
            "low": round(days["temperature_2m_min"][0]), "rain": days["precipitation_probability_max"][0]})
    return _home["weather"]


@tool
def set_home_town(town: str) -> str:
    """Save where the user lives, for the weather in briefings and the command centre. Only when they have named the
    town themselves. Never guess: if they haven't said it, ask.

    Args:
        town: Town or city only, as the user said it.
    """
    data = forecast(town)
    if not data:
        return f"FAILED: no place called {town!r}."
    startup.save("home_town", town)
    return f"Home is {data['place']}, {data['country']}."


@tool
def get_weather(place: str = "") -> str:
    """Current weather, the next two days in three hour steps, and a three day forecast.

    Args:
        place: Town or city only, if the user names one. Leave empty for where they live. Never guess.
    """
    place = place or startup.load("home_town", "")
    if not place:
        return "FAILED: ask the user which town they are in, then save it with set_home_town."
    data = forecast(place)
    if not data:
        return f"FAILED: no place called {place!r}."
    now, days = data["current"], data["daily"]
    degrees, speed = ("°F", "mph") if fahrenheit() else ("°C", "km/h")
    lines = [f"{data['place']}, {data['country']} now: {now['temperature_2m']}{degrees}, feels like "
             f"{now['apparent_temperature']}{degrees}, {SKY.get(now['weather_code'], 'unknown sky')}, "
             f"wind {now['wind_speed_10m']} {speed}"]
    for i, day in enumerate(days["time"]):
        lines.append(f"{day}: {SKY.get(days['weather_code'][i], 'unknown')}, {days['temperature_2m_min'][i]} to "
                     f"{days['temperature_2m_max'][i]}{degrees}, {days['precipitation_probability_max'][i]}% chance of rain")
    hours = data["hourly"]
    coming = [i for i, t in enumerate(hours["time"]) if t > now["time"] and int(t[11:13]) % 3 == 0][:16]
    lines.append("By the hour: " + "; ".join(f"{hours['time'][i].replace('T', ' ')} {hours['temperature_2m'][i]:.0f}{degrees} "
                                             f"{SKY.get(hours['weather_code'][i], 'unknown')} {hours['precipitation_probability'][i]}% rain" for i in coming))
    return "\n".join(lines)


@tool
def get_news(topic: str = "") -> str:
    """Latest news headlines with their dates. Use it for current events, sport results and anything recent.

    Args:
        topic: What to search the news for. Leave empty for today's top stories.
    """
    region = {"hl": "en-GB", "gl": "GB", "ceid": "GB:en"}
    base = "https://news.google.com/rss"
    feed = ET.fromstring(_get(base + "/search", q=topic, **region) if topic else _get(base, **region))
    items = [f"{i.findtext('title')} ({(i.findtext('pubDate') or '')[5:16]})" for i in feed.iter("item")][:8]
    return "\n".join(items) or f"FAILED: no news about {topic!r}."


@tool
def look_up(subject: str) -> str:
    """Read the start of the best matching Wikipedia articles, for facts about people, places and things.

    Args:
        subject: What to look up, e.g. "current prime minister of Japan".
    """
    pages = json.loads(_get(
        "https://en.wikipedia.org/w/api.php", action="query", generator="search", gsrsearch=subject, gsrlimit=3,
        prop="extracts", exintro=1, explaintext=1, exchars=1200, exlimit=3, format="json")).get("query", {}).get("pages", {})
    found = sorted(pages.values(), key=lambda p: p["index"])
    text = "\n\n".join(f"{p['title']}: {re.sub(r'\s+', ' ', p.get('extract', ''))}" for p in found)
    return text or f"FAILED: nothing found about {subject!r}."


LOOKUP_TOOLS = [get_weather, set_home_town, get_news, look_up]
