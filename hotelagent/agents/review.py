"""Review agent: retrieves evidence with RAG and judges it. Every finding must cite a retrieved chunk."""
import json

from .. import llm
from ..rag import Index
from ..tools import hotels
from .common import finish

TOPICS = {
    "noise": ("noisy loud noise construction party music quiet sleep", ["noisy", "loud", "construction"]),
    "cleanliness": ("dirty stains bathroom clean spotless rooms", ["dirty", "stain", "smell", "unclean", "filthy"]),
    "wifi": ("wifi internet disconnecting fast barely worked", ["barely", "disconnect", "slow"]),
    "refunds": ("refund cancel cancellation refused policy", ["refused", "no refund"]),
}


def judge_rules(evidence):
    return [{"topic": topic, "ref": e["ref"], "text": e["text"]}
            for topic, items in evidence.items() for e in items
            if "#review" in e["ref"] and any(w in e["text"].lower() for w in TOPICS[topic][1])]


def judge_llm(evidence):
    chunks = {e["ref"]: e["text"] for items in evidence.values() for e in items}
    if not chunks:
        return []
    got = llm.ask_json(
        "From these hotel text chunks, list guest COMPLAINTS only, using only chunks whose id contains '#review'. "
        f"Return a JSON list of {{\"topic\": one of {list(TOPICS)}, \"ref\": chunk id}}.\n{json.dumps(chunks)}")
    if not isinstance(got, list):
        return None
    # grounding check: discard anything that cites a chunk we did not retrieve
    return [{"topic": f["topic"], "ref": f["ref"], "text": chunks[f["ref"]]} for f in got
            if isinstance(f, dict) and f.get("ref") in chunks and "#review" in f["ref"] and f.get("topic") in TOPICS]


def run(state):
    req, hid = state["request"], state["current"]["arg"]
    hotel = next(h for h in state["pool"] if h["id"] == hid)
    trace = list(state.get("trace", []))
    try:
        if "reviews" in state.get("fail", []):
            raise RuntimeError("simulated outage")
        hotel = hotels.details(hotel, req)  # only does a live lookup when needed
    except Exception as exc:
        trace.append({"agent": "Review", "message": f"{hotel['name']}: detail lookup failed ({type(exc).__name__}). Using the text already held."})
    # the agent chooses what to look for based on the user's needs and the hotel's own claims
    topics = ["cleanliness", "refunds"]
    if req.get("quiet") or "quiet" in hotel["claims"]:
        topics.insert(0, "noise")
    if "wifi" in req.get("amenities", []):
        topics.append("wifi")
    index = Index(hotel)
    evidence = {t: index.search(TOPICS[t][0], k=4) for t in topics}
    findings = judge_llm(evidence)
    if findings is None:
        findings = judge_rules(evidence)
    findings = list({f["ref"]: f for f in findings}.values())
    flagged = {f["ref"] for f in findings}
    positives = {e["ref"]: e for items in evidence.values() for e in items
                 if "#review" in e["ref"] and e["ref"] not in flagged}
    analysis = {"complaints": findings, "positives": list(positives.values())[:2],
                "review_count": len(hotel["reviews"])}
    trace.append({"agent": "Review", "message": f"{hotel['name']}: searched {', '.join(topics)}. {len(findings)} complaint(s) in {len(hotel['reviews'])} reviews."})
    return {"pool": [hotel if h["id"] == hid else h for h in state["pool"]],
            "reviews": {**state.get("reviews", {}), hid: analysis},
            "tasks": finish(state, f"{len(findings)} complaint(s)"), "trace": trace}
