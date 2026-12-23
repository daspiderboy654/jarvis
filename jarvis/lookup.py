"""Live information from free sources that need no account: weather, news headlines and Wikipedia."""
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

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


@tool
def get_weather(place: str) -> str:
    """Current weather and a three day forecast.

    Args:
        place: Town or city only, e.g. "London". Ask the user where they are if you don't know.
    """
    found = json.loads(_get("https://geocoding-api.open-meteo.com/v1/search", name=place, count=1)).get("results")
    if not found:
        return f"FAILED: no place called {place!r}."
    spot = found[0]
    data = json.loads(_get(
        "https://api.open-meteo.com/v1/forecast", latitude=spot["latitude"], longitude=spot["longitude"],
        current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        timezone="auto", forecast_days=3))
    now, days = data["current"], data["daily"]
    lines = [f"{spot['name']}, {spot.get('country', '')} now: {now['temperature_2m']}°C, feels like "
             f"{now['apparent_temperature']}°C, {SKY.get(now['weather_code'], 'unknown sky')}, "
             f"wind {now['wind_speed_10m']} km/h"]
    for i, day in enumerate(days["time"]):
        lines.append(f"{day}: {SKY.get(days['weather_code'][i], 'unknown')}, {days['temperature_2m_min'][i]} to "
                     f"{days['temperature_2m_max'][i]}°C, {days['precipitation_probability_max'][i]}% chance of rain")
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


LOOKUP_TOOLS = [get_weather, get_news, look_up]
