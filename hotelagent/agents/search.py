"""Search agent: finds candidate hotels and handles search failures."""
from .. import config
from ..tools import hotels
from .common import log, finish
from .location import locate_places


def run(state):
    req = state["request"]
    for _ in range(2):
        try:
            if "search" in state.get("fail", []):
                raise RuntimeError("simulated search outage")
            pool = hotels.search(req)
            break
        except Exception as exc:
            error = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
    else:
        return {"status": "need_choice", "tasks": finish(state, error, "failed"),
                "options": [{"label": "Try the search again", "change": {}, "clear_failures": True}],
                "question": f"Hotel search failed twice ({error}). What should I do?",
                "trace": log(state, "Search", f"Failed twice: {error}. Asking you.")}
    mode = config.get("DATA_MODE", "sample")
    if not pool:
        hint = " Sample data only covers Goa." if mode != "live" else ""
        return {"status": "need_info", "asked": "city", "pool": None,
                "question": f"I found no hotels in {req['city']}.{hint} Which city?",
                "trace": log(state, "Search", "No hotels found.")}
    return {"pool": pool, "coords": locate_places(state), "tasks": finish(state, f"{len(pool)} hotels"),
            "trace": log(state, "Search", f"Found {len(pool)} hotels ({mode} data).")}
