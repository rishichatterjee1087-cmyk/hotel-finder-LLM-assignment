"""Tool 3: price calculator. Finds the cheapest offer for the whole stay."""
import math
from datetime import date


def nights(req):
    return (date.fromisoformat(req["check_out"]) - date.fromisoformat(req["check_in"])).days


def rooms(req):
    """The user's choice, otherwise 2 guests per room."""
    return req.get("rooms") or max(1, math.ceil(req["guests"] / 2))


def price_offers(hotel, req):
    # live rates are searched for the whole party, so multiplying by rooms would count guests twice
    priced = [{**o, "total": round(o["per_night"] * nights(req) * (1 if o.get("covers_party") else rooms(req))
                                  * (1 + o["tax_percent"] / 100))}
              for o in hotel["offers"]]
    return sorted(priced, key=lambda o: o["total"])
