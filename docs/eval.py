"""Runs the evaluation scenarios and saves real results and traces to docs/assets/results.json.

    python docs/eval.py          offline scenarios (sample data, no keys, no network)
    python docs/eval.py live     two live conversations using ONLY saved SerpApi responses
                                 (uses the Gemini key and OpenStreetMap services; never calls SerpApi)
"""
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

DOCS = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("EVAL_ROOT", DOCS.parent))
LIVE = "live" in sys.argv[1:]
if LIVE:
    os.environ.update(DATA_MODE="live", MAPS_PROVIDER="osm")
    from dotenv import dotenv_values
    for key, value in dotenv_values(DOCS.parent / ".env").items():
        if key.startswith("GEMINI") and value:
            os.environ[key] = value
    os.environ["SERPAPI_KEY"] = ""
else:
    os.environ.update(DATA_MODE="sample", MAPS_PROVIDER="estimate", GEMINI_API_KEY="")
sys.path.insert(0, str(ROOT))

from hotelagent import config, graph, llm  # noqa: E402
from hotelagent.agents import intake, review  # noqa: E402
from hotelagent.tools import hotels, report  # noqa: E402

# approved PDFs go under docs/ so an evaluation run never overwrites the user's export
report.config = SimpleNamespace(ROOT=DOCS / "_out", get=config.get)
(DOCS / "_out").mkdir(exist_ok=True)
OUT = DOCS / "assets" / ("live.json" if LIVE else "results.json")
OUT.parent.mkdir(exist_ok=True)

FULL = ("Goa, 12-15 Jan, 2 people, under 15,000, close to Baga Beach and Fort Aguada, "
        "need wifi and breakfast, quiet, flexible budget, balanced ranking")


def snapshot(state, label):
    return {"step": label, "status": state.get("status"), "asked": state.get("asked"),
            "question": state.get("question", ""), "options": [o["label"] for o in state.get("options", [])],
            "request": state.get("request"), "advice": state.get("advice", ""),
            "results": [{"name": r["name"], "total": r["best"]["total"], "site": r["best"]["site"],
                         "score": r["score"], "transport": r["transport"],
                         "travel": {p: t["minutes"] for p, t in r["travel"].items()},
                         "warnings": r["warnings"], "per_night": r["per_night"], "setup": r["best"].get("setup", ""),
                         "features": r["features"], "stop_lines": r.get("stop_lines", []),
                         "offers": len(r["offers"]), "photos": len(r.get("images", []))}
                        for r in state.get("results", [])],
            "rejected": [{"name": r["name"], "reasons": r["reasons"]} for r in state.get("rejected", [])],
            "nearby": state.get("nearby", []), "tasks": state.get("tasks", []),
            "trace": state.get("trace", [])}


class Run:
    def __init__(self, start=None):
        self.state, self.steps = dict(start or {}), []

    def do(self, label, fn, *args):
        began = time.time()
        before = len(self.state.get("trace", []))
        self.state = fn(self.state, *args)
        snap = snapshot(self.state, label)
        snap["seconds"] = round(time.time() - began, 2)
        snap["new_trace"] = self.state.get("trace", [])[before:]
        self.steps.append(snap)
        return self.state

    def say(self, text):
        return self.do(f"User: {text}", graph.send, text)


def scenarios():
    out = {}

    r = Run(); r.say(FULL); out["full"] = r.steps

    r = Run()
    for text in ["I want to stay in Goa near Baga Beach", "12 Jan", "3 nights", "2", "15000",
                 "my budget is tight and I really care about public transport"]:
        r.say(text)
    out["incomplete"] = r.steps

    r = Run(); r.say(FULL); r.say("raise the budget to 20000"); r.say("actually 12-17 Jan, budget 30000")
    out["changing"] = r.steps

    r = Run(); s = r.say(FULL.replace("15,000", "2000"))
    if s.get("options"):
        r.do(f"User picks: {s['options'][0]['label']}", graph.choose, s["options"][0])
    out["impossible"] = r.steps

    r = Run({"fail": ["search"]}); s = r.say(FULL)
    r.do("User unticks the failure and retries", graph.choose, s["options"][0])
    out["search_fail"] = r.steps

    r = Run({"provider": "google", "fail": ["google", "osm"]}); r.say(FULL); out["maps_fail"] = r.steps

    r = Run({"fail": ["reviews"]}); r.say(FULL); out["review_fail"] = r.steps

    r = Run(); r.say(FULL.replace("Fort Aguada", "Narnia Castle")); r.say("Fort Aguada and Baga Beach")
    out["unknown_place"] = r.steps

    r = Run(); r.say("Mumbai, 12-15 Jan, 2 people, under 15000, close to Juhu, flexible budget, balanced")
    out["unsupported_city"] = r.steps

    r = Run(); s = r.say(FULL)
    r.do("User removes the top hotel", graph.exclude, s["results"][0]["id"])
    r.do("User approves the new top hotel", graph.approve, [r.state["results"][0]["id"]])
    out["approval"] = r.steps

    base = "Goa, 12-15 Jan, 2 people, budget 12000, close to Baga Beach, balanced, "
    for name, phrase in [("tight", "tight budget"), ("flexible", "flexible budget")]:
        r = Run(); r.say(base + phrase); out[name] = r.steps

    r = Run(); r.say("Goa, 12-15 Jan, 2 people, budget 15000, close to Baga Beach, need pool and gym, flexible budget, balanced")
    out["missing_features"] = r.steps

    r = Run(); r.say("goa i plan to visit colva and benaulim beach by car so they should be close. for 4 people i want to "
                     "spend not more than 8000 a night. i need wifi and breakfast. location and rating is a must")
    r.say("from 12 jan for 4 days"); out["nightly"] = r.steps

    r = Run(); r.say("goa near baga beach, 8000 a night for 4 days. 4 people. dont need public transport have own car. "
                     "need good location and rating. location and rating matter")
    r.say("25-28 jan"); out["own_car"] = r.steps

    r = Run(); r.say("Goa, 12-15 Jan, 2 people, budget 30000, close to Cabo de Rama Fort, flexible budget, balanced")
    out["widen"] = r.steps

    r = Run(); s = r.say("Goa, 12-15 Jan, 2 people, budget 30000, close to Baga Beach, flexible budget, balanced")
    for order in ("price", "rating", "location"):
        r.do(f"User re-ranks by {order}", graph.choose, {"label": order, "change": {"priority": order}})
    out["rerank"] = r.steps
    return out


def retrieval_check():
    """Every synthetic hotel: are the planted complaints found, and is anything else flagged?"""
    data = hotels.sample_data()["hotels"]
    words = {"construction": "noise", "Party music": "noise", "dirty": "cleanliness",
             "Wifi barely": "wifi", "refused a refund": "refunds"}
    planted = found = false = 0
    missed = []
    for h in data:
        truth = {f"{h['name']}#review{i + 1}" for i, text in enumerate(h["reviews"]) if any(w in text for w in words)}
        state = {"request": {"quiet": True, "amenities": ["wifi"]}, "pool": [h],
                 "current": {"id": "review:x", "arg": h["id"]}, "tasks": [{"id": "review:x"}]}
        flagged = {f["ref"] for f in review.run(state)["reviews"][h["id"]]["complaints"]}
        planted += len(truth); found += len(truth & flagged); false += len(flagged - truth)
        missed += sorted(truth - flagged)
    return {"hotels": len(data), "planted": planted, "found": found, "false_positives": false, "missed": missed}


def parser_check():
    """How far the offline Intake agent gets on casual phrasings (Gemini is not used here)."""
    cases = [
        ("Goa 12-15 Jan 2 people under 15000", {"city": "goa", "guests": 2, "budget": 15000, "check_out": "2027-01-15"}),
        ("goa from 12th jan to 15th jan", {"check_in": "2027-01-12", "check_out": "2027-01-15"}),
        ("3 nights from 12 jan in goa", {"check_in": "2027-01-12", "check_out": "2027-01-15"}),
        ("budget 15k, just me", {"budget": 15000, "guests": 1}),
        ("we are 4 adults and need a pool", {"guests": 4, "amenities": ["pool"]}),
        ("close to Baga Beach and Fort Aguada", {"places": ["baga beach", "fort aguada"]}),
        ("2000 per night, 12-15 jan", {"budget": 6000}),
        ("me and my friend", {"guests": 2}),
        ("next weekend in goa", {"city": "goa", "check_in": "2026-12-12"}),
        ("January 12 to January 15", {"check_in": "2027-01-12", "check_out": "2027-01-15"}),
        ("can spend around fifteen thousand", {"budget": 15000}),
        ("a couple, 1.5 lakh budget", {"guests": 2, "budget": 150000}),
    ]
    rows = []
    for text, want in cases:
        got = intake.run({"message": text})["request"]
        ok = all(got.get(k) == v for k, v in want.items())
        rows.append({"text": text, "ok": ok, "got": {k: got.get(k) for k in want}})
    return rows


def preference_probe():
    """Is a preference that the model returns kept or dropped? And is 'own car' read correctly?"""
    kept = []
    for text in ["Goa, 12-15 Jan, 2 people, budget 15000, close to Baga Beach",
                 "I am a student, I do not have a car and I am trying hard to save money",
                 "we want somewhere with a great rating",
                 "I would love to be within walking distance of the beach"]:
        got = intake.drop_unstated({"priority": "transport", "budget_tight": True}, text)
        kept.append({"text": text, "priority_kept": "priority" in got, "tight_kept": "budget_tight" in got})
    car = [{"text": t, "expected": want, "transport_zeroed": bool(intake.transport_wish({}, t).get("no_transport"))}
           for t, want in [("we have our own car", True), ("I do not have a car", False),
                           ("i don't have my own car", False), ("we are not travelling by car", False),
                           ("we don't need wifi. we have our own car", True),
                           ("we don't need breakfast but we have our own car", True),
                           ("no problem with money and we have our own car", True)]]
    return {"kept": kept, "car": car}


def live():
    blocked = []

    def saved_only(params):  # replaces the networked call: saved responses only, whatever their age
        import hashlib
        path = ROOT / ".cache" / (hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest() + ".json")
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        blocked.append(params.get("engine"))
        raise RuntimeError("no saved response (SerpApi calls are disabled for this run)")

    hotels._cached_get = saved_only
    r = Run()
    r.say("i want a hotel near dubai academic city, need wifi")
    s = r.say("27-28 jan, 2 people, budget 13000, dubai")
    s = r.say("I am a student visiting a university there, I do not have a car and I am trying hard to save money")
    if s["status"] == "need_choice" and s.get("asked") in ("priority", "budget_tight"):
        r.do("User picks: Decide from my budget answer", graph.choose, s["options"][-1])
    dubai, first = r.steps, len(blocked)
    r = Run()
    s = r.say("Goa, 25 to 28 jan, 4 people, 8000 a night, close to Colva Beach, need wifi and breakfast, "
              "we have our own car, location and rating matter most")
    return {"steps": dubai, "goa": r.steps, "blocked_serpapi_calls": len(blocked), "blocked_in_dubai": first,
            "llm_last_error": llm.last_error}


result = live() if LIVE else {"scenarios": scenarios(), "retrieval": retrieval_check(), "parser": parser_check(),
                              "probe": preference_probe()}
OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")

for name, steps in ({"dubai": result["steps"], "goa": result["goa"]} if LIVE else result["scenarios"]).items():
    print(f"=== {name}")
    for s in steps:
        print(f"- {s['step'][:80]} -> {s['status']} {s['asked'] or ''} ({s['seconds']} s)")
        for x in s["results"]:
            print(f"    {x['score']} {x['name']} {x['total']} {x['travel']} {x['setup']}")
        for x in s["rejected"]:
            print(f"    REJ {x['name']}: {x['reasons']}"[:220])
        if s["options"]:
            print("    options", s["options"])
        if s["request"] and s["request"].get("note"):
            print("    note", s["request"]["note"])
        for t in s["new_trace"]:
            print(f"      [{t['agent']}] {t['message'][:150]}".replace("\n", " "))
        if s["advice"]:
            print("    ADVICE:", s["advice"][:600])
        if s["tasks"]:
            print("    reused:", sum(t["note"].startswith("reused") for t in s["tasks"]),
                  "skipped:", sum(t["status"] == "skipped" for t in s["tasks"]), "tasks:", len(s["tasks"]))
if LIVE:
    print("blocked", result["blocked_serpapi_calls"], "llm", result["llm_last_error"])
else:
    print(result["retrieval"])
    for row in result["parser"]:
        print(row)
    print(result["probe"])
