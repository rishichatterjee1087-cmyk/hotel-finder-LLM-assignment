"""How hotels are ranked. Change the numbers here to change the ranking."""
import re

from .tools import transit

FACTORS = ["location", "price", "rating", "transport"]
BALANCED = {"location": 40, "price": 25, "rating": 20, "transport": 15}
# defaults when the user gives no order of their own
TIGHT = {"location": 35, "price": 30, "rating": 12, "transport": 23}     # cheaper, well connected wins
FLEXIBLE = {"location": 60, "price": 10, "rating": 20, "transport": 10}  # shorter travel time wins
# points by how many factors the user ranked: most important first; the rest share what is left
BY_COUNT = {1: [55], 2: [45, 30], 3: [45, 30, 15], 4: [40, 30, 20, 10]}
WORDS = {"location": r"location|distance|clos|near", "price": r"price|cheap|cost|budget|money",
         "rating": r"rating|review|quality", "transport": r"transport|transit|metro|\bbus"}


def parse_priority(text):
    """'transport then price' -> 'transport>price'. Returns None if no preference is named."""
    t = text.lower()
    found = sorted((m.start(), factor) for factor, words in WORDS.items() if (m := re.search(words, t)))
    if found:
        return ">".join(factor for _, factor in found)
    return "balanced" if re.search(r"balanc|equal|all of|no preference|anything|any\b", t) else None


LOCATION_FLOOR = 35  # location never counts for less than this, whatever else the user ranks first


def weights(priority, budget_tight=None, no_transport=False):
    """Percentage weight of each factor for a priority such as 'price>location'."""
    out = _chosen(priority, budget_tight)
    if no_transport:
        out["transport"] = 0
    location = max(out["location"], LOCATION_FLOOR)
    others = sum(v for f, v in out.items() if f != "location")
    return {f: round(location if f == "location" else v * (100 - location) / others, 1) for f, v in out.items()}


def _chosen(priority, budget_tight):
    order = [f for f in dict.fromkeys(str(priority or "").split(">")) if f in FACTORS]
    if not order:
        return dict({True: TIGHT, False: FLEXIBLE}.get(budget_tight, BALANCED))
    out = dict(zip(order, BY_COUNT[len(order)]))
    rest = [f for f in FACTORS if f not in out]
    for f in rest:
        out[f] = (100 - sum(BY_COUNT[len(order)])) / len(rest)
    return {f: out[f] for f in FACTORS}


TRANSPORT_SCORE = {"Good": 1.0, "Fair": 0.6, "Weak": 0.2, None: 0.5}  # None = could not be checked
COMPLAINT_PENALTY = 5  # points per review complaint
MAX_PENALTY = 15
BAD_RATING = 3.5  # guest ratings below this are treated as bad
BAD_RATING_PENALTY = 3
MISSING_PENALTY = 3  # points per requested feature the listing doesn't show
ZERO_LOCATION_MINUTES = 40  # an average drive this long scores 0 for location


def score(req, total, travel, rating, stops, complaints, missing=0):
    chosen = weights(req.get("priority"), req.get("budget_tight"), req.get("no_transport"))
    minutes = sum(t["minutes"] for t in travel.values()) / len(travel)
    parts = {
        "location": max(0.0, 1 - minutes / ZERO_LOCATION_MINUTES),
        "price": max(0.0, 1 - total / req["budget"]),
        "rating": (rating or 0) / 5,
        "transport": TRANSPORT_SCORE[transit.rating(stops) if stops else None],
    }
    points = {name: round(parts[name] * weight, 1) for name, weight in chosen.items()}
    penalty = min(MAX_PENALTY, COMPLAINT_PENALTY * complaints)
    breakdown = [{"Factor": n.title(), "Points": points[n], "Out of": chosen[n]} for n in chosen]
    if penalty:
        breakdown.append({"Factor": "Review complaints", "Points": -penalty, "Out of": 0})
    if missing:
        breakdown.append({"Factor": "Requested features not listed", "Points": -MISSING_PENALTY * missing, "Out of": 0})
    low = BAD_RATING_PENALTY if rating and rating < BAD_RATING else 0
    if low:
        breakdown.append({"Factor": "Bad guest rating", "Points": -low, "Out of": 0})
    return round(sum(points.values()) - penalty - MISSING_PENALTY * missing - low, 1), breakdown
