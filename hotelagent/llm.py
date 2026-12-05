"""Thin Gemini wrapper. Without a key every call returns None and callers use rule-based fallbacks."""
import json
import time

from . import config

BACKUPS = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]
last_error = None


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
        try:
            client = genai.Client(api_key=config.get("GEMINI_API_KEY"))
            reply = client.models.generate_content(
                model=model, contents=prompt,
                config={"response_mime_type": "application/json", "temperature": 0})
            result = json.loads(reply.text)
            last_error = None
            return result
        except Exception as exc:  # quota, network or bad JSON: try the next model, don't crash
            last_error = f"{model}: {type(exc).__name__}: {str(exc)[:160]}"
            time.sleep(1)
    return None
