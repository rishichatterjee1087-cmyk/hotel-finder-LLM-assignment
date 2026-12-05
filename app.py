import streamlit as st

from hotelagent import config, graph, llm, ranking

st.set_page_config(page_title="Hotel Agent", layout="wide")
st.title("Agentic hotel finder")
state = st.session_state.setdefault("agent", {})
chat = st.session_state.setdefault("chat", [])

live = config.get("DATA_MODE", "sample") == "live"
if not live:
    st.warning("Sample mode: all hotels, prices, reviews and booking sites are fictional.")

with st.sidebar:
    st.subheader("Setup")
    st.write(f"Data: **{'live' if live else 'sample'}**")
    st.write(f"Maps: **{config.get('MAPS_PROVIDER', 'estimate')}**")
    st.write(f"Language model: **{'Gemini' if llm.available() else 'offline rules'}**")
    if priority := state.get("request", {}).get("priority"):
        st.subheader("Current ranking weights (%)")
        st.table([{"Factor": n.title(), "Weight": w} for n, w in ranking.weights(priority, state["request"].get("budget_tight")).items()])
    st.subheader("Simulate failures (for testing)")
    fail = [key for key, label in [("search", "Hotel search"), ("google", "Google Maps"),
                                   ("osm", "OpenStreetMap"), ("reviews", "Review lookup"),
                                   ("transit", "Public transport lookup")] if st.checkbox(label)]
    if st.button("Start over"):
        st.session_state.clear()
        st.rerun()


def act(fn, *args):
    with st.spinner("Agents working..."):
        try:
            st.session_state.agent = fn({**state, "fail": fail}, *args)
        except Exception as exc:
            st.error(f"Something went wrong: {type(exc).__name__}. Check the setup and try again.")
            return
    st.rerun()


st.chat_message("assistant").markdown(
    "Hi! Tell me your **city, dates, guests, budget** and the **places you want to be near**.\n\n"
    "I judge each hotel on **location, price, rating, public transport** and **review complaints**, "
    "so also tell me which of these matters most to you, or just describe your trip and needs.")
for line in chat:
    st.chat_message("user").write(line)
if state.get("question"):
    st.chat_message("assistant").write(state["question"])
elif not state:
    st.caption("Try: Goa, 12-15 Jan, 2 people, under 15000, close to Baga Beach and Fort Aguada, need wifi and breakfast, quiet")

if state.get("status") == "need_choice":
    for i, option in enumerate(state.get("options", [])):
        if st.button(option["label"], key=f"opt{i}"):
            act(graph.choose, option)

if state.get("status") in ("need_approval", "done"):
    if state["status"] == "need_approval":
        order = st.multiselect("Re-rank: pick what matters, most important first", ranking.FACTORS)
        if st.button("Apply new ranking", disabled=not order):
            act(graph.choose, {"label": "Re-rank by " + ", ".join(order), "change": {"priority": ">".join(order)}})
    if state.get("advice"):
        st.chat_message("assistant").markdown(state["advice"])
    picks = []
    for rank, r in enumerate(state["results"], 1):
        with st.container(border=True):
            st.subheader(f"{rank}. {r['name']}  |  ₹{r['best']['total']:,} total  |  rated {r['rating']}")
            if r.get("right_by"):
                st.info("Right by " + ", ".join(p.title() for p in r["right_by"]))
            st.write(f"**Score: {r['score']} / 100**")
            with st.popover("How this score was calculated"):
                st.table(r["breakdown"])
            st.write(f"Cheapest on **{r['best']['site']}**: [open link]({r['best']['link']})")
            st.table([{"Site": o["site"], "Total (₹)": o["total"],
                       "Refundable": {True: "yes", False: "no"}.get(o["refundable"], "unknown")} for o in r["offers"]])
            for place, t in r["travel"].items():
                st.write(f"{place.title()}: {t['km']} km, {t['minutes']} min ({t['source']})")
            st.write(r["transport"])
            for w in r["warnings"]:
                st.write(f"⚠️ {w}")
            for e in r["evidence"]:
                st.caption(f"[{e['ref']}] {e['text']}")
            if state["status"] == "need_approval":
                if st.checkbox("Include in my shortlist", value=True, key=f"pick{r['id']}"):
                    picks.append(r["id"])
                if st.button("Remove and find a replacement", key=f"x{r['id']}"):
                    act(graph.exclude, r["id"])
    if state["status"] == "need_approval" and st.button("Approve and export PDF", type="primary", disabled=not picks):
        act(graph.approve, picks)
    if state["status"] == "done":
        with open(state["pdf"], "rb") as f:
            st.download_button("Download PDF", f.read(), "shortlist.pdf")

if state.get("nearby"):
    with st.expander("Close to your places but filtered out", expanded=True):
        for n in state["nearby"]:
            where = ", ".join(f"about {km} km from {place.title()}" for place, km in n["km"].items())
            st.write(f"**{n['name']}** ({where}): {'; '.join(n['reasons'])}")
if state.get("rejected"):
    with st.expander(f"Rejected by the Critic ({len(state['rejected'])})"):
        for r in state["rejected"]:
            st.write(f"**{r['name']}**: {'; '.join(r['reasons'])}")
if state.get("tasks"):
    with st.expander("Plan and task status"):
        st.table([{"Task": t["id"], "Depends on": ", ".join(t["deps"]), "Status": t["status"], "Note": t["note"]}
                  for t in state["tasks"]])
if state.get("trace"):
    with st.expander("Agent trace", expanded=True):
        for step in state["trace"]:
            st.write(f"**{step['agent']}**: {step['message']}")

if text := st.chat_input("Describe your trip, answer a question, or ask for changes"):
    chat.append(text)
    act(graph.send, text)
