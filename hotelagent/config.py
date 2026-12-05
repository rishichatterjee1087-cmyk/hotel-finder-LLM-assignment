import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def get(name, default=""):
    # strip inline comments that people copy over from .env.example
    return os.getenv(name, default).split(" #")[0].strip()
