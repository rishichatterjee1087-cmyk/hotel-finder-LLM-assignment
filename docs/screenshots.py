"""Takes real screenshots of the running app with Playwright and the installed Chrome.

    python docs/screenshots.py          sample mode: synthetic data, no keys
    python docs/screenshots.py live     live mode using ONLY saved SerpApi responses (never calls SerpApi);
                                        uses the Gemini key and OpenStreetMap services
    needs: pip install playwright
"""
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

DOCS = Path(__file__).resolve().parent
ASSETS = DOCS / "assets"
ASSETS.mkdir(exist_ok=True)
LIVE = "live" in sys.argv[1:]
PORT = 8598 if LIVE else 8599
URL = f"http://localhost:{PORT}"

# run a copy, so approving in the demo never overwrites the user's exported PDF
APP = DOCS / "_run" / ("live" if LIVE else "sample")
shutil.rmtree(APP, ignore_errors=True)
APP.mkdir(parents=True)
shutil.copy(DOCS.parent / "app.py", APP / "app.py")
for folder in ("hotelagent", "data", ".streamlit"):
    shutil.copytree(DOCS.parent / folder, APP / folder, ignore=shutil.ignore_patterns("__pycache__"))

env = {**os.environ, "DATA_MODE": "sample", "MAPS_PROVIDER": "estimate", "GEMINI_API_KEY": "",
       "SERPAPI_KEY": "", "GOOGLE_MAPS_API_KEY": "", "PYTHONDONTWRITEBYTECODE": "1"}
if LIVE:
    from dotenv import dotenv_values
    env.update(DATA_MODE="live", MAPS_PROVIDER="osm")
    env.update({k: v for k, v in dotenv_values(DOCS.parent / ".env").items() if k.startswith("GEMINI") and v})
    shutil.copytree(DOCS.parent / ".cache", APP / ".cache")
    with open(APP / "hotelagent" / "tools" / "hotels.py", "a", encoding="utf-8") as f:  # saved responses only
        f.write('''

def _cached_get(params):
    path = config.ROOT / ".cache" / (hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest() + ".json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    raise RuntimeError("no saved response")
''')

server = subprocess.Popen(
    [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true", "--server.port", str(PORT),
     "--browser.gatherUsageStats", "false", "--theme.base", "light"],
    cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def settle(page, extra=1.5):
    page.wait_for_timeout(1200)
    page.wait_for_function("() => !document.querySelector('[data-testid=\"stSpinner\"]') && "
                           "!document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=400000)
    page.wait_for_timeout(int(extra * 1000))


def say(page, text):
    box = page.locator('[data-testid="stChatInput"] textarea')
    box.fill(text)
    box.press("Enter")
    settle(page)


def clip(page, name, start, end=None, height=None, pad=14):
    """Cut the main column from the top of one element to the top of another (or for a fixed height)."""
    main = page.locator('[data-testid="stMainBlockContainer"]').bounding_box()
    top = start.bounding_box()["y"] - pad
    bottom = end.bounding_box()["y"] - 10 if end else top + height
    page.screenshot(path=ASSETS / f"{name}.png",
                    clip={"x": main["x"] + 12, "y": top, "width": main["width"] - 24, "height": bottom - top})
    print("saved", name, int(bottom - top))


def fresh(browser, height, width=1200):
    page = browser.new_page(viewport={"width": width, "height": height})
    page.goto(URL)
    page.wait_for_selector('[data-testid="stChatInput"] textarea', timeout=60000)
    settle(page)
    return page


def message(page, text):
    return page.locator('[data-testid="stChatMessage"]').filter(has_text=text).last


def expander(page, label):
    return page.locator('[data-testid="stExpander"]').filter(has_text=label).first


def title(page, text):
    return page.locator("h1, h2, h3").filter(has_text=text).first


def element(page, name, locator):
    locator.screenshot(path=ASSETS / f"{name}.png")
    print("saved", name)


FULL = "Goa, 12-15 Jan, 2 people, budget 15000, close to Baga Beach and Fort Aguada, need wifi, breakfast and gym, quiet"


def sample(browser):
    page = fresh(browser, 900)
    page.screenshot(path=ASSETS / "01_welcome.png")
    say(page, "I want to stay in Goa near Baga Beach")
    clip(page, "02_checklist", message(page, "I want to stay in Goa"), page.locator("h3").filter(has_text="Behind"))
    page.close()

    page = fresh(browser, 2200)
    say(page, FULL)
    clip(page, "03_preferences", message(page, "need wifi"), page.locator("h3").filter(has_text="Behind"))
    say(page, "my budget is flexible, balanced")
    page.set_viewport_size({"width": 1200, "height": 11000})
    settle(page, 3)
    clip(page, "05_card", title(page, "1. "), title(page, "2. "), pad=30)
    rejected = expander(page, "Rejected after checking")
    rejected.locator("summary").click()
    page.wait_for_timeout(1000)
    element(page, "06_rejected", rejected)
    plan = expander(page, "Plan and task status")
    plan.locator("summary").click()
    page.wait_for_timeout(1200)
    element(page, "07_plan", plan)
    page.get_by_role("button", name="Approve and export PDF").click()
    settle(page, 3)
    download = page.get_by_role("button", name="Download PDF")
    main = page.locator('[data-testid="stMainBlockContainer"]').bounding_box()
    box = download.bounding_box()
    page.screenshot(path=ASSETS / "08_approved.png", clip={"x": main["x"] + 12, "y": box["y"] - 270,
                                                          "width": main["width"] - 24, "height": 340})
    page.close()

    page = fresh(browser, 3500)
    say(page, "Goa, 12-15 Jan, 2 people, budget 2000, close to Baga Beach and Fort Aguada, flexible budget, balanced")
    clip(page, "09_tradeoffs", message(page, "Nothing meets"), height=1100)
    page.close()

    page = fresh(browser, 1600)
    page.get_by_text("Developer tools").click()
    page.get_by_text("Hotel search", exact=True).click()
    settle(page)
    say(page, "Goa, 12-15 Jan, 2 people, budget 15000, close to Baga Beach, flexible budget, balanced")
    clip(page, "10_search_failure", message(page, "12-15 Jan"), page.locator("h3").filter(has_text="Behind"))
    page.close()


def live(browser):
    page = fresh(browser, 3000)
    say(page, "Goa, 25 to 28 jan, 4 people, 8000 a night, close to Colva Beach, need wifi and breakfast, "
              "we have our own car, location and rating matter most")
    page.set_viewport_size({"width": 1200, "height": 14000})
    settle(page, 12)  # listing photos load from Google
    page.screenshot(path=ASSETS / "live_overview.png", clip={"x": 0, "y": 0, "width": 1200, "height": 1000})
    clip(page, "live_card", title(page, "1. "), title(page, "2. "), pad=30)
    filtered = page.locator("h3").filter(has_text="filtered out")
    if filtered.count():
        clip(page, "live_filtered", filtered, height=1000)
    for line in page.locator('[data-testid="stExpander"] summary').all_inner_texts()[:12]:
        print(" expander:", line.encode("ascii", "replace").decode())


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(URL, timeout=2)
            break
        except Exception:
            time.sleep(1)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        (live if LIVE else sample)(browser)
        browser.close()
finally:
    server.terminate()
    server.wait(timeout=20)
