"""Hero RIOT + dynamic Rival Weakness roster loaded from config/rivals.json."""
import re

from .common import rivals_db, theme

HERO = {
    "id": "hero",
    "name": "RIOT",
    "color": "#FFE600",
    "secondary": "#FFFFFF",
    "fill_mode": "solid",
    "accessory": "scarf",
    "weapon": "none",
    "voice": "hero",
    "role": "disciplined stickman warrior who loses daily, reads the flaw, learns the counter, and levels up",
}


def get_hero():
    th = theme()
    h = dict(HERO)
    th_hero = th.get("hero") or {}
    h["name"] = th_hero.get("name") or h["name"]
    h["color"] = th_hero.get("color") or (th.get("palette") or {}).get("accent") or h["color"]
    h["accessory"] = th_hero.get("accessory") or h["accessory"]
    return h


def get_rival(rival_id):
    db = rivals_db()
    if rival_id and rival_id in db:
        out = dict(db[rival_id])
        out["id"] = rival_id
        return out
    first_id = next(iter(db), "ego")
    out = dict(db.get(first_id, {
        "name": "EGO",
        "title": "The Mirror Tyrant",
        "color": "#FF2A2A",
        "secondary": "#FFFFFF",
        "fill_mode": "solid",
        "accessory": "crown",
        "weapon": "katana",
        "voice": "rival_deep",
        "arena": "mirror_hall",
        "style": "mirrors RIOT attacks",
        "signature_move": "False Reflection",
        "lesson": "Fight to grow, not to look strong.",
        "skill_unlocked": "Quiet Focus",
        "difficulty": 3,
    }))
    out["id"] = first_id
    return out


def all_rival_ids():
    return list(rivals_db().keys())


# Legacy dict export for backward compatibility with helper scripts
def build_fighters_map():
    m = {"hero": get_hero()}
    for rid, rv in rivals_db().items():
        m[rid] = {**rv, "id": rid}
    m["rival"] = get_rival("ego")
    return m


FIGHTERS = build_fighters_map()

BANNED = re.compile(
    r"\b(naruto|sasuke|itachi|kakashi|goku|vegeta|gohan|frieza|saiyan|kamehameha|dragon ?ball|"
    r"one piece|luffy|zoro|sanji|demon slayer|tanjiro|nezuko|jujutsu|gojo|sukuna|yuji|bankai|"
    r"marvel|avengers|iron ?man|spider-?man|batman|superman|joker|star wars|jedi|sith|"
    r"minecraft|fortnite|mario|pokemon|pikachu|solo leveling|jin-?woo|attack on titan|eren|"
    r"bleach|ichigo|john wick|sonic|hypr|hyun'?s dojo|alan becker|gildedguy)\b",
    re.I,
)


def is_original(text):
    return not BANNED.search(str(text or ""))
