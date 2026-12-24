"""Diagnostics before running the Dojo factory. Writes Markdown summary to Actions job summary."""
import datetime as dt
import os
import re
import shutil
import sys
import tempfile
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
rows, critical_fail = [], False


def add(name, ok, detail, critical=True):
    global critical_fail
    rows.append(f"| {'PASS' if ok else ('FAIL' if critical else 'WARN')} | {name} | {str(detail)[:280]} |")
    if not ok and critical:
        critical_fail = True


def scrub(s):
    for k in ("LLM_API_KEY", "TTS_API_KEY", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        v = os.getenv(k, "")
        if len(v) > 6:
            s = str(s).replace(v, "***")
    return re.sub(r"(key|token|secret)=[^&\s'\"]+", r"\1=***", str(s), flags=re.I)


add("ffmpeg / ffprobe", bool(shutil.which("ffmpeg") and shutil.which("ffprobe")), "installed")

try:
    import numpy, scipy, PIL
    add("numpy / scipy / Pillow", True, f"numpy={numpy.__version__}, scipy={scipy.__version__}")
except Exception as e:
    add("numpy / scipy / Pillow", False, scrub(e))

try:
    from agents.common import ASSETS, SKILLS, rivals_db
    sfx_cnt = sum(1 for _ in (ASSETS / "sfx").rglob("*.wav"))
    mus_cnt = sum(1 for p in (ASSETS / "music").glob("*") if p.suffix.lower() in (".wav", ".mp3", ".m4a"))
    sk_cnt = sum(1 for _ in SKILLS.glob("*.md"))
    rv_cnt = len(rivals_db())
    add("Dojo assets & skills", sfx_cnt >= 15 and mus_cnt >= 1 and sk_cnt >= 4 and rv_cnt >= 10,
        f"sfx={sfx_cnt} wavs, music={mus_cnt} tracks, skills={sk_cnt}, rivals={rv_cnt}")
except Exception as e:
    add("Dojo assets & skills", False, scrub(e))

try:
    from agents.llm import generate_json
    r = generate_json("Return JSON only.", 'Return {"ok": true}', retries=5)
    add("LLM call", bool(r), f"provider={os.getenv('LLM_PROVIDER', 'gemini')} reply={r}")
except Exception as e:
    add("LLM call", False, scrub(e))

try:
    from agents.yt_auth import analytics, youtube
    ch = youtube().channels().list(part="snippet", mine=True).execute()
    items = ch.get("items", [])
    add("YouTube login", bool(items), f"channel: {items[0]['snippet']['title']}" if items else "no channel for token")
    try:
        e = dt.date.today()
        analytics().reports().query(ids="channel==MINE", startDate=(e - dt.timedelta(days=7)).isoformat(),
                                    endDate=e.isoformat(), metrics="views").execute()
        add("YouTube Analytics", True, "ok", critical=False)
    except Exception as ex:
        add("YouTube Analytics", False, scrub(ex), critical=False)
except Exception as e:
    add("YouTube login", False, scrub(e) + " -> check OAuth app is 'In production' & re-mint token")

try:
    from agents.common import theme
    from agents.voice_agent import tts_edge
    v = theme()["audio"]["voice"]
    out = os.path.join(tempfile.mkdtemp(), "t.mp3")
    words = tts_edge("Discipline beats motivation.", out, v["edge_voice"], v.get("edge_rate", "+2%"))
    size = os.path.getsize(out)
    add("Speech (Edge-TTS)", size > 1000, f"{size} bytes audio, {len(words)} words")
except Exception as e:
    add("Speech (Edge-TTS)", False, scrub(e), critical=False)

try:
    from agents.common import DATA, jload
    items = (jload(DATA / "weekly_schedule.json", {"items": []}) or {}).get("items", [])
    add("Weekly schedule", len(items) > 0, f"{len(items)} items {dict(Counter(i.get('status') for i in items))}", critical=False)
except Exception as e:
    add("Weekly schedule", False, scrub(e), critical=False)

report = "## Stick Riot Dojo v2 Preflight\n\n| Result | Check | Detail |\n|---|---|---|\n" + "\n".join(rows) + "\n"
print(report)
if os.getenv("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write(report + "\n")
sys.exit(1 if critical_fail else 0)
