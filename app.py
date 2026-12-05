import streamlit as st

from hotelagent import config, graph, llm, ranking

st.set_page_config(page_title="StayScout", page_icon="🏨", layout="centered")
state = st.session_state.setdefault("agent", {})
chat = st.session_state.setdefault("chat", [])
# a browser tab left open across a code update may still hold messages in the old plain-text form
chat[:] = [("user", entry) if isinstance(entry, str) else entry for entry in chat]
live = config.get("DATA_MODE", "sample") == "live"

WELCOME = """Hi! I can find you a hotel.

**Required. I can't give you results without all of these:**
1. **City**
2. **Places or area** you want to be close to
3. **Check-in date**
4. **Check-out date**, or **length of stay** (number of nights)
5. **Number of guests**
6. **Budget** in rupees, either the total or an amount per night
7. **What matters most to you**, or whether your budget is tight (I'll ask if you don't say)

**Preferences** (hotels without them still appear, clearly marked): wifi, breakfast, pool, parking, gym, AC, a quiet stay, number of rooms, or a maximum travel time.

I judge each hotel on **location, price, rating, public transport** and **review complaints**.

**Example:** *Goa, 12 Jan for 4 nights, 4 people, 8000 a night, close to Colva and Benaulim Beach, need wifi and breakfast, location and rating matter most*"""

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("🏨 StayScout")
    if st.button("➕ New search", type="primary", width="stretch"):
        st.session_state.clear()
        st.rerun()
    request = state.get("request", {})
    if request.get("city"):
        st.subheader("Your trip")
        trip = [("📍", request.get("city", "").title()),
                ("🎯", ", ".join(p.title() for p in request.get("places", []))),
                ("📅", f"{request['check_in']} to {request['check_out']}" if request.get("check_out") else ""),
                ("👥", f"{request['guests']} guest(s)" if request.get("guests") else ""),
                ("💰", f"₹{request['budget']:,} total" if request.get("budget") else "")]
        st.markdown("\n\n".join(f"{icon} {value}" for icon, value in trip if value))
    if priority := request.get("priority"):
        st.subheader("What counts")
        for factor, weight in ranking.weights(priority, request.get("budget_tight"), request.get("no_transport")).items():
            st.progress(min(int(weight), 100), text=f"{factor.title()} {weight:g}%")
    with st.expander("🛠️ Developer tools"):
        st.caption(f"Data: {'live' if live else 'sample'} · Maps: {config.get('MAPS_PROVIDER', 'estimate')} · "
                   f"Language model: {'Gemini' if llm.available() else 'offline rules'}")
        st.write("Simulate failures")
        fail = [key for key, label in [("search", "Hotel search"), ("google", "Google Maps"),
                                       ("osm", "OpenStreetMap"), ("reviews", "Review lookup"),
                                       ("transit", "Public transport lookup")] if st.checkbox(label)]


# ---------------------------------------------------------------- actions
def act(label, fn, *args):
    """Record what the user did, then rerun so it is on screen before the agents start."""
    chat.append(("user", label))
    st.session_state.pending = (fn, args)
    st.rerun()


def run_pending():
    if "pending" not in st.session_state:
        return
    fn, args = st.session_state.pop("pending")
    with st.spinner("Agents working..."):
        try:
            result = fn({**state, "fail": fail}, *args)
        except Exception as exc:
            st.error(f"Something went wrong: {type(exc).__name__}. Check the setup and try again.")
            return
    st.session_state.agent = result
    if result.get("question"):
        chat.append(("assistant", result["question"]))
    st.rerun()


# ---------------------------------------------------------------- pieces
def bullets(lines):
    st.markdown("\n".join(f"- {line}" for line in lines))


def stars(rating):
    return f"⭐ {rating} / 5" if rating else "Not rated"


def gallery(images):
    if images:
        for column, url in zip(st.columns(4), images):
            column.image(url, width="stretch")
    else:
        st.caption("📷 No photos available" + ("" if live else " (sample hotels are fictional)"))


def hotel_card(rank, r, picks):
    with st.container(border=True):
        st.header(f"{rank}. {r['name']}")
        if r.get("right_by"):
            st.badge("Right by " + ", ".join(p.title() for p in r["right_by"]), icon="📍", color="blue")
        gallery(r.get("images", []))
        a, b, c, d = st.columns(4)
        a.metric("Per night", f"₹{r['per_night']:,}")
        b.metric(f"{r['nights']} nights", f"₹{r['best']['total']:,}")
        c.metric("Guest rating", f"{r['rating']} / 5" if r["rating"] else "None")
        d.metric("Match score", f"{r['score']:g}")

        left, right = st.columns(2)
        with left:
            st.markdown("##### 📍 Location")
            bullets(f"**{place.title()}:** {t['km']} km, {t['minutes']} min drive" for place, t in r["travel"].items())
            st.markdown("##### 🚌 Public transport")
            bullets(r.get("stop_lines", []))
        with right:
            if r.get("features"):
                st.markdown("##### 🧾 Features you asked for")
                bullets(f"✅ {name.capitalize()}" if has else f"❌ **{name.capitalize()}** (asked for, not confirmed)"
                        for name, has in r["features"].items())
            st.markdown("##### 💳 Booking")
            bullets([f"Cheapest on **{r['best']['site']}**",
                     f"Setup: {r['best'].get('setup', 'estimated at 2 guests per room')}"])
            if r["best"]["link"]:
                st.link_button("View deal ↗", r["best"]["link"])
        if r["warnings"]:
            st.warning("**Check before booking**\n\n" + "\n".join(f"- {w}" for w in r["warnings"]))

        with st.expander(f"Compare {len(r['offers'])} price(s)"):
            st.table([{"Site": o["site"], "Rooms": o.get("setup", ""), "Per night (₹)": round(o["total"] / r["nights"]),
                       "Total (₹)": o["total"],
                       "Refundable": {True: "yes", False: "no"}.get(o["refundable"], "unknown")} for o in r["offers"]])
        if r["evidence"]:
            with st.expander("💬 What reviews say"):
                for e in r["evidence"]:
                    st.markdown(f"> {' '.join(e['text'].split())}")
                    st.caption(f"Source: {e['ref']}")
        with st.expander("📊 How this score was calculated"):
            st.table(r["breakdown"])
            st.caption("Transport points use this rating: " + r["transport"])

        if state["status"] == "need_approval":
            keep, remove = st.columns(2)
            if keep.checkbox("Include in my shortlist", value=True, key=f"pick{r['id']}"):
                picks.append(r["id"])
            if remove.button("Remove and find another", key=f"x{r['id']}", width="stretch"):
                act(f"Remove {r['name']}", graph.exclude, r["id"])


def filtered_cards(entries):
    st.subheader("🚫 Close by, but filtered out")
    st.caption("Near your places, but over your budget.")
    for start in range(0, len(entries), 2):
        for column, n in zip(st.columns(2), entries[start:start + 2]):
            with column.container(border=True):
                if n.get("images"):
                    st.image(n["images"][0], width="stretch")
                st.markdown(f"**{n['name']}**")
                st.caption(" · ".join([stars(n.get("rating"))]
                                      + [f"{km} km from {place.title()}" for place, km in n["km"].items()]))
                st.markdown(f"**₹{n['per_night']:,}** per night · ₹{n['total']:,} total")
                st.badge(f"₹{n['over']:,} over budget", color="red")
                if n.get("link"):
                    st.link_button("View ↗", n["link"])


# ---------------------------------------------------------------- page
st.title("🏨 StayScout")
st.caption("Your multi-agent hotel finder: it plans, compares, checks reviews and asks before it exports.")
if not live:
    st.info("Sample mode: all hotels, prices, reviews and booking sites are fictional.")

if chat:
    with st.expander("How to ask"):
        st.markdown(WELCOME)
else:
    st.chat_message("assistant").markdown(WELCOME)
for role, line in chat:  # the whole conversation stays on screen
    st.chat_message(role).markdown(line)
run_pending()

for key in ("note", "limit_note"):
    if note := state.get("request", {}).get(key):
        st.warning(note)

if state.get("status") == "need_choice":
    for i, option in enumerate(state.get("options", [])):
        if st.button(option["label"], key=f"opt{i}", width="stretch"):
            act(option["label"], graph.choose, option)

if state.get("status") in ("need_approval", "done"):
    if state.get("advice"):
        st.chat_message("assistant").markdown(state["advice"])
    st.subheader(f"🏆 Your top {len(state['results'])} matches")
    if live:
        st.caption("Prices and photos come from Google Hotels data (through SerpApi) for your dates and guest count. "
                   "Prices can change and taxes may not be included.")
    if state["status"] == "need_approval":
        with st.expander("↕️ Re-rank these results"):
            order = st.multiselect("Pick what matters, most important first", ranking.FACTORS)
            if st.button("Apply new ranking", disabled=not order):
                label = "Re-rank by " + ", ".join(order)
                act(label, graph.choose, {"label": label, "change": {"priority": ">".join(order)}})
    picks = []
    for rank, r in enumerate(state["results"], 1):
        hotel_card(rank, r, picks)
    if state["status"] == "need_approval" and st.button("✅ Approve and export PDF", type="primary",
                                                        disabled=not picks, width="stretch"):
        act("Approve and export PDF", graph.approve, picks)
    if state["status"] == "done":
        with open(state["pdf"], "rb") as f:
            st.download_button("⬇️ Download PDF", f.read(), "shortlist.pdf", type="primary", width="stretch")

if state.get("nearby"):
    filtered_cards(state["nearby"])
if state.get("rejected"):
    with st.expander(f"Rejected after checking ({len(state['rejected'])})"):
        for r in state["rejected"]:
            st.markdown(f"**{r['name']}**: {'; '.join(r['reasons'])}")
if state.get("tasks") or state.get("trace"):
    st.subheader("🤖 Behind the scenes")
if state.get("tasks"):
    with st.expander("Plan and task status"):
        st.table([{"Task": t["id"], "Depends on": ", ".join(t["deps"]), "Status": t["status"], "Note": t["note"]}
                  for t in state["tasks"]])
if state.get("trace"):
    with st.expander("Agent trace"):
        for step in state["trace"]:
            st.write(f"**{step['agent']}**: {step['message']}")

if text := st.chat_input("Describe your trip, answer a question, or ask for changes"):
    act(text, graph.send, text)
