"""Advisor agent: turns the ranked shortlist into a recommendation tied to the user's needs."""
import json

from .. import llm, ranking
from .common import log


def facts(state):
    req = state["request"]
    return {"what_the_user_said_about_their_needs": req.get("needs", ""),
            "budget_total_inr": req["budget"],
            "weights": ranking.weights(req.get("priority"), req.get("budget_tight"), req.get("no_transport")),
            "ranked_hotels": [{
                "rank": i, "name": r["name"], "total_inr": r["best"]["total"], "site": r["best"]["site"],
                "guest_rating": r["rating"], "score": r["score"],
                "drive_minutes": {p: t["minutes"] for p, t in r["travel"].items()},
                "public_transport": r.get("stop_lines", []), "warnings": r["warnings"][:4],
            } for i, r in enumerate(state["results"], 1)]}


def template(state):
    """Recommendation built only from computed values, used when no language model is available."""
    results = state["results"]
    top = results[0]
    minutes = lambda r: sum(t["minutes"] for t in r["travel"].values()) / len(r["travel"])
    cheapest, closest = min(results, key=lambda r: r["best"]["total"]), min(results, key=minutes)
    lines = [f"**My recommendation: {top['name']}** at ₹{top['best']['total']:,}, about {minutes(top):.0f} min drive. "
             f"It scored highest ({top['score']}/100) for what you told me matters."]
    if cheapest["id"] != top["id"]:
        lines.append(f"- **To save money:** {cheapest['name']}, ₹{cheapest['best']['total']:,} "
                     f"(₹{top['best']['total'] - cheapest['best']['total']:,} less).")
    if closest["id"] != top["id"]:
        lines.append(f"- **To be closer:** {closest['name']}, about {minutes(closest):.0f} min drive, "
                     f"₹{closest['best']['total']:,}.")
    if top["warnings"]:
        lines.append(f"- **Check before booking:** {'; '.join(top['warnings'][:3])}.")
    return "\n".join(lines)


def with_llm(state):
    got = llm.ask_json(
        "You are advising a traveller. Using ONLY the facts in this JSON, recommend the rank 1 hotel, explain why "
        "it fits their needs, give one or two alternatives with the trade-off, and say what to check before booking. "
        "Do not add any fact that is not in the JSON. Under 150 words, markdown with short bullets. "
        "Return JSON {\"advice\": string}.\n" + json.dumps(facts(state), ensure_ascii=False))
    advice = got.get("advice") if isinstance(got, dict) else None
    # grounding check: the advice has to be about the hotel we actually ranked first
    top = state["results"][0]["name"]
    return advice if isinstance(advice, str) and top.split()[0].lower() in advice.lower() else None


def run(state):
    advice, how = with_llm(state), "Gemini, limited to the shortlist facts"
    if not advice:
        advice, how = template(state), "computed values"
    return {"advice": advice, "trace": log(state, "Advisor", f"Wrote a recommendation using {how}.")}
