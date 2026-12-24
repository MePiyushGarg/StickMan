"""Arena Designer Agent: invents new arenas every week and saves them to config/arenas.json."""
import re

from . import arenas
from .common import CONFIG, jload, jsave, log
from .fighters import is_original
from .llm import generate_json

PER_RUN, MAX_CUSTOM = 2, 30
SYSTEM = "You are a background artist for a stickman fight channel. Return ONLY valid JSON."


def main():
    saved = jload(CONFIG / "arenas.json", {}) or {}
    if len(saved) >= MAX_CUSTOM:
        return log("arena library is full")
    have = arenas.BUILTIN + list(saved)
    prompt = f"""Design {PER_RUN + 2} amazing, ORIGINAL fight arenas, very different from: {have}.
No places from movies, anime or games. Colours are [r,g,b]; keep sky and floor dark, avoid pure red/blue/green.
Layers are drawn back to front (1-5). kind is one of {arenas.KINDS}. height is 0.05-0.75 of the screen,
count 1-80, speed (particles only) -150 rising to 150 falling.
Output: {{"arenas": [{{"name": "snake_case", "sky_top": [], "sky_bottom": [], "floor": [],
 "layers": [{{"kind": str, "color": [], "height": num, "count": int, "speed": int}}]}}]}}"""
    added = 0
    for a in generate_json(SYSTEM, prompt, temperature=1.0).get("arenas", []):
        try:
            name = re.sub(r"[^a-z0-9]+", "_", a["name"].lower()).strip("_")[:24]
            if name and name not in have and is_original(name.replace("_", " ")):
                saved[name] = arenas.clean(a)
                have.append(name)
                added += 1
                log("new arena:", name)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            log("rejected an arena:", str(e)[:100])
        if added == PER_RUN:
            break
    jsave(CONFIG / "arenas.json", saved)


if __name__ == "__main__":
    main()
