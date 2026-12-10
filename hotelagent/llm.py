"""Thin Gemini wrapper. Without a key every call returns None and callers use rule-based fallbacks."""
import json
import time

from . import config

BACKUPS = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]
last_error = None
TIMEOUT_MS = 30000     # a call with no limit can hang for minutes when the service is busy
COOLDOWN = 300         # seconds to skip a model that has just failed
_skip_until = {}


def available():
    return bool(config.get("GEMINI_API_KEY"))


def ask_json(prompt):
    """Try the configured model, then backups, so a busy or retired model doesn't stop the app."""
    global last_error
    if not available():
        return None
    from google import genai
    models = [config.get("GEMINI_MODEL", "gemini-3.8-flash"), *BACKUPS]
    for model in dict.fromkeys(models):
        if time.time() < _skip_until.get(model, 0):
            continue
        try:
            client = genai.Client(api_key=config.get("GEMINI_API_KEY"), http_options={"timeout": TIMEOUT_MS})
            reply = client.models.generate_content(
                model=model, contents=prompt,
                config={"response_mime_type": "application/json", "temperature": 0})
            result = json.loads(reply.text)
            last_error = None
            return result
        except Exception as exc:  # quota, network or bad JSON: try the next model, don't crash
            last_error = f"{model}: {type(exc).__name__}: {str(exc)[:160]}"
            if not isinstance(exc, ValueError):  # bad JSON is not an outage
                _skip_until[model] = time.time() + COOLDOWN
    return None
