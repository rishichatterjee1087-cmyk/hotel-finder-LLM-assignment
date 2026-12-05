"""LangGraph wiring. The planner routes dynamically; the graph stops whenever it needs the user."""
from typing import Any, TypedDict

from langgraph.graph import StateGraph, START, END

from .agents import intake, planner, search, location, review, critic, advisor
from .agents.common import log
from .tools import report


class State(TypedDict, total=False):
    action: str
    message: str
    request: dict
    asked: Any
    status: str
    question: str
    options: list
    tasks: list
    current: Any
    pool: Any
    coords: dict
    travel: dict
    transit: dict
    nearby: list
    advice: str
    stops: dict
    reviews: dict
    results: list
    rejected: list
    excluded: list
    approved: list
    provider: Any
    fail: list
    pdf: str
    trace: list


def finalise(state):
    picks = [r for r in state.get("results", []) if r["id"] in state.get("approved", [])]
    if state.get("status") != "need_approval" or not picks:
        return {"trace": log(state, "Planner", "Nothing approved, so nothing was exported.")}
    path = report.write_pdf(state["request"], picks)
    return {"status": "done", "pdf": path, "question": "",
            "trace": log(state, "Planner", f"You approved {len(picks)} hotel(s). PDF written.")}


def build():
    g = StateGraph(State)
    for name, node in [("intake", intake.run), ("planner", planner.run), ("search", search.run),
                       ("location", location.run), ("review", review.run), ("critic", critic.run),
                       ("advisor", advisor.run), ("stations", location.station_distances),
                       ("finalise", finalise)]:
        g.add_node(name, node)
    g.add_conditional_edges(START, lambda s: s["action"],
                            {"message": "intake", "replan": "planner", "approve": "finalise"})
    g.add_conditional_edges("intake", lambda s: "planner" if s["status"] == "planning" else END, ["planner", END])
    route = {"search": "search", "locate": "location", "review": "review", "critic": "critic"}
    g.add_conditional_edges("planner", lambda s: route[s["current"]["kind"]] if s["current"] else END,
                            [*route.values(), END])
    for name in ("search", "location", "review"):
        g.add_conditional_edges(name, lambda s: "planner" if s["status"] == "running" else END, ["planner", END])
    g.add_conditional_edges("critic", lambda s: {"running": "planner", "planning": "planner", "need_approval": "stations"}.get(s["status"], END),
                            ["planner", "stations", END])
    g.add_edge("stations", "advisor")
    g.add_edge("advisor", END)
    g.add_edge("finalise", END)
    return g.compile()


GRAPH = build()


def _run(state):
    return GRAPH.invoke(state, {"recursion_limit": 500})


# ---- actions the user can take ----
def send(state, text):
    return _run({**state, "action": "message", "message": text})


def choose(state, option):
    request = {**state["request"], **option["change"]}
    extra = {"fail": []} if option.get("clear_failures") else {}
    if set(option["change"]) & {"quiet", "amenities"}:
        extra["reviews"] = {}
    if state.get("asked") in ("budget_tight", "priority") and (question := intake.preference_question(request)):
        return {**state, **question, "request": request, "trace": log(state, "You", f"Chose: {option['label']}")}
    return _run({**state, **extra, "request": request, "asked": None, "status": "planning", "action": "replan",
                 "trace": log(state, "You", f"Chose: {option['label']}")})


def exclude(state, hotel_id):
    name = next(r["name"] for r in state["results"] if r["id"] == hotel_id)
    return _run({**state, "excluded": state.get("excluded", []) + [hotel_id], "status": "planning",
                 "action": "replan", "trace": log(state, "You", f"Removed {name}.")})


def approve(state, ids):
    return _run({**state, "approved": ids, "action": "approve"})
