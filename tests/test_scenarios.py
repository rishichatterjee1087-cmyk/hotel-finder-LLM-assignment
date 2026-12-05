import os

# force offline mode, even if a .env file with keys exists
os.environ.update(DATA_MODE="sample", MAPS_PROVIDER="estimate", GEMINI_API_KEY="")

from hotelagent import graph  # noqa: E402

FULL = ("Goa, 12-15 Jan, 2 people, under 15,000, close to Baga Beach and Fort Aguada, "
        "need wifi and breakfast, quiet, flexible budget, balanced ranking")


def test_full_request_reaches_approval_with_citations():
    s = graph.send({}, FULL)
    assert s["status"] == "need_approval" and s["results"]
    assert s["request"]["budget"] == 15000
    assert s["request"]["places"] == ["baga beach", "fort aguada"]
    assert all(r["best"]["total"] <= 15000 and r["evidence"] for r in s["results"])
    assert not s.get("pdf"), "nothing may be exported before approval"


def test_incomplete_information_asks_then_continues():
    s = graph.send({}, "I want to stay in Goa near Baga Beach")
    assert s["status"] == "need_info" and s["asked"] == "check_in"
    s = graph.send(s, "12 Jan")
    assert s["asked"] == "check_out"
    s = graph.send(s, "3 nights")
    s = graph.send(s, "2")
    s = graph.send(s, "15000")
    assert s["asked"] == "budget_tight"
    s = graph.send(s, "yes")
    assert s["asked"] == "priority", "must ask what the user cares about"
    s = graph.send(s, "balanced")
    assert s["status"] == "need_approval"


def test_conflicting_listing_and_reviews_is_rejected():
    s = graph.send({}, FULL)
    bad = next(r for r in s["rejected"] if r["name"] == "Blue Lagoon Residency")
    assert "listing says quiet" in " ".join(bad["reasons"])


def test_impossible_requirements_offer_tradeoffs():
    s = graph.send({}, FULL.replace("15,000", "2000"))
    assert s["status"] == "need_choice" and s["options"]
    s = graph.choose(s, s["options"][0])
    assert s["status"] in ("need_approval", "need_choice")


def test_changed_requirement_reuses_work():
    s = graph.send({}, FULL)
    s = graph.send(s, "raise the budget to 20000")
    assert s["request"]["budget"] == 20000
    assert any(t["note"].startswith("reused") for t in s["tasks"])


def test_changed_dates_discard_old_results():
    s = graph.send({}, FULL)
    old = s["results"][0]["best"]["total"]
    s = graph.send(s, "actually 12-17 Jan, budget 30000")
    assert not any(t["note"].startswith("reused") for t in s["tasks"])
    assert max(r["best"]["total"] for r in s["results"]) > old


def test_maps_failure_falls_back():
    s = graph.send({"provider": "google", "fail": ["google", "osm"]}, FULL)
    assert s["status"] == "need_approval"
    assert any("failed twice" in t["message"] for t in s["trace"])


def test_search_failure_escalates_and_recovers():
    s = graph.send({"fail": ["search"]}, FULL)
    assert s["status"] == "need_choice"
    s = graph.choose(s, s["options"][0])
    assert s["status"] == "need_approval"


def test_remove_then_approve_exports_pdf():
    s = graph.send({}, FULL)
    removed = s["results"][0]["id"]
    s = graph.exclude(s, removed)
    assert removed not in [r["id"] for r in s["results"]]
    s = graph.approve(s, [s["results"][0]["id"]])
    assert s["status"] == "done" and os.path.exists(s["pdf"])


def test_unknown_place_asks():
    s = graph.send({}, FULL.replace("Fort Aguada", "Narnia Castle"))
    assert s["status"] == "need_info" and s["asked"] == "places"


def test_far_away_hotels_are_not_recommended():
    s = graph.send({}, FULL)
    assert all(t["minutes"] <= 60 for r in s["results"] for t in r["travel"].values())


def test_dates_and_amounts_are_not_read_as_places():
    s = graph.send({}, "close to cabo de rama fort 12-15 jan, preferably near madgaon 4000, wifi and breakfast")
    assert s["request"]["places"] == ["cabo de rama fort", "madgaon"]
    assert s["request"]["city"] == "goa" and s["asked"] == "guests"


def test_rooms_and_nightly_budget():
    s = graph.send({}, "Goa, 12-15 Jan, 5 people, 4000 per night, close to Baga Beach")
    assert s["request"]["budget"] == 12000
    s = graph.send({}, "Goa, 12-15 Jan, 5 people, budget 4000, close to Baga Beach")
    assert s["asked"] == "budget" and "3 room(s)" in s["question"]
    s = graph.send(s, "1 room")
    assert s["request"]["rooms"] == 1 and s["asked"] == "budget_tight"


def test_close_but_unaffordable_hotels_are_explained():
    s = graph.send({}, FULL.replace("15,000", "6500"))
    assert any("over your" in reason for n in s["nearby"] for reason in n["reasons"])


def test_transport_summary_rates_connectivity():
    from hotelagent.tools import transit
    assert "Good" in transit.describe({"bus": [], "rail": [(400, "Central")]})
    assert "Weak" in transit.describe({"bus": [], "rail": []})


def test_gives_up_to_five_ranked_options_with_breakdown():
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 30000, close to Baga Beach, flexible budget, balanced")
    scores = [r["score"] for r in s["results"]]
    assert len(scores) >= 5 and scores == sorted(scores, reverse=True)
    assert abs(sum(row["Points"] for row in s["results"][0]["breakdown"]) - scores[0]) < 0.2


def test_priority_changes_the_weights():
    from hotelagent import ranking
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 30000, close to Baga Beach, flexible budget, public transport matters")
    assert s["request"]["priority"] == "transport"
    for order in ("balanced", "price", "price>location", "rating>price>location", "transport>price>rating>location"):
        assert round(sum(ranking.weights(order).values())) == 100


def test_asks_priority_and_ranking_follows_the_answer():
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 30000, close to Baga Beach")
    assert s["status"] == "need_choice" and s["asked"] == "budget_tight" and not s.get("results")
    s = graph.choose(s, s["options"][1])
    assert s["asked"] == "priority" and s["request"]["budget_tight"] is False and not s.get("results")
    s = graph.send(s, "price then rating")
    assert s["request"]["priority"] == "price>rating" and s["status"] == "need_approval"
    by_price = s["results"][0]["breakdown"]
    assert next(r["Out of"] for r in by_price if r["Factor"] == "Location") == 35
    s = graph.choose(s, {"label": "Re-rank", "change": {"priority": "location"}})
    assert next(r["Out of"] for r in s["results"][0]["breakdown"] if r["Factor"] == "Location") == 55, "a location-first ranking"


def test_transport_from_listing_data():
    from hotelagent.tools import transit
    info = transit.from_listing([{"name": "City International Airport",
                                  "transportations": [{"type": "Public transport", "duration": "1 hr 39 min"}]}])
    assert info["minutes"] == 99 and transit.rating(info) == "Weak"
    assert transit.from_listing([]) is None


def test_budget_answer_decides_between_cheap_connected_and_close():
    from hotelagent import ranking
    def points(tight, total, minutes, airport):
        req = {"budget": 13000, "priority": "balanced", "budget_tight": tight}
        stops = {"stations": [], "minutes": airport, "airport": "A"}
        return ranking.score(req, total, {"x": {"minutes": minutes}}, 4.5, stops, 0)[0]
    # close but dearer and less connected, against farther but cheaper and well connected
    assert points(True, 6000, 21, 18) > points(True, 9000, 12, 73)
    assert points(False, 9000, 12, 73) > points(False, 6000, 21, 18)


def test_hotels_right_by_a_place_always_appear():
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 6500, close to Baga Beach, tight budget, balanced")
    listed = {r["name"] for r in s["results"]} | {n["name"] for n in s["nearby"]} | {r["name"] for r in s["rejected"]}
    assert "Casa Marisol" in listed


def test_missing_details_are_listed_as_points():
    s = graph.send({}, "I want to stay in Goa near Baga Beach")
    q = s["question"]
    assert "**What I have:**" in q and "- ✅ City: Goa" in q
    assert "- ❌ Number of guests" in q and "- ❌ Budget" in q and "- ❌ City" not in q


def test_described_needs_fill_both_preferences_and_get_a_recommendation():
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 30000, close to Baga Beach")
    assert "five things" in s["question"]
    s = graph.send(s, "my budget is tight and I really care about public transport")
    assert s["request"]["budget_tight"] is True and s["request"]["priority"] == "transport"
    assert s["status"] == "need_approval" and s["results"][0]["name"] in s["advice"]


PROMPT = ("goa i plan to visit colva and benaulim beach by car so they should be close. for 4 people i want to "
          "spend not more than 8000 a night. i need wifi and breakfast. location and rating is a must")


def test_nightly_budget_is_remembered_until_the_stay_is_known():
    s = graph.send({}, PROMPT)
    req = s["request"]
    assert req["budget_per_night"] == 8000 and req["places"] == ["colva", "benaulim beach"]
    assert req["priority"] == "location>rating" and req["guests"] == 4
    assert "₹8,000 per night" in s["question"] and "❌ Budget" not in s["question"]
    s = graph.send(s, "from 12 jan for 4 days")
    assert s["request"]["check_out"].endswith("01-16") and s["request"]["budget"] == 32000
    assert s.get("asked") != "budget_tight", "priorities were already stated"
    s = graph.send(s, "make it 2 nights")
    assert s["request"]["budget"] == 16000
    s = graph.send(s, "budget 20000")
    assert s["request"]["budget"] == 20000 and "budget_per_night" not in s["request"]


def test_nights_before_dates():
    s = graph.send({}, "goa near baga beach, 2 people, 5k a night for 4 nights")
    assert s["request"]["budget"] == 20000 and s["asked"] == "check_in"


def test_guessed_preferences_are_dropped(monkeypatch):
    from hotelagent import llm
    guess = {"city": "goa", "check_in": "2027-01-12", "check_out": "2027-01-15", "guests": 2, "budget": 15000,
             "places": ["baga beach"], "priority": "price", "budget_tight": True}
    monkeypatch.setattr(llm, "ask_json", lambda prompt: dict(guess))
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 15000, close to Baga Beach")
    assert "priority" not in s["request"] and "budget_tight" not in s["request"]
    assert s["asked"] == "budget_tight", "the user must still be asked"


def test_nearest_bus_and_metro_are_reported(monkeypatch):
    from hotelagent.tools import transit
    monkeypatch.setattr(transit, "_fetch", lambda query: {"elements": [
        {"lat": 25.001, "lon": 55.0, "tags": {"highway": "bus_stop", "name": "Gate 1"}}]})
    info = transit.nearest_stops({"h": (25.0, 55.0)})["h"]
    text = " | ".join(transit.stop_lines(info))
    assert "Gate 1" in text and "metro station: none mapped" in text
    assert "could not be checked" in transit.stop_lines(None)[0]


def test_shortlist_lists_requested_features():
    s = graph.send({}, FULL)
    assert all({"wifi", "breakfast"} <= set(r["features"]) and r["stop_lines"] for r in s["results"])


def test_location_always_counts_and_own_car_drops_transport():
    from hotelagent import ranking
    for order in ("price", "rating>price", "transport>price>rating", "balanced"):
        for tight in (True, False, None):
            assert ranking.weights(order, tight)["location"] >= 35
    s = graph.send({}, "goa near baga beach, 8000 a night for 4 days. 4 people. dont need public transport "
                       "have own car. need good location and rating. location and rating matter")
    s = graph.send(s, "25-28 jan")
    assert s["request"]["no_transport"] and "transport" not in s["request"]["priority"]
    assert s["request"]["budget"] == 24000 and "I used 3 nights" in s["request"]["note"]
    assert all(t["minutes"] <= 30 for r in s["results"] for t in r["travel"].values())
    assert next(b["Out of"] for b in s["results"][0]["breakdown"] if b["Factor"] == "Transport") == 0


def test_live_rates_are_not_multiplied_by_rooms():
    from hotelagent.tools import costs
    req = {"check_in": "2027-01-25", "check_out": "2027-01-28", "guests": 4}
    offer = {"per_night": 1000, "tax_percent": 0}
    assert costs.price_offers({"offers": [offer]}, req)[0]["total"] == 6000
    assert costs.price_offers({"offers": [{**offer, "covers_party": True}]}, req)[0]["total"] == 3000


def test_missing_amenities_are_flagged_not_filtered():
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 15000, close to Baga Beach, need pool and gym, "
                       "flexible budget, balanced")
    assert s["status"] == "need_approval"
    lacking = [r for r in s["results"] if not all(r["features"].values())]
    assert lacking and all("You asked for" in r["warnings"][0] for r in lacking)
    assert not any("amenity" in reason for r in s["rejected"] for reason in r["reasons"])


def test_prices_show_nightly_and_total():
    s = graph.send({}, FULL)
    assert all(r["nights"] == 3 and abs(r["per_night"] * 3 - r["best"]["total"]) <= 2 for r in s["results"])
    s = graph.send({}, FULL.replace("15,000", "6500"))
    assert any("per night" in reason for n in s["nearby"] for reason in n["reasons"])


def test_bad_rating_costs_three_points():
    from hotelagent import ranking
    req = {"budget": 10000}
    travel = {"x": {"minutes": 10}}
    _, rows = ranking.score(req, 5000, travel, 3.0, None, 0)
    assert {"Factor": "Bad guest rating", "Points": -3, "Out of": 0} in rows
    assert not any(r["Factor"] == "Bad guest rating" for r in ranking.score(req, 5000, travel, 4.2, None, 0)[1])


def test_limit_widens_only_when_nothing_is_close():
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 30000, close to Cabo de Rama Fort, flexible budget, balanced")
    assert s["status"] == "need_approval" and "widened" in s["request"]["limit_note"]
    assert all(t["minutes"] <= 60 for r in s["results"] for t in r["travel"].values())
    s = graph.send({}, FULL)
    assert not s["request"].get("limit_note")


def test_group_is_priced_as_one_unit_or_separate_rooms(monkeypatch):
    from hotelagent.tools import hotels, costs
    def fake(params):
        nightly = {4: 16000, 2: 5000}[params["adults"]]
        return {"properties": [{"name": "La Test", "gps_coordinates": {"latitude": 15.0, "longitude": 74.0},
                                "rate_per_night": {"extracted_lowest": nightly}}]}
    monkeypatch.setattr(hotels, "_cached_get", fake)
    req = {"city": "goa", "check_in": "2027-01-25", "check_out": "2027-01-28", "guests": 4, "places": ["colva"]}
    best = costs.price_offers(hotels._live(req)[0], req)[0]
    assert best["total"] == 30000 and best["setup"].startswith("2 rooms")


def test_conflicting_length_of_stay_is_pointed_out(monkeypatch):
    from hotelagent import llm
    s = graph.send({}, "goa near baga beach, 4 people, 8000 a night for 4 days")
    monkeypatch.setattr(llm, "ask_json",
                        lambda prompt: {"check_in": "2027-01-25", "check_out": "2027-01-28", "nights": 3})
    s = graph.send(s, "from 25 january until the 28th of january please")
    assert "I used 3 nights" in s["request"]["note"]


def test_reranking_keeps_every_hotel_already_checked():
    s = graph.send({}, "Goa, 12-15 Jan, 2 people, budget 30000, close to Baga Beach, flexible budget, balanced")
    for order in ("price", "rating", "location"):
        checked = set(s["travel"])
        s = graph.choose(s, {"label": order, "change": {"priority": order}})
        compared = {t["arg"] for t in s["tasks"] if t["kind"] == "locate"}
        assert checked <= compared


def test_denying_a_car_keeps_transport_in_the_ranking():
    from hotelagent.agents import intake
    for text in ("I don't have my own car", "we are not travelling by car", "no car with us"):
        assert intake.says_no_transport_needed(text) is False, text
    for text in ("we have our own car", "dont need public transport have own car", "going by car",
                 "we don't need breakfast but we have our own car", "no problem with money and we have our own car",
                 "we don't need wifi. we have our own car"):
        assert intake.says_no_transport_needed(text) is True, text
    assert intake.says_no_transport_needed("need wifi") is None


def test_changing_dates_does_not_invent_a_length_of_stay():
    s = graph.send({}, FULL)
    s = graph.send(s, "12-17 Jan")
    assert not s["request"].get("note")


def test_filtered_list_only_holds_nearby_hotels():
    s = graph.send({}, FULL.replace("15,000", "6500"))
    assert s["nearby"] and all(min(n["km"].values()) <= 7 for n in s["nearby"])


def test_features_the_user_did_not_name_are_ignored(monkeypatch):
    from hotelagent import llm
    monkeypatch.setattr(llm, "ask_json", lambda prompt: {
        "city": "goa", "places": ["baga beach"], "amenities": ["wifi", "parking"], "quiet": True})
    s = graph.send({}, "goa near baga beach, i need wifi and we are driving down")
    assert s["request"]["amenities"] == ["wifi"] and not s["request"].get("quiet")
