"""Critic: rejects hotels that fail the user's needs, asks for more candidates, or proposes trade-offs."""
from .. import ranking
from ..tools import costs, maps, transit
from . import planner
from .common import finish

WANTED = 5
MAX_EXAMINED = 12  # protects the search quota
RIGHT_BY_KM = 7    # estimated road distance that counts as "right by" a requested place
MAX_PINNED = 3


def assess(state):
    req, passed, rejected = state["request"], [], []
    for t in state["tasks"]:
        if t["kind"] != "locate":
            continue
        hid = t["arg"]
        hotel = next(h for h in state["pool"] if h["id"] == hid)
        travel = state["travel"][hid]
        analysis = state.get("reviews", {}).get(hid, {"complaints": [], "positives": [], "review_count": 0})
        offers = costs.price_offers(hotel, req)
        noise = [c for c in analysis["complaints"] if c["topic"] == "noise"]
        worst = max(v["minutes"] for v in travel.values())
        reasons, warnings = [], []
        if hid in state.get("excluded", []):
            reasons.append("you removed it")
        if offers[0]["total"] > req["budget"]:
            reasons.append(f"cheapest total ₹{offers[0]['total']} is over budget")
        if not set(req.get("amenities", [])) <= planner.amenities(hotel):
            reasons.append("missing a required amenity")
        if worst > planner.limit(req):
            whose = "your" if req.get("max_minutes") else "the default"
            reasons.append(f"{worst} min away, over {whose} {planner.limit(req)} min limit")
        if req.get("quiet") and len(noise) >= 2:
            claim = "the listing says quiet, but " if "quiet" in hotel["claims"] else ""
            reasons.append(f"{claim}{len(noise)} reviews report noise [{', '.join(n['ref'] for n in noise)}]")
        if not analysis["review_count"] and not reasons:
            warnings.append("no review text available, so claims are unverified")
        warnings += [f"{c['topic']} complaint [{c['ref']}]" for c in analysis["complaints"]]
        if offers[0].get("refundable") is False:
            warnings.append("cheapest rate is non-refundable")
        if offers[0].get("taxes_included") is None:
            warnings.append("tax inclusion unknown, so check the booking page")
        stops = state.get("transit", {}).get(hid)
        points, breakdown = ranking.score(req, offers[0]["total"], travel, hotel["rating"], stops,
                                          len(analysis["complaints"]))
        row = {"id": hid, "name": hotel["name"], "rating": hotel["rating"], "best": offers[0], "offers": offers,
               "travel": travel, "warnings": warnings,
               "transport": transit.describe(state["transit"][hid]) if state.get("transit", {}).get(hid) else
               "Public transport: not available (sample mode or lookup failed).", "reasons": reasons, "score": points, "breakdown": breakdown,
               "evidence": (analysis["complaints"] + analysis["positives"])[:4]}
        (rejected if reasons else passed).append(row)
    return sorted(passed, key=lambda r: -r["score"]), rejected


def relaxations(state, rejected):
    """Trade-offs computed from the data, for the user to choose from."""
    req, options = state["request"], []
    wanted = set(req.get("amenities", []))
    pool = [h for h in state.get("pool") or [] if h["id"] not in state.get("excluded", [])]
    price = {h["id"]: costs.price_offers(h, req)[0]["total"] for h in pool}
    over = [price[h["id"]] for h in pool if wanted <= planner.amenities(h) and price[h["id"]] > req["budget"]]
    if over:
        options.append({"label": f"Raise budget to ₹{min(over)}", "change": {"budget": min(over)}})
    for a in sorted(wanted):
        gain = sum(1 for h in pool if wanted - {a} <= planner.amenities(h)
                   and a not in planner.amenities(h) and price[h["id"]] <= req["budget"])
        if gain:
            options.append({"label": f"Drop '{a}' ({gain} more hotel(s))", "change": {"amenities": sorted(wanted - {a})}})
    times = [max(v["minutes"] for v in r["travel"].values()) for r in rejected]
    times = [m for m in times if m > planner.limit(req)]
    if times:
        options.append({"label": f"Allow up to {min(times)} min travel", "change": {"max_minutes": min(times)}})
    if req.get("quiet") and any("noise" in x for r in rejected for x in r["reasons"]):
        options.append({"label": "Accept some noise", "change": {"quiet": False}})
    return options


def right_by(state, hid):
    """Names of requested places this hotel is right next to."""
    hotel = next(h for h in state["pool"] if h["id"] == hid)
    return [p for p in state["request"]["places"] if p in state.get("coords", {})
            and maps.estimate([hotel["lat"], hotel["lng"]], state["coords"][p])["km"] <= RIGHT_BY_KM]


def shortlist(state, passed):
    """The best ranked hotels, plus any right by a requested place that ranked lower."""
    for row in passed:
        row["right_by"] = right_by(state, row["id"])
    pinned = [r for r in passed[WANTED:] if r["right_by"]]
    pinned.sort(key=lambda r: min(r["travel"][p]["minutes"] for p in r["right_by"]))
    return passed[:WANTED] + pinned[:MAX_PINNED]


def nearby_excluded(state):
    """The closest hotels that never got examined because of budget or amenities, and why."""
    req, out = state["request"], []
    if not state.get("coords"):
        return out
    for h in sorted(state.get("pool") or [], key=lambda h: planner.distance(state, h)):
        total = costs.price_offers(h, req)[0]["total"]
        missing = sorted(set(req.get("amenities", [])) - planner.amenities(h))
        reasons = ([f"₹{total:,} total, over your ₹{req['budget']:,} budget"] if total > req["budget"] else []) + (
            [f"listing doesn't show: {', '.join(missing)}"] if missing else [])
        if reasons:
            km = {p: maps.estimate([h["lat"], h["lng"]], c)["km"] for p, c in state["coords"].items() if p in req["places"]}
            out.append({"name": h["name"], "reasons": reasons, "km": km})
    close = [n for n in out if min(n["km"].values()) <= RIGHT_BY_KM]
    return out[:max(5, len(close))]  # never hide one that is right by a requested place


def run(state):
    passed, rejected = assess(state)
    trace = state.get("trace", []) + [{"agent": "Critic", "message": f"Rejected {r['name']}: {'; '.join(r['reasons'])}"} for r in rejected]
    examined = {t["arg"] for t in state["tasks"] if t["kind"] == "locate"}
    remaining = [i for i in planner.eligible(state) if i not in examined]
    shown = shortlist(state, passed)
    base = {"results": shown, "rejected": rejected, "nearby": nearby_excluded(state)}
    remaining = remaining[:max(0, MAX_EXAMINED - len(examined))]
    if len(passed) < WANTED and remaining:
        tasks = [dict(t) for t in state["tasks"]]
        more = remaining[:planner.BATCH]
        planner.add_batch(tasks, more)
        return {**base, "tasks": tasks, "trace": trace + [{"agent": "Critic", "message": f"Only {len(passed)} acceptable hotel(s). Sending the plan back to examine {len(more)} more."}]}
    base["tasks"] = finish(state, f"{len(passed)} passed, {len(rejected)} rejected")
    if not passed:
        options = relaxations(state, rejected)
        return {**base, "status": "need_choice", "options": options,
                "question": "Nothing meets all your requirements. Pick a trade-off, or type a change.",
                "trace": trace + [{"agent": "Critic", "message": "No hotel passes. Asking you to choose a trade-off."}]}
    return {**base, "status": "need_approval", "question": "Review the shortlist, remove any you dislike, or approve it.",
            "trace": trace + [{"agent": "Critic", "message": f"Shortlist of {len(shown)} ready for your approval."}]}
