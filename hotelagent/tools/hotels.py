"""Tool 1: hotel search. 'sample' reads synthetic data, 'live' calls SerpApi's Google Hotels engine."""
import hashlib, json, time
import requests
from .. import config

URL = "https://serpapi.com/search.json"


def sample_data():
    return json.loads((config.ROOT / "data" / "sample_hotels.json").read_text(encoding="utf-8"))


def _cached_get(params):
    cache = config.ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    path = cache / (hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest() + ".json")
    if path.exists() and time.time() - path.stat().st_mtime < 12 * 3600:  # prices go stale
        return json.loads(path.read_text(encoding="utf-8"))
    reply = requests.get(URL, params={**params, "api_key": config.get("SERPAPI_KEY")}, timeout=40)
    if reply.status_code != 200:  # never put the request URL (it holds the key) in an error
        raise RuntimeError(f"SerpApi returned HTTP {reply.status_code}")
    path.write_text(reply.text, encoding="utf-8")
    return reply.json()


def _base_params(req):
    return {"engine": "google_hotels", "q": f"hotels in {req['city']}", "check_in_date": req["check_in"],
            "check_out_date": req["check_out"], "adults": req["guests"], "currency": "INR", "gl": "in", "hl": "en"}


def _live(req):
    # search around the places the user cares about (max 2, to save quota), then city-wide
    queries = [f"hotels near {place}, {req['city']}" for place in req.get("places", [])[:2]]
    found = {}
    for query in [*queries, f"hotels in {req['city']}"]:
        for p in _cached_get({**_base_params(req), "q": query}).get("properties", []):
            found.setdefault(p.get("name"), p)
    hotels = []
    for name, p in found.items():
        gps, nightly = p.get("gps_coordinates"), (p.get("rate_per_night") or {}).get("extracted_lowest")
        if not gps or not nightly:
            continue
        offers = [{"site": o.get("source", "unknown"), "per_night": o["rate_per_night"]["extracted_lowest"],
                   "taxes_included": None, "tax_percent": 0, "refundable": None, "link": o.get("link") or p.get("link", "")}
                  for o in p.get("prices", []) if (o.get("rate_per_night") or {}).get("extracted_lowest")]
        offers = offers or [{"site": "Google Hotels", "per_night": nightly, "taxes_included": None,
                             "tax_percent": 0, "refundable": None, "link": p.get("link", "")}]
        hotels.append({"id": "s" + hashlib.md5(name.encode()).hexdigest()[:8], "name": name, "city": req["city"], "lat": gps["latitude"],
                       "lng": gps["longitude"], "rating": p.get("overall_rating", 0),
                       "amenities": [a.lower() for a in p.get("amenities", [])], "claims": [],
                       "description": p.get("description", ""), "policy": "", "reviews": [],
                       "offers": offers, "token": p.get("property_token"),
                       "nearby_places": p.get("nearby_places", [])})
    return hotels


def details(hotel, req):
    """Live mode only: fetch per-site prices and review text for one shortlisted hotel (2 searches)."""
    if config.get("DATA_MODE", "sample") != "live" or not hotel.get("token"):
        return hotel
    info = _cached_get({**_base_params(req), "property_token": hotel["token"]})
    offers = [{"site": o.get("source", "unknown"), "per_night": o["rate_per_night"]["extracted_lowest"],
               "taxes_included": None, "tax_percent": 0, "refundable": None, "link": o.get("link", "")}
              for o in info.get("featured_prices", []) + info.get("prices", [])
              if (o.get("rate_per_night") or {}).get("extracted_lowest")]
    revs = _cached_get({"engine": "google_hotels_reviews", "property_token": hotel["token"], "hl": "en"})
    return {**hotel, "offers": offers or hotel["offers"],
            "reviews": [r["snippet"] for r in revs.get("reviews", []) if r.get("snippet")][:15]}


def search(req):
    if config.get("DATA_MODE", "sample") == "live":
        return _live(req)
    return [h for h in sample_data()["hotels"] if h["city"] == req["city"].lower()]
