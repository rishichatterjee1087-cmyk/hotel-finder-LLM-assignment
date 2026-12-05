def log(state, agent, message):
    return state.get("trace", []) + [{"agent": agent, "message": message}]


def finish(state, note, status="done"):
    """Mark the current task finished."""
    return [{**t, "status": status, "note": note} if t["id"] == state["current"]["id"] else t
            for t in state["tasks"]]
