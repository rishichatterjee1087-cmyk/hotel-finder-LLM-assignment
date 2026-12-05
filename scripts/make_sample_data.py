"""Generates SYNTHETIC hotels and reviews. Every hotel and booking site here is fictional."""
import json
from pathlib import Path

PLACES = {
    "baga beach": [15.5553, 73.7517], "calangute beach": [15.5439, 73.7553],
    "anjuna beach": [15.5736, 73.7410], "fort aguada": [15.4920, 73.7737],
    "candolim beach": [15.5180, 73.7620], "panjim": [15.4909, 73.8278],
    "dabolim airport": [15.3808, 73.8314], "palolem beach": [15.0100, 74.0232],
    "madgaon": [15.2736, 73.9581], "colva": [15.2793, 73.9226], "benaulim beach": [15.2600, 73.9230], "cabo de rama fort": [15.0886, 73.9199],
}
GOOD = {
    "quiet": "Very quiet at night, we slept really well.",
    "clean": "Rooms were spotless and cleaned daily.",
    "staff": "Staff were friendly and helped us plan the trip.",
    "wifi": "Wifi was fast enough for video calls.",
    "food": "Breakfast was tasty with plenty of options.",
}
BAD = {
    "noise": "Loud construction next door from early morning, impossible to sleep.",
    "party": "Party music from the bar was noisy until 2 am.",
    "dirty": "Bathroom was dirty and the sheets had stains.",
    "wifi": "Wifi barely worked and kept disconnecting.",
    "refund": "They refused a refund after we cancelled a day early.",
}
# name, lat, lng, base price, rating, amenities, claims, good reviews, bad reviews, taxes included
ROWS = [
 ("Casa Marisol", 15.5560, 73.7540, 2600, 4.4, "wifi breakfast ac", "quiet", "quiet clean food", "", True),
 ("Blue Lagoon Residency", 15.5548, 73.7525, 2100, 4.1, "wifi breakfast pool ac", "quiet", "staff", "noise noise noise", True),
 ("Sandpiper Stay", 15.5465, 73.7570, 1800, 4.0, "wifi ac parking", "", "clean staff", "wifi", False),
 ("Fort View Inn", 15.5005, 73.7720, 2900, 4.5, "wifi breakfast ac parking", "quiet", "quiet staff food", "", True),
 ("Anjuna Beats Hostel", 15.5720, 73.7430, 900, 3.9, "wifi", "", "staff", "party party dirty", True),
 ("Palm Grove Cottages", 15.5390, 73.7640, 2300, 4.3, "wifi breakfast pool parking", "quiet", "quiet clean wifi", "", False),
 ("Coral Crest Resort", 15.5180, 73.7660, 5200, 4.7, "wifi breakfast pool ac parking gym", "", "clean food staff", "", False),
 ("Seashell Budget Rooms", 15.5535, 73.7580, 1200, 3.4, "wifi ac", "clean", "staff", "dirty dirty refund", True),
 ("The Laterite House", 15.5300, 73.7690, 3100, 4.6, "wifi breakfast ac", "quiet", "quiet food clean", "", True),
 ("Mandovi Business Hotel", 15.4950, 73.8250, 2400, 4.0, "wifi breakfast ac gym parking", "", "wifi clean", "", True),
 ("Dune Whisper Villas", 15.5750, 73.7445, 3800, 4.4, "wifi pool ac parking", "quiet", "quiet clean", "refund", False),
 ("Airport Halt Lodge", 15.3850, 73.8350, 1100, 3.7, "wifi ac parking", "", "clean", "noise", True),
 ("Palolem Driftwood", 15.0120, 74.0250, 1900, 4.5, "wifi breakfast", "quiet", "quiet staff food", "", True),
 ("Hibiscus Courtyard", 15.5470, 73.7625, 2000, 4.2, "wifi breakfast ac parking", "", "food staff clean", "", True),
]
SITES = ["DemoStay", "SampleTrips", "MockBookings"]

hotels = []
for i, (name, lat, lng, price, rating, am, claims, good, bad, tax_inc) in enumerate(ROWS):
    offers = [{"site": s, "per_night": round(price * f), "taxes_included": tax_inc,
               "tax_percent": 0 if tax_inc else 12, "refundable": (i + j) % 3 != 0,
               "link": f"https://example.com/{s.lower()}/h{i+1}"}
              for j, (s, f) in enumerate(zip(SITES, [[1.0, 1.08, 0.95], [1.1, 0.97, 1.03], [0.93, 1.05, 1.12]][i % 3]))]
    desc = f"{name} offers {', '.join(am.split())}." + (f" Advertised as {claims}." if claims else "")
    policy = "Free cancellation up to 48 hours before check-in on refundable rates. Non-refundable rates cannot be cancelled."
    reviews = [GOOD[k] for k in good.split()] + [BAD[k] for k in bad.split()]
    hotels.append({"id": f"h{i+1}", "name": name, "city": "goa", "lat": lat, "lng": lng, "rating": rating,
                   "amenities": am.split(), "claims": claims.split(), "description": desc,
                   "policy": policy, "reviews": reviews, "offers": offers})
out = Path(__file__).resolve().parent.parent / "data" / "sample_hotels.json"
out.write_text(json.dumps({"synthetic": True, "places": PLACES, "hotels": hotels}, indent=1))
print(len(hotels), "hotels written")
