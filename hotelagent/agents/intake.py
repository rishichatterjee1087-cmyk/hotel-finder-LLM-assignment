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
    if req.get("nights") and not req.get("check_out"):
        have.append(f"- ✅ Length of stay: {req['nights']} nights")
    if req.get("budget_per_night"):
        have = [h for h in have if not h.startswith("- ✅ Budget")]
        total = f" (₹{req['budget']:,} for {req['nights']} nights)" if req.get("budget") else ""
        have.append(f"- ✅ Budget: ₹{req['budget_per_night']:,} per night{total}")
    parts = (["**What I have:**", *have, ""] if have else []) + ["**Still needed:**", *need, "",
             "You can send them all in one message."]
    return "\n".join(parts)


AMENITIES = ["wifi", "breakfast", "pool", "parking", "gym", "ac"]
CITIES = ["goa", "mumbai", "delhi", "jaipur", "bengaluru", "pune", "udaipur", "manali", "hyderabad", "chennai", "dubai", "sharjah"]
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
GOA_TOWNS = r"\b(madgaon|margao|panjim|panaji|calangute|candolim|baga|anjuna|palolem|cabo de rama|colva|benaulim)\b"
DATES = (rf"\b\d{{1,2}}(?:st|nd|rd|th)?(?:\s*(?:-|–|to)\s*\d{{1,2}}(?:st|nd|rd|th)?)?\s*{MON}\b"
         r"|\d{4}-\d{2}-\d{2}")


NIGHTLY = r"(\d+(?:\.\d+)?)\s*(k\b)?\s*(?:rs\.?|rupees|inr|bucks)?\s*(?:(?:per|a|each|every|/)\s*(?:night|day)|nightly)"
STAY = r"(\d+)[\s-]*(?:nights?|days?)\b"
# words that show the user actually said something about their priorities or how tight money is
PRIORITY_CUES = (r"(good|great|best|high) (location|rating|review|price)|matter|must|important|priorit|prefer|care|cheap|first|most|closer|no car|without a car|"
                 r"public transport|metro|best rated|quality")
TIGHT_CUES = r"tight|flexible|sav(e|ing)|cheap|student|afford|money|splurge|luxur|broke|low.?cost|on a budget"


NO_TRANSPORT = (r"(don'?t|do not|dont|no) need (for )?(any )?(public )?transport|own car|by car|self.?driv|"
                r"(i|we) have (a|our|my) car|rented car|public transport (is )?(not|isn'?t) (needed|important)")


NEGATION = (r"\b(no|not|don'?t|dont|without|never|can'?t|cannot|won'?t|aren'?t|isn'?t)\b"
            r"(\s+(have|having|has|got|own|a|an|the|my|our|any|be|to|going|travelling|traveling|coming|driving|with))*"
            r"\s*$")  # only filler words may sit between the negation and the car phrase


def says_no_transport_needed(text):
    """True if the user has a car or waves transport away, False if they deny having a car, else None."""
    t = text.lower()
    matches = list(re.finditer(NO_TRANSPORT, t))
    if any(not re.search(NEGATION, t[:m.start()]) for m in matches):
        return True
    return False if matches or re.search(r"\bno car\b", t) else None


def transport_wish(found, text):
    """Respect 'I have my own car': transport then counts for nothing."""
    wish = says_no_transport_needed(text)
    if wish:
        found["no_transport"] = True
        if found.get("priority"):
            rest = [f for f in found["priority"].split(">") if f != "transport"]
            found["priority"] = ">".join(rest) or "balanced"
    elif wish is False or "transport" in str(found.get("priority", "")):
        found["no_transport"] = False
    return found


MENTIONS = {"wifi": r"wi-?fi|internet", "breakfast": r"breakfast", "pool": r"\bpool|swim",
            "parking": r"parking|car park", "gym": r"\bgym|fitness", "ac": r"\bac\b|a/c|air.?con"}


def drop_unmentioned_features(found, text, before):
    """A language model may add or remove features. Only the ones the message names can change."""
    t = text.lower()
    if "amenities" in found:
        wanted, old = set(found["amenities"]), set(before.get("amenities", []))
        result = sorted(a for a in AMENITIES if (a in wanted if re.search(MENTIONS[a], t) else a in old))
        if result == sorted(old):
            del found["amenities"]
        else:
            found["amenities"] = result
    if "quiet" in found and not re.search(r"quiet|peace|nois|calm|sleep|silent", t):
        del found["quiet"]
    return found


def nightly_amount(text):
    """The amount per night if the message gives one, e.g. '8000 a night' or '5k/night'."""
    t = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower().replace("₹", " "))
    m = re.search(NIGHTLY, t)
    return int(float(m[1]) * (1000 if m[2] else 1)) if m else None


def drop_unstated(found, text):
    """A language model may guess preferences. Keep them only if the message really talks about them."""
    t = text.lower()
    if not re.search(PRIORITY_CUES, t):
        found.pop("priority", None)
    if not re.search(TIGHT_CUES, t):
        found.pop("budget_tight", None)
    return found


def stay_and_budget(req, found):
    """Keep dates, length of stay and nightly budget consistent with each other."""
    if "budget_per_night" in found:
        req.pop("budget", None)
    elif "budget" in found:
        req.pop("budget_per_night", None)  # a new total replaces an earlier nightly amount
    start, end = req.get("check_in"), req.get("check_out")
    if start and req.get("nights") and ("check_out" not in found) and ("nights" in found or not end):
        end = req["check_out"] = (date.fromisoformat(start) + timedelta(days=req["nights"])).isoformat()
    if start and end and end > start:
        req["nights"] = (date.fromisoformat(end) - date.fromisoformat(start)).days
    if req.get("budget_per_night") and req.get("nights"):
        req["budget"] = req["budget_per_night"] * req["nights"]
    return req


def places_in(t):
    """Every 'near X and Y' phrase, ignoring dates and amounts typed next to place names."""
    t = re.sub(DATES, ",", t)
    found = []
    for chunk in re.split(r"\b(?:close to|near(?:by| to)?|next to|visit(?:ing)?)\b", t)[1:]:
        chunk = re.split(r"[.;]|\b(?:under|below|budget|within|need|with|for \d|preferably|balanced|flexible|tight|public transport|by car|so|rs)\b|\d{3,}"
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
    if "priority" not in out:
        for sentence in re.split(r"[.;!?\n]", t):
            if re.search(r"\bmust\b|matters?\b|important|priority|(good|great|best) (location|rating|review)", sentence):
                if (stated_order := ranking.parse_priority(sentence)) and stated_order != "balanced":
                    out["priority"] = stated_order
                    break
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
        "check_in, check_out (YYYY-MM-DD, future), guests (int), rooms (int), budget (total INR int for the whole stay; omit if the amount is per night), budget_per_night (INR int), nights (int, length of stay), places (full list, lowercase), "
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
    known = {"budget": req.get("budget_per_night"), "check_out": req.get("nights")}
    missing = [field for field in REQUIRED if not req.get(field) and not known.get(field)]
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
    if req.get("priority") not in (None, "balanced"):
        return None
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
    if how == "Gemini" and not answering:
        found = drop_unmentioned_features(drop_unstated(found, text), text, req)
    if (per_night := nightly_amount(text)) is not None:
        found["budget_per_night"] = per_night
        found.pop("budget", None)
    if m := re.search(STAY, text.lower()):
        found["nights"] = int(m[1])
    if answering and not short:
        found.setdefault("needs", text)  # keep the user's own words for the recommendation
    if not re.search(STAY, text.lower()):
        found.pop("nights", None)  # only trust a length of stay the user actually typed
    found = transport_wish(found, text)
    before = dict(req)
    req.update(found)
    claimed = found.get("nights")
    if claimed:
        req["stated_nights"] = claimed
    elif not before.get("check_out"):  # said earlier, before any dates were known
        claimed = before.get("stated_nights")
    req = stay_and_budget(req, found)
    if "check_out" in found and claimed and req.get("nights") and claimed != req["nights"]:
        req["note"] = (f"You mentioned {claimed} days or nights, but {req['check_in']} to {req['check_out']} "
                       f"is {req['nights']} nights. I used {req['nights']} nights.")
    elif {"check_in", "check_out", "nights"} & set(found):
        req.pop("note", None)
    changed = {k for k in {*before, *req} if before.get(k) != req.get(k)}
    if changed & {"places", "city", "check_in", "check_out", "guests", "budget", "max_minutes"}:
        req.pop("auto_minutes", None)
        req.pop("limit_note", None)
    trace = log(state, "Intake", f"Parsed with {how}: {found or 'nothing new'}")
    out = {"request": req, "message": ""}
    # invalidate only the cached work this change makes stale
    if changed & {"city", "check_in", "check_out", "guests", "rooms"}:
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
