"""Intake agent: natural language -> structured request, plus follow-up questions."""
import json
import re
from datetime import date, timedelta

from .. import llm, ranking
from ..tools import costs
from .common import log

REQUIRED = {"city": "City", "check_in": "Check-in date (e.g. 12 Jan)",
            "check_out": "Check-out date, or number of nights", "guests": "Number of guests",
            "budget": "Budget in rupees (total, or an amount per night)",
            "places": "Places you want to be close to"}


def checklist(req, missing):
    """What we already have and what is still needed, as bullet points."""
    shown = {"city": lambda v: v.title(), "check_in": str, "check_out": str, "guests": str,
             "budget": lambda v: f"₹{v:,}", "places": lambda v: ", ".join(p.title() for p in v)}
    have = [f"- ✅ {REQUIRED[f].split(' (')[0].split(',')[0]}: {shown[f](req[f])}" for f in REQUIRED if req.get(f)]
    need = [f"- ❌ {REQUIRED[f]}" for f in missing]
    parts = (["**What I have:**", *have, ""] if have else []) + ["**Still needed:**", *need, "",
             "You can send them all in one message."]
    return "\n".join(parts)


AMENITIES = ["wifi", "breakfast", "pool", "parking", "gym", "ac"]
CITIES = ["goa", "mumbai", "delhi", "jaipur", "bengaluru", "pune", "udaipur", "manali", "hyderabad", "chennai", "dubai", "sharjah"]
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
GOA_TOWNS = r"\b(madgaon|margao|panjim|panaji|calangute|candolim|baga|anjuna|palolem|cabo de rama)\b"
DATES = (rf"\b\d{{1,2}}(?:st|nd|rd|th)?(?:\s*(?:-|–|to)\s*\d{{1,2}}(?:st|nd|rd|th)?)?\s*{MON}\b"
         r"|\d{4}-\d{2}-\d{2}")


def places_in(t):
    """Every 'near X and Y' phrase, ignoring dates and amounts typed next to place names."""
    t = re.sub(DATES, ",", t)
    found = []
    for chunk in re.split(r"\b(?:close to|near(?:by| to)?|next to)\b", t)[1:]:
        chunk = re.split(r"[.;]|\b(?:under|below|budget|within|need|with|for \d|preferably|balanced|flexible|tight|public transport|rs)\b|\d{3,}"
                         r"|\d+\s*(?:people|persons?|guests?|adults?|nights?|days?)", chunk)[0]
        found += [p.strip(" ,") for p in re.split(r",|\band\b|&", chunk) if p.strip(" ,")]
    return list(dict.fromkeys(found))


def _date(day, month):
    d = date(date.today().year, MONTHS[month], int(day))
    return d if d >= date.today() else d.replace(year=d.year + 1)


def rules(text, req, asked):
    """Offline parser. Handles common phrasings only; Gemini handles free-form text."""
    t = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower().replace("₹", " rs "))
    out = {}
    city = next((c for c in CITIES if re.search(rf"\b{c}\b", t)), None)
    if city:
        out["city"] = city
    elif not req.get("city") and re.search(GOA_TOWNS, t):
        out["city"] = "goa"
    start = end = None
    try:
        if m := re.search(rf"\b(\d{{1,2}})\s*(?:-|–|to)\s*(\d{{1,2}})\s*{MON}", t):
            start, end = _date(m[1], m[3]), _date(m[2], m[3])
        elif m := re.findall(r"\d{4}-\d{2}-\d{2}", t):
            start = date.fromisoformat(m[0])
            end = date.fromisoformat(m[1]) if len(m) > 1 else None
        elif m := re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*{MON}", t):
            start = _date(*m[0])
            end = _date(*m[1]) if len(m) > 1 else None
    except ValueError:
        start = end = None
    nights = re.search(r"(\d+)\s*(?:nights?|days?)", t)
    if start:
        # a single date answering the check-out question is the check-out date
        out["check_out" if asked == "check_out" and not end else "check_in"] = start.isoformat()
    if not end and nights and (start or req.get("check_in")):
        end = (start or date.fromisoformat(req["check_in"])) + timedelta(days=int(nights[1]))
    if end:
        out["check_out"] = end.isoformat()
    if m := re.search(r"(\d+)\s*(?:people|persons?|guests?|adults?|of us)", t):
        out["guests"] = int(m[1])
    elif re.search(r"\b(solo|just me|alone)\b", t):
        out["guests"] = 1
    if m := re.search(r"(?:under|below|budget(?: is| of| to)?|maximum|upto|up to|\brs\.?)\s*(?:rs\.?\s*)?(\d+(?:\.\d+)?)(k\b)?(?![\d.])(?!\s*(?:min|km|night|day))", t):
        out["budget"] = int(float(m[1]) * (1000 if m[2] else 1))
    if m := re.search(r"(\d+)(k\b)?\s*(?:rs\s*|rupees\s*)?(?:per|a|each)\s*night", t):
        # a nightly amount is for the whole group; turn it into a total once the dates are known
        first = out.get("check_in") or req.get("check_in")
        last = out.get("check_out") or req.get("check_out")
        if first and last:
            out["budget"] = int(m[1]) * (1000 if m[2] else 1) * (date.fromisoformat(last) - date.fromisoformat(first)).days
    if m := re.search(r"(\d+)\s*rooms?\b", t):
        out["rooms"] = int(m[1])
    if m := re.search(r"within\s*(\d+)\s*min", t):
        out["max_minutes"] = int(m[1])
    if found := places_in(t):
        out["places"] = found
    amenities = set(req.get("amenities", []))
    for a in AMENITIES:
        if re.search(rf"\b(?:no|without|drop|remove|skip)\s+(?:the\s+)?{a}\b", t):
            amenities.discard(a)
        elif re.search(rf"\b{a}\b", t):
            amenities.add(a)
    if amenities != set(req.get("amenities", [])):
        out["amenities"] = sorted(amenities)
    if "quiet" in t or "peaceful" in t:
        out["quiet"] = not re.search(r"(no need|don't|dont|not).{0,15}(quiet|peaceful)", t)
    if re.search(r"(public transport|metro|transit|bus)\w* (matters|is important|access)|prioriti[sz]e (public transport|metro)", t):
        out["priority"] = "transport"
    elif re.search(r"cheap|save money|price matters", t):
        out["priority"] = "price"
    elif re.search(r"(location|distance|closeness|being near|being close) matters|closer", t):
        out["priority"] = "location"
    elif re.search(r"rating matters|best rated|quality matters", t):
        out["priority"] = "rating"
    if "priority" not in out and "balanced" in t:
        out["priority"] = "balanced"
    if (stated := parse_tight(t)) is not None and re.search(r"budget|money", t):
        out["budget_tight"] = stated
    # a bare reply to the question we just asked
    if asked and asked not in out:
        if asked in ("budget", "guests") and "rooms" not in out and (m :=re.fullmatch(r"\D{0,4}(\d+)(k\b)?\D{0,12}", t.strip())):
            out[asked] = int(m[1]) * (1000 if m[2] else 1)
        elif asked == "places" and not out:
            out["places"] = [p.strip() for p in re.split(r",|\band\b", t) if p.strip()]
        elif asked == "city" and not out:
            out["city"] = "goa" if re.search(GOA_TOWNS, t) else t.strip()
    return out


def with_llm(text, req, asked):
    got = llm.ask_json(
        f"Today is {date.today()}. Extract changes to a hotel search from the user message.\n"
        f"Current request: {json.dumps(req)}\nQuestion just asked about field: {asked}\nUser message: {text!r}\n"
        "Return a JSON object with ONLY the fields the message sets or changes: city (lowercase), "
        "check_in, check_out (YYYY-MM-DD, future), guests (int), rooms (int), budget (total INR int for the whole stay), places (full list, lowercase), "
        f"amenities (full resulting list from {AMENITIES}), quiet (bool), max_minutes (int), "
        "priority ('balanced', or factors from location, price, rating, transport joined by '>' most important first, only if the user states a preference), budget_tight (bool), needs (one sentence summarising the traveller's situation). If the user describes their situation, infer priority and budget_tight from it (for example no car means transport matters; a student saving money means a tight budget), but only when the message supports it. Never guess dates, budget amounts or places. Never invent values.")
    if not isinstance(got, dict):
        return None
    return {k: v for k, v in got.items() if v not in (None, "", []) or k == "amenities"}


def problems(req):
    if req.get("check_in") and req["check_in"] < date.today().isoformat():
        return "check_in", "That check-in date is in the past. What date do you mean?"
    if req.get("check_in") and req.get("check_out") and req["check_out"] <= req["check_in"]:
        return "check_out", "Check-out must be after check-in. When do you check out?"
    missing = [field for field in REQUIRED if not req.get(field)]
    if missing:
        return missing[0], checklist(req, missing)
    stay = (date.fromisoformat(req["check_out"]) - date.fromisoformat(req["check_in"])).days
    rooms = costs.rooms(req)
    per_night = req["budget"] / stay / rooms
    if per_night < 500:
        return "budget", (f"₹{req['budget']} total ÷ {stay} nights ÷ {rooms} room(s) is about ₹{per_night:.0f} "
                          f"per room per night, which is unlikely to work ({req['guests']} guests). "
                          "Give a higher total, an amount 'per night', or say how many rooms you want.")
    return None


PRIORITY_QUESTION = ("**Which matters most to you: location, price, rating or public transport?** Pick a button, "
                     "type an order such as 'transport, then price', or describe what you need.")
FACTOR_GUIDE = ("I rank hotels on five things:\n"
                "- **Location:** drive time to your places\n"
                "- **Price:** how far under budget it is\n"
                "- **Rating:** guest rating\n"
                "- **Public transport:** how well connected it is\n"
                "- **Complaints:** problems found in reviews (these lower the score)\n\n")
BUDGET_QUESTION = (FACTOR_GUIDE + "**Tell me about your trip and what matters most to you**, in your own words. "
                   "For example: *'I'm a student with no car and money is tight'*.\n\nOr just answer: is your budget tight?")
BUDGET_OPTIONS = [("Yes, budget is tight", True), ("No, budget is flexible", False)]
PRIORITY_OPTIONS = [("Being close to my places", "location"), ("Lowest price", "price"),
                    ("Best ratings", "rating"), ("Public transport", "transport"), ("Decide from my budget answer", "balanced")]


def parse_tight(text, answering=False):
    t = text.lower()
    if re.search(r"flexible|not (a )?(big )?(problem|issue|concern)|not tight|money is no|doesn'?t matter", t):
        return False
    if re.search(r"tight|on a budget|big (problem|concern)|limited budget", t):
        return True
    if answering and re.match(r"\s*(yes|yeah|yep|y)\b", t):
        return True
    if answering and re.match(r"\s*(no|nope|nah|n)\b", t):
        return False
    return None


BUDGET_PHRASES = (r"(my )?(budget|money)( is|'s)?( a| very| really| quite| not| no)*( big)? "
                  r"(tight|flexible|problem|issue|concern|object|limited)|(tight|flexible|limited)( on)? (budget|money)|on a budget")


def preference_rules(text, asked):
    """Offline reading of an answer to a preference question. Can fill both preferences at once."""
    found = {}
    tight = parse_tight(text, answering=asked == "budget_tight")
    if tight is not None:
        found["budget_tight"] = tight
    priority = ranking.parse_priority(re.sub(BUDGET_PHRASES, "", text.lower()))
    if priority:
        found["priority"] = priority
    return found


def preference_question(req):
    """The next question about preferences that is still unanswered, or None."""
    if req.get("budget_tight") is None:
        field, question, options = "budget_tight", BUDGET_QUESTION, BUDGET_OPTIONS
    elif not req.get("priority"):
        field, question, options = "priority", PRIORITY_QUESTION, PRIORITY_OPTIONS
    else:
        return None
    return {"status": "need_choice", "asked": field, "question": question,
            "options": [{"label": label, "change": {field: value}} for label, value in options]}


def run(state):
    req, asked = dict(state.get("request", {})), state.get("asked")
    text = state.get("message", "")
    answering = asked in ("budget_tight", "priority")
    short = answering and len(text.split()) <= 5
    direct = preference_rules(text, asked) if short else {}
    if direct:  # a short, clear answer needs no language model
        found, how = direct, "your answer"
    else:
        found, how = with_llm(text, req, asked), "Gemini"
    if found is None:
        found, how = rules(text, req, asked), "offline rules"
        if llm.available():
            how += f" (Gemini failed: {llm.last_error})"
        if answering:
            found.update(preference_rules(text, asked))
    if answering and not short:
        found.setdefault("needs", text)  # keep the user's own words for the recommendation
    changed = {k for k, v in found.items() if req.get(k) != v}
    req.update(found)
    trace = log(state, "Intake", f"Parsed with {how}: {found or 'nothing new'}")
    out = {"request": req, "message": ""}
    # invalidate only the cached work this change makes stale
    if changed & {"city", "check_in", "check_out", "guests"}:
        out.update(pool=None, travel={}, reviews={}, excluded=[])
    if changed & {"places", "city"}:
        out.update(pool=None, travel={}, coords={}, transit={})
    if changed & {"quiet", "amenities"}:
        out["reviews"] = {}
    issue = problems(req)
    preference = None if issue else preference_question(req)
    if preference:
        out.update(preference)
        trace = trace + [{"agent": "Intake", "message": f"Asking before ranking: {preference['question']}"}]
    elif issue:
        out.update(status="need_info", asked=issue[0], question=issue[1])
        trace = trace + [{"agent": "Intake", "message": f"Needs clarification: {issue[1]}"}]
    else:
        out.update(status="planning", asked=None, question="")
    return {**out, "trace": trace}
