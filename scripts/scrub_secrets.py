"""Replace any secret value found in data/ or config/ with *** (GitHub blocks pushes containing secrets)."""
import os
import pathlib
import re

root = pathlib.Path(__file__).resolve().parent.parent
vals = [os.getenv(k, "") for k in ("LLM_API_KEY", "TTS_API_KEY", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET",
                                   "YOUTUBE_REFRESH_TOKEN")]
vals = [v for v in vals if len(v) > 6]
n = 0
for d in ("data", "config"):
    for p in (root / d).rglob("*"):
        if p.is_file() and p.suffix in (".json", ".log", ".md", ".txt"):
            t = p.read_text(encoding="utf-8", errors="ignore")
            o = t
            for v in vals:
                t = t.replace(v, "***")
            t = re.sub(r"(key|token|secret)=[^&\s'\"]+", r"\1=***", t, flags=re.I)
            if t != o:
                p.write_text(t, encoding="utf-8")
                n += 1
print(f"scrubbed {n} file(s)")
