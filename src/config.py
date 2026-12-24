import json, os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

def read_json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))

def setting(key, default=None):
    return os.getenv(key, default)
