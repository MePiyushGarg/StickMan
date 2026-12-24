"""Fixed original cast and originality guard."""
import re

FIGHTERS = {
    "hero":  {"name": "RED",   "color": "#FF4D4D", "accessory": "scarf",   "voice": "hero",       "role": "hot-headed brawler"},
    "blue":  {"name": "BLUE",  "color": "#4DA6FF", "accessory": "none",    "voice": "male_deep",  "role": "calm swordsman"},
    "green": {"name": "GREEN", "color": "#4DFF88", "accessory": "cap",     "voice": "male_young", "role": "trickster"},
    "black": {"name": "BLACK", "color": "#9A7BFF", "accessory": "tophat",  "voice": "old_man",    "role": "rival (black body, violet outline)"},
}
BANNED = re.compile(r"\b(naruto|sasuke|goku|vegeta|dragon ?ball|one piece|luffy|zoro|demon slayer|tanjiro|"
                    r"jujutsu|gojo|sukuna|marvel|avengers|spider-?man|batman|superman|star wars|jedi|"
                    r"minecraft|fortnite|mario|pokemon|solo leveling|attack on titan|bleach|john wick)\b", re.I)


def is_original(text):
    return not BANNED.search(text or "")
