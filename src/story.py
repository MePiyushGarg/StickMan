"""Story generation for StickMan / The Stick Riot.

Uses the free Gemini API when available. If Gemini is unavailable, returns a
complete locally generated story so a temporary API outage does not stop a build.
Requires only the existing `requests` dependency.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = ROOT / "config" / "settings.json"
CHARACTERS_PATH = ROOT / "config" / "characters.json"


def _read_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return default


def _load_project_data() -> tuple[dict, Any]:
    settings = _read_json(SETTINGS_PATH, {})
    characters = _read_json(CHARACTERS_PATH, {})
    if not isinstance(settings, dict):
        settings = {}
    return settings, characters


def _duration_for(kind: str, settings: dict) -> int:
    if kind == "long":
        return int(settings.get("long_duration_seconds", 240))
    return int(settings.get("shorts_duration_seconds", 42))


def _fallback_story(kind: str, duration: int, characters: Any) -> dict:
    """A valid original story used when Gemini is missing or temporarily down."""
    if isinstance(characters, dict):
        character_names = list(characters.keys())
    elif isinstance(characters, list):
        character_names = [
            str(item.get("name", "Kairo")) if isinstance(item, dict) else str(item)
            for item in characters
        ]
    else:
        character_names = []

    known = {name.lower(): name for name in character_names}
    kairo = known.get("kairo", "Kairo")
    vexa = known.get("vexa", "Vexa")
    bront = known.get("bront", "Bront")

    if kind == "long":
        beats = [
            ("The Signal", "A strange pulse tears across the night sky. Kairo discovers a glowing rift above the abandoned city.", "Kairo follows the signal while Vexa warns that the rift is growing.", "wide establishing shot, then slow push-in"),
            ("The Warning", "Vexa scans the rift and sees three energy waves approaching.", "The team argues: close the rift now or learn what is calling them.", "medium two-shot with a slow orbit"),
            ("The Arrival", "Bront steps between the team and a shadow creature emerging from the rift.", "Bront holds the line while Kairo searches for the rift's anchor.", "low-angle hero shot, quick tracking move"),
            ("The Discovery", "Kairo notices the rift reacts to the team's combined energy.", "Vexa redirects the energy while Bront protects the others.", "close-up inserts, then overhead view"),
            ("The Counterattack", "The shadow creature strikes. The city lights flicker as the rift surges.", "The team combines their powers in a coordinated counterattack.", "fast side tracking shot with impact shake"),
            ("The Choice", "The rift begins collapsing, but a faint signal remains on the other side.", "Kairo chooses to seal it, knowing the signal may return.", "close-up on Kairo, then wide silhouette"),
            ("Afterglow", "The sky clears. A tiny symbol glows where the rift had been.", "Vexa saves the symbol's coordinates. The next mystery has begun.", "slow pull-back, hold on glowing symbol"),
        ]
    else:
        beats = [
            ("A Signal in the Sky", "A bright crack opens above the city. Kairo looks up as the street lights go dark.", "Kairo: That wasn't there a second ago.", "wide shot, quick push-in"),
            ("Vexa's Warning", "Vexa's scanner flashes as energy gathers around the crack.", "Vexa: Whatever is coming through, it's getting closer.", "close-up on scanner, then medium shot"),
            ("Bront Holds the Line", "A shadow creature drops into the street. Bront steps forward to protect the team.", "Bront: Get to the rift. I'll hold it here!", "low-angle shot, short tracking move"),
            ("The Team Strikes", "Kairo and Vexa combine their energy. The creature is pushed back toward the crack.", "Kairo: Together. Now!", "fast side shot, brief impact shake"),
            ("Not Over Yet", "The crack closes, leaving a small glowing symbol floating in the air.", "Vexa: The signal is still active. This was only the beginning.", "slow pull-back, hold on the symbol"),
        ]

    base = duration // len(beats)
    remainder = duration % len(beats)
    scenes = []
    for index, (title, visual, action, camera) in enumerate(beats):
        scene_duration = base + (1 if index < remainder else 0)
        scenes.append({
            "scene_number": index + 1,
            "title": title,
            "duration": scene_duration,
            "duration_seconds": scene_duration,
            "location": "Rift City",
            "visual": visual,
            "action": action,
            "camera": camera,
            "characters": [kairo, vexa, bront],
            "dialogue": action if ":" in action else "",
            "caption": title.upper(),
            "sound_effect": "cinematic energy pulse",
        })

    narration = (
        "A strange signal opened a rift above the city. Kairo, Vexa, and Bront "
        "stood together against the danger. They closed the rift, but the glowing "
        "symbol left behind proved that the mystery was not over."
    )
    return {
        "title": "RIFTBOUND: The Signal Returns",
        "description": "An original anime-inspired action short from The Stick Riot.",
        "tags": ["anime", "stickman", "animation", "action", "Riftbound", "TheStickRiot"],
        "hook": "A mysterious rift opens above the city. What comes through?",
        "scenes": scenes,
        "ending": "The rift is closed, but a mysterious symbol remains.",
        "narration": narration,
    }


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        value = json.loads(text[start:end + 1])
        if isinstance(value, dict):
            return value
    raise ValueError("Gemini did not return a valid JSON object.")


def _normalise_story(data: dict, fallback: dict, duration: int) -> dict:
    """Fill missing fields and ensure scenes are usable by the animation pipeline."""
    result = dict(fallback)
    for key in ("title", "description", "tags", "hook", "ending", "narration"):
        value = data.get(key)
        if value not in (None, "", []):
            result[key] = value

    raw_scenes = data.get("scenes")
    if isinstance(raw_scenes, list) and raw_scenes:
        clean_scenes = []
        for index, item in enumerate(raw_scenes):
            if not isinstance(item, dict):
                continue
            default_scene = fallback["scenes"][min(index, len(fallback["scenes"]) - 1)]
            scene = dict(default_scene)
            scene.update(item)
            scene["scene_number"] = index + 1
            scene.setdefault("duration", default_scene["duration"])
            scene.setdefault("duration_seconds", scene["duration"])
            scene.setdefault("title", f"Scene {index + 1}")
            scene.setdefault("visual", scene.get("description", "The characters face a new challenge."))
            scene.setdefault("action", scene.get("visual", "The characters move into action."))
            scene.setdefault("camera", "cinematic medium shot")
            scene.setdefault("characters", default_scene["characters"])
            scene.setdefault("dialogue", "")
            scene.setdefault("caption", scene["title"])
            clean_scenes.append(scene)
        if clean_scenes:
            result["scenes"] = clean_scenes

    if not isinstance(result.get("tags"), list):
        result["tags"] = fallback["tags"]
    if not isinstance(result.get("scenes"), list) or not result["scenes"]:
        result["scenes"] = fallback["scenes"]
    result["target_duration_seconds"] = duration
    return result


def generate_story(kind: str) -> dict:
    """Generate a short or long episode story and return a Blender-friendly dict."""
    kind = "long" if str(kind).lower() == "long" else "short"
    settings, characters = _load_project_data()
    duration = _duration_for(kind, settings)
    fallback = _fallback_story(kind, duration, characters)

    api_key = (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("LLM_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
    )
    if not api_key:
        print("No Gemini API key found; using the built-in story so the build can continue.")
        return fallback

    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    model = model.removeprefix("models/")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{model}:generateContent"
    )

    prompt = f"""
Write an original anime-inspired action story for the YouTube channel The Stick Riot.
Video type: {kind}. Target duration: about {duration} seconds.
Language: English. Use only these established characters and preserve their identities:
{json.dumps(characters, ensure_ascii=False)}

Return ONLY one valid JSON object with these keys:
title (string), description (string), tags (array of strings), hook (string),
scenes (array), ending (string), narration (string).
Each scene must contain: title, duration (number of seconds), location, visual,
action, camera, characters (array of names), dialogue, caption, sound_effect.
Make the total scene duration approximately {duration} seconds.
Make the opening visually exciting, keep the action easy for a simple Blender
stick-character animation to depict, and give the ending a clear payoff.
Do not add markdown fences or text outside the JSON.
"""

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.7,
        },
    }

    retryable_statuses = {408, 429, 500, 502, 503, 504}
    for attempt in range(4):
        try:
            response = requests.post(
                url,
                params={"key": api_key},
                json=payload,
                timeout=(20, 120),
            )
            if response.status_code in retryable_statuses:
                if attempt < 3:
                    wait_seconds = min(2 ** (attempt + 1), 12)
                    print(f"Gemini temporarily unavailable ({response.status_code}); retrying in {wait_seconds}s.")
                    time.sleep(wait_seconds)
                    continue
            response.raise_for_status()
            body = response.json()
            parts = body.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            generated_text = "".join(
                part.get("text", "") for part in parts if isinstance(part, dict)
            )
            story_data = _extract_json(generated_text)
            return _normalise_story(story_data, fallback, duration)

        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as error:
            if attempt < 3:
                wait_seconds = min(2 ** (attempt + 1), 12)
                print(f"Story generation attempt {attempt + 1} failed: {error}. Retrying in {wait_seconds}s.")
                time.sleep(wait_seconds)
            else:
                print(f"Gemini unavailable after retries; using built-in story. Reason: {error}")

    return fallback
