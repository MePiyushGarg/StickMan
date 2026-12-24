"""Fixed original cast and originality guard."""
import re

FIGHTERS = {
    "hero":  {"name": "AREN",  "color": "#FF4D4D", "accessory": "scarf",  "voice": "hero",         "role": "village boy who wants to be a knight like his dad"},
    "blue":  {"name": "MIRA",  "color": "#4DA6FF", "accessory": "hair",   "voice": "female",       "role": "calm swordswoman, first ally"},
    "green": {"name": "PIP",   "color": "#4DFF88", "accessory": "cap",    "voice": "female_young", "role": "quick trickster scout"},
    "black": {"name": "VEX",   "color": "#9A7BFF", "accessory": "none",   "voice": "male_deep",    "role": "rival with a secret"},
    "dad":   {"name": "DORAN", "color": "#FFD24D", "accessory": "tie",    "voice": "old_man",      "role": "Aren's father, a veteran knight"},
    "foe":   {"name": "FOE",   "color": "#FF8A2A", "accessory": "tophat", "voice": "monster",      "role": "this episode's monster or enemy"},
}
BANNED = re.compile(r"\b(naruto|sasuke|goku|vegeta|dragon ?ball|one piece|luffy|zoro|demon slayer|tanjiro|"
                    r"jujutsu|gojo|sukuna|marvel|avengers|spider-?man|batman|superman|star wars|jedi|"
                    r"minecraft|fortnite|mario|pokemon|solo leveling|attack on titan|bleach|john wick)\b", re.I)


def is_original(text):
    return not BANNED.search(text or "")
