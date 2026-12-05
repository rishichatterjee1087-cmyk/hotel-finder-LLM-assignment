"""Tool 2: geocoding and travel time. Providers: estimate (offline), google, osm."""
import math, time
import requests
from .. import config
from .hotels import sample_data

UA = {"User-Agent": "student-hotel-agent/0.1"}


def estimate(a, b):
    lat1, lng1, lat2, lng2 = map(math.radians, [*a, *b])
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    km = 2 * 6371 * math.asin(math.sqrt(h)) * 1.35  # 1.35 = rough road-vs-straight-line factor
    return {"km": round(km, 1), "minutes": round(km / 25 * 60), "source": "estimate (not real roads or traffic)"}


def geocode(place, city, provider):
    if provider == "google":
        r = requests.post("https://places.googleapis.com/v1/places:searchText", timeout=20,
                          headers={"X-Goog-Api-Key": config.get("GOOGLE_MAPS_API_KEY"),
                                   "X-Goog-FieldMask": "places.location"},
                          json={"textQuery": f"{place}, {city}"})
        r.raise_for_status()
        found = r.json().get("places")
        loc = found[0]["location"] if found else None
        return [loc["latitude"], loc["longitude"]] if loc else None
    if provider == "osm":
        time.sleep(1.1)  # public Nominatim allows at most 1 request per second
        r = requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=20,
                         params={"q": f"{place}, {city}", "format": "json", "limit": 1})
        r.raise_for_status()
        found = r.json()
        return [float(found[0]["lat"]), float(found[0]["lon"])] if found else None
    return sample_data()["places"].get(place.lower())


def travel(a, b, provider):
    if provider == "google":
        point = lambda p: {"location": {"latLng": {"latitude": p[0], "longitude": p[1]}}}
        r = requests.post("https://routes.googleapis.com/directions/v2:computeRoutes", timeout=20,
                          headers={"X-Goog-Api-Key": config.get("GOOGLE_MAPS_API_KEY"),
                                   "X-Goog-FieldMask": "routes.duration,routes.distanceMeters"},
                          json={"origin": point(a), "destination": point(b), "travelMode": "DRIVE"})
        r.raise_for_status()
        route = r.json()["routes"][0]
        return {"km": round(route.get("distanceMeters", 0) / 1000, 1),
                "minutes": round(int(route["duration"].rstrip("s")) / 60), "source": "Google Routes"}
    if provider == "osm":
        r = requests.get(f"https://router.project-osrm.org/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}",
                         params={"overview": "false"}, headers=UA, timeout=20)
        r.raise_for_status()
        route = r.json()["routes"][0]
        return {"km": round(route["distance"] / 1000, 1), "minutes": round(route["duration"] / 60), "source": "OSRM"}
    return estimate(a, b)
