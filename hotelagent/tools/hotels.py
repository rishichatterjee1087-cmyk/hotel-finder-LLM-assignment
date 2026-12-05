"""Tool 1: hotel search. 'sample' reads synthetic data, 'live' calls SerpApi's Google Hotels engine."""
import hashlib, json, time
import requests
from .. import config
from . import costs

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


def _offers(entries, fallback_link, times, setup):
    """Turn price entries into offers for the whole group per night (times = number of rooms)."""
    out = []
    for o in entries:
        nightly = (o.get("rate_per_night") or {}).get("extracted_lowest")
        if nightly:
            out.append({"site": o.get("source", "Google Hotels"), "per_night": nightly * times, "setup": setup(nightly),
                        "covers_party": True, "taxes_included": None, "tax_percent": 0, "refundable": None,
                        "link": o.get("link") or fallback_link})
    return out


def _layouts(req):
    """(guests per search, rooms needed, label). Groups are priced both as one unit and as separate rooms."""
    guests, count = req["guests"], costs.rooms(req)
    layouts = []
    if guests <= 2 or req.get("rooms") in (None, 1):
        layouts.append((guests, 1, lambda n: f"one booking for {guests} guest(s)"))
    if guests > 2 and count > 1:
        layouts.append((2, count, lambda n: f"{count} rooms x ₹{n:,} per night, each priced for 2 guests"))
    return layouts


def _live(req):
    # search around the places the user cares about (max 2, to save quota), then city-wide
    near = [f"hotels near {place}, {req['city']}" for place in req.get("places", [])[:2]]
    found = {}
    for index, (guests, count, setup) in enumerate(_layouts(req)):
        # the second layout only repeats the nearby searches, to save quota
        for query in near if index else [*near, f"hotels in {req['city']}"]:
            params = {**_base_params(req), "q": query, "adults": guests}
            for p in _cached_get(params).get("properties", []):
                gps, name = p.get("gps_coordinates"), p.get("name")
                offers = _offers(p.get("prices") or [], p.get("link", ""), count, setup) or _offers(
                    [{"rate_per_night": p.get("rate_per_night")}], p.get("link", ""), count, setup)
                if not gps or not offers:
                    continue
                hotel = found.setdefault(name, {
                    "id": "s" + hashlib.md5(name.encode()).hexdigest()[:8], "name": name, "city": req["city"],
                    "lat": gps["latitude"], "lng": gps["longitude"], "rating": p.get("overall_rating", 0),
                    "amenities": [a.lower() for a in p.get("amenities", [])], "claims": [],
                    "description": p.get("description", ""), "policy": "", "reviews": [], "offers": [],
                    "tokens": {}, "nearby_places": p.get("nearby_places", []),
                    "images": [i["thumbnail"] for i in p.get("images", []) if i.get("thumbnail")][:4]})
                if str(guests) not in hotel["tokens"]:
                    hotel["tokens"][str(guests)] = {"token": p.get("property_token"), "query": query}
                    hotel["offers"] += offers
    return list(found.values())


def details(hotel, req):
    """Live mode only: per-site prices for each room layout, plus review text, for one examined hotel."""
    if config.get("DATA_MODE", "sample") != "live" or not hotel.get("tokens"):
        return hotel
    offers, token = [], None
    for guests, count, setup in _layouts(req):
        known = hotel["tokens"].get(str(guests))
        if not known:
            continue
        token = known["token"]
        info = _cached_get({**_base_params(req), "q": known["query"], "adults": guests, "property_token": token})
        offers += _offers(info.get("featured_prices", []) + info.get("prices", []), "", count, setup)
    revs = _cached_get({"engine": "google_hotels_reviews", "property_token": token, "hl": "en"}) if token else {}
    unique = {(o["site"], o["per_night"], o["setup"]): o for o in offers}
    return {**hotel, "offers": list(unique.values()) or hotel["offers"],
            "reviews": [r["snippet"] for r in revs.get("reviews", []) if r.get("snippet")][:15]}


def search(req):
    if config.get("DATA_MODE", "sample") == "live":
        return _live(req)
    return [h for h in sample_data()["hotels"] if h["city"] == req["city"].lower()]
