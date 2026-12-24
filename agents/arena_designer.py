"""Weekly Dojo Arena Designer: invents dark, desaturated arenas that preserve high fighter contrast."""
import re

from . import arenas
from .common import CONFIG, jload, jsave, log
from .fighters import is_original
from .llm import generate_json

PER_RUN, MAX_CUSTOM = 2, 32
SYSTEM = "You are a monochrome/desaturated background artist for an anime stickman martial-arts channel. Return ONLY valid JSON."


def main():
    saved = jload(CONFIG / "arenas.json", {}) or {}
    if len(saved) >= MAX_CUSTOM:
        return log("arena library is full")
    have = list(saved.keys())
    prompt = f"""Design {PER_RUN + 2} stark, ORIGINAL desaturated fight arenas very different from: {have}.
Style rules:
- Matte charcoal, slate, muted stone/ash tones ONLY (no bright red/blue/yellow/green — fighters provide the color).
- sky_top/sky_bottom/floor are [r,g,b] dark arrays.
- layers (1-4 items): kind in {arenas.KINDS}, height 0.08-0.72, count 1-60, speed -120..120.
- weather in {arenas.WEATHERS}, wireframe true/false, cracks true/false.
Output: {{"arenas": [{{"name": "snake_case", "sky_top": [], "sky_bottom": [], "floor": [],
 "weather": "ash"|"rain"|"sparks"|"none", "wireframe": bool, "cracks": bool,
 "layers": [{{"kind": str, "color": [], "height": num, "count": int, "speed": int}}]}}]}}"""
    added = 0
    for a in generate_json(SYSTEM, prompt, temperature=0.95).get("arenas", []):
        try:
            name = re.sub(r"[^a-z0-9]+", "_", a["name"].lower()).strip("_")[:24]
            if name and name not in have and is_original(name.replace("_", " ")):
                saved[name] = arenas.clean(a)
                have.append(name)
                added += 1
                log("new dojo arena:", name)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            log("rejected arena:", str(e)[:100])
        if added == PER_RUN:
            break
    jsave(CONFIG / "arenas.json", saved)


if __name__ == "__main__":
    main()
