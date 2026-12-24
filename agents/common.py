"""Shared helpers for every Stick Riot Dojo agent."""
import datetime as dt
import json
import re
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
WORK = ROOT / "work"
ASSETS = ROOT / "assets"
SKILLS = ROOT / "skills"


def jload(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def jsave(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def log(*a):
    print("[dojo]", *a, flush=True)


def run(cmd, **kw):
    """Run a subprocess command and raise with stderr tail on failure."""
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(str(c) for c in cmd[:5])} failed:\n{r.stderr[-1800:]}")
    return r


def probe_duration(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path])
    return float(r.stdout.strip())


def workdir(item_id):
    d = WORK / item_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def channel_cfg():
    return jload(CONFIG / "channel_config.json", {}) or {}


def posting():
    return jload(CONFIG / "posting_schedule.json", {}) or {}


def local_tz():
    return ZoneInfo(posting().get("timezone", "Asia/Kolkata"))


def theme():
    return jload(CONFIG / "brand_theme.json", {}) or {}


def story():
    return jload(CONFIG / "story.json", {}) or {}


def rivals_db():
    return jload(CONFIG / "rivals.json", {}) or {}


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def iso_z(d):
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def slugify(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:n]


def deep_merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out
