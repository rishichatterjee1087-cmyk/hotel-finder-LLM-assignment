"""Tool 5: public transport connectivity.

Uses the Google Hotels listing data when present, otherwise OpenStreetMap via free Overpass servers.
"""
import hashlib
import json
import re

import requests

from .. import config
from . import maps

SERVERS = ["https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter"]


def _fetch(query):
    cache = config.ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    path = cache / ("transit-" + hashlib.sha1(query.encode()).hexdigest() + ".json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    for i, url in enumerate(SERVERS):
        try:
            reply = requests.post(url, data={"data": query}, headers=maps.UA, timeout=30)
            reply.raise_for_status()
            data = reply.json()
            path.write_text(json.dumps(data), encoding="utf-8")
            return data
        except (requests.RequestException, ValueError):
            if i == len(SERVERS) - 1:
                raise


def nearby(point):
    lat, lng = point
    query = (f'[out:json][timeout:25];('
             f'node["highway"="bus_stop"](around:1000,{lat},{lng});'
             f'node["railway"~"^(station|tram_stop)$"](around:5000,{lat},{lng}););out body;')
    stops = {"bus": [], "rail": []}
    for node in _fetch(query).get("elements", []):
        tags = node.get("tags", {})
        metres = round(maps.estimate(point, [node["lat"], node["lon"]])["km"] / 1.35 * 1000)  # straight line
        kind = "bus" if tags.get("highway") == "bus_stop" else "rail"
        stops[kind].append((metres, tags.get("name:en") or tags.get("name") or "unnamed"))
    return {kind: sorted(found) for kind, found in stops.items()}


def _minutes(text):
    hours, mins = re.search(r"(\d+)\s*hr", text or ""), re.search(r"(\d+)\s*min", text or "")
    return (int(hours[1]) * 60 if hours else 0) + (int(mins[1]) if mins else 0)


def from_listing(places):
    """Public transport time to the airport, plus any station or bus stop listed as nearby."""
    info = {"airport": None, "minutes": None, "stations": []}
    for place in places or []:
        name = place.get("name", "")
        for way in place.get("transportations", []):
            if "airport" in name.lower() and way.get("type") == "Public transport" and info["minutes"] is None:
                info.update(airport=name, minutes=_minutes(way.get("duration")))
            if re.search(r"metro|station|bus|tram", name, re.I) and way.get("type") == "Walking":
                info["stations"].append(f"{name} ({way.get('duration')} walk)")
    return info if info["minutes"] or info["stations"] else None


def rating(stops):
    """Listing data: Good if a station is walkable or the airport is within 45 min by public transport,
    Fair within 75 min. Map data: Good if rail within 1 km, Fair if a bus stop within 500 m."""
    if "stations" in stops:
        if stops["stations"] or (stops["minutes"] or 999) <= 45:
            return "Good"
        return "Fair" if stops["minutes"] <= 75 else "Weak"
    if stops["rail"] and stops["rail"][0][0] <= 1000:
        return "Good"
    if stops["bus"] and stops["bus"][0][0] <= 500:
        return "Fair"
    return "Weak"


def describe(stops):
    """Plain-language summary. Distances are straight-line; no timetables are checked."""
    if stops is None:
        return "Public transport: could not be checked."
    if "stations" in stops:
        parts = [f"walkable: {', '.join(stops['stations'][:3])}"] if stops["stations"] else []
        if stops["minutes"]:
            parts.append(f"{stops['minutes']} min to {stops['airport']} by public transport")
        return f"Public transport: {rating(stops)}. " + "; ".join(parts) + " (Google Hotels listing data)."
    parts = []
    if stops["bus"]:
        metres, name = stops["bus"][0]
        parts.append(f"{len(stops['bus'])} bus stop(s) within 1 km, nearest {name} at about {metres} m")
    else:
        parts.append("no bus stop mapped within 1 km")
    if stops["rail"]:
        metres, name = stops["rail"][0]
        parts.append(f"nearest rail/metro/tram stop {name} at about {metres / 1000:.1f} km")
    else:
        parts.append("no rail, metro or tram stop mapped within 5 km")
    return (f"Public transport: {rating(stops)}. " + "; ".join(parts)
            + " (straight-line, OpenStreetMap, no timetables).")
