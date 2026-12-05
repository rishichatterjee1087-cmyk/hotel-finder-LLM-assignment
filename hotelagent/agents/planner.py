"""Planner: owns the task list and its dependencies, and decides what runs next."""
from ..tools import costs, maps

BATCH = 6
DEFAULT_MAX_MINUTES = 60  # "close to" needs a limit even if the user gives none


def limit(req):
    return req.get("max_minutes") or DEFAULT_MAX_MINUTES


def task(kind, arg=None, deps=()):
    return {"id": f"{kind}:{arg}" if arg else kind, "kind": kind, "arg": arg,
            "deps": list(deps), "status": "pending", "note": ""}


def add_batch(tasks, ids):
    for hid in ids:
        tasks.append(task("locate", hid, ["search"]))
        tasks.append(task("review", hid, [f"locate:{hid}"]))
    critic = next(t for t in tasks if t["kind"] == "critic")
    critic.update(status="pending", deps=[t["id"] for t in tasks if t["kind"] == "review"])
    # keep the critic last, so one pass over the list can resolve its cached or skipped dependencies first
    tasks.remove(critic)
    tasks.append(critic)


def new_plan(state):
    tasks = [task("search"), task("critic", deps=["search"])]
    if state.get("pool") is not None:
        tasks[0].update(status="done", note="reused earlier results")
    return tasks


def amenities(hotel):
    text = " ".join(hotel["amenities"])
    found = set(hotel["amenities"])
    for name, words in {"wifi": ["wi-fi", "wifi"], "breakfast": ["breakfast"], "pool": ["pool"],
                        "parking": ["parking"], "gym": ["fitness", "gym"],
                        "ac": ["air condition", "air-condition"]}.items():
        if any(w in text for w in words):
            found.add(name)
    return found


def distance(state, hotel):
    """Rough total distance to the requested places, used only to decide what to examine first."""
    coords = state.get("coords", {})
    points = [coords[p] for p in state["request"]["places"] if p in coords]
    return sum(maps.estimate([hotel["lat"], hotel["lng"]], p)["km"] for p in points)


def eligible(state):
    """Hotels worth examining: they pass the filters that are cheap to check. Nearest first."""
    req, out = state["request"], []
    for h in state.get("pool") or []:
        if h["id"] in state.get("excluded", []):
            continue
        best = costs.price_offers(h, req)[0]
        if best["total"] <= req["budget"] and set(req.get("amenities", [])) <= amenities(h):
            out.append((distance(state, h), best["total"], h["id"]))
    return [row[-1] for row in sorted(out)]


def run(state):
    trace = list(state.get("trace", []))
    if state.get("status") == "planning":
        tasks = new_plan(state)
        trace.append({"agent": "Planner", "message": "Made a new plan. Cached results are reused where still valid."})
        extra = {"results": [], "rejected": [], "options": [], "question": "", "pdf": "", "advice": ""}
    else:
        tasks, extra = [dict(t) for t in state["tasks"]], {}
    by_id = {t["id"]: t for t in tasks}
    # once search is done, expand the plan with the first batch of hotels
    if by_id["search"]["status"] == "done" and not any(t["kind"] == "locate" for t in tasks):
        ids = eligible(state)[:BATCH]
        if ids:
            add_batch(tasks, ids)
            by_id = {t["id"]: t for t in tasks}
            trace.append({"agent": "Planner", "message": f"Added location and review tasks for {len(ids)} hotels."})
    current = None
    for t in tasks:
        if t["status"] != "pending" or any(by_id[d]["status"] not in ("done", "skipped") for d in t["deps"]):
            continue
        cache = {"locate": "travel", "review": "reviews"}.get(t["kind"])
        if cache and t["arg"] in state.get(cache, {}):
            t.update(status="done", note="reused cached result")
            continue
        if t["kind"] == "review" and any(
                v["minutes"] > limit(state["request"]) for v in state.get("travel", {}).get(t["arg"], {}).values()):
            t.update(status="skipped", note="too far, no need to read reviews")
            continue
        current = t
        break
    return {**extra, "tasks": tasks, "current": current, "status": "running", "trace": trace}
