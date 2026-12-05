"""Location agent: travel time from a hotel to every requested place, with provider fallback."""
from .. import config
from ..tools import maps, transit
from .common import log, finish

CHAIN = {"google": ["google", "osm", "estimate"], "osm": ["osm", "estimate"], "estimate": ["estimate"]}


def _with_fallback(state, notes, fn):
    chain = CHAIN.get(state.get("provider") or config.get("MAPS_PROVIDER", "estimate"), ["estimate"])
    last = "unknown"
    for provider in chain:
        for _ in range(2):
            try:
                if provider in state.get("fail", []):
                    raise RuntimeError("simulated outage")
                return fn(provider), provider
            except Exception as exc:
                last = type(exc).__name__
        notes.append(f"{provider} maps failed twice ({last}). Trying the next option.")
    raise RuntimeError("all map providers failed")


def locate_places(state):
    """Best effort: places that can't be found are left for run() to ask the user about."""
    req, coords = state["request"], dict(state.get("coords", {}))
    for place in req["places"]:
        if place not in coords:
            try:
                point, _ = _with_fallback(state, [], lambda p: maps.geocode(place, req["city"], p))
            except RuntimeError:
                continue
            if point:
                coords[place] = point
    return coords


def _transit(state, hotel, notes):
    if config.get("DATA_MODE", "sample") != "live":
        return None
    try:
        if "transit" in state.get("fail", []):
            raise RuntimeError("simulated outage")
        listed = transit.from_listing(hotel.get("nearby_places"))
        if listed:  # already in the search results: no extra request needed
            return listed
        return transit.nearby([hotel["lat"], hotel["lng"]])
    except Exception as exc:
        notes.append(f"Public transport lookup failed for {hotel['name']} ({type(exc).__name__}).")
        return None


def run(state):
    req, hid, notes = state["request"], state["current"]["arg"], []
    hotel = next(h for h in state["pool"] if h["id"] == hid)
    coords, result, used = dict(state.get("coords", {})), {}, None
    for place in req["places"]:
        if place not in coords:
            point, provider = _with_fallback(state, notes, lambda p: maps.geocode(place, req["city"], p))
            if point is None:
                hint = f" Offline mode knows: {', '.join(maps.sample_data()['places'])}." if provider == "estimate" else ""
                return {"status": "need_info", "asked": "places", "coords": coords,
                        "question": f"I couldn't find '{place}'. Which places should I use instead?{hint}",
                        "trace": log(state, "Location", f"Could not locate '{place}'.")}
            coords[place] = point
        result[place], used = _with_fallback(
            state, notes, lambda p: maps.travel([hotel["lat"], hotel["lng"]], coords[place], p))
    stops = _transit(state, hotel, notes)
    provider_failed = any("maps failed" in n for n in notes)
    summary = ", ".join(f"{p} {v['minutes']} min" for p, v in result.items())
    trace = state.get("trace", []) + [{"agent": "Location", "message": m} for m in [*notes, f"{hotel['name']}: {summary}"]]
    out = {"coords": coords, "travel": {**state.get("travel", {}), hid: result},
           "transit": {**state.get("transit", {}), hid: stops}, "tasks": finish(state, summary), "trace": trace}
    if provider_failed:
        out["provider"] = used  # adapt: stop retrying a provider that is down
    return out
