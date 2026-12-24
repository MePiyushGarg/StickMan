import json
import os
import requests
import time

from .config import read_json


def generate_story(kind: str) -> dict:
    api_key = os.getenv("LLM_API_KEY")
    model = os.getenv("LLM_MODEL", "gemini-flash-latest")

    if not api_key:
        raise RuntimeError("LLM_API_KEY is missing from GitHub Secrets.")

    settings = read_json("config/settings.json")
    bible = read_json("config/characters.json")

    duration = (
        settings["shorts_duration_seconds"]
        if kind == "short"
        else settings["long_duration_seconds"]
    )

    schema = {
        "type": "OBJECT",
        "properties": {
            "title": {"type": "STRING"},
            "description": {"type": "STRING"},
            "tags": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "hook": {"type": "STRING"},
            "scenes": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "duration": {"type": "INTEGER"},
                        "location": {"type": "STRING"},
                        "action": {"type": "STRING"},
                        "camera": {"type": "STRING"},
                        "caption": {"type": "STRING"},
                        "characters": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"}
                        },
                        "mood": {"type": "STRING"}
                    },
                    "required": [
                        "duration", "location", "action",
                        "camera", "caption", "characters", "mood"
                    ]
                }
            },
            "ending": {"type": "STRING"},
            "narration": {"type": "STRING"}
        },
        "required": [
            "title", "description", "tags", "hook",
            "scenes", "ending", "narration"
        ]
    }

    prompt = f"""
Create a completely original {kind} for a continuing animated action series.

Target runtime: about {duration} seconds.
Language: English.
Series bible: {json.dumps(bible, ensure_ascii=False)}
Visual style: {settings["visual_style"]}

Rules:
- Create fresh choreography and story beats.
- Use only characters from the series bible.
- Make every scene visually filmable by a simple 2D animator.
- Give the opening a strong visual hook in the first 2 seconds.
- Use concise captions and natural English narration.
- For a Short, create a self-contained micro-story with a satisfying payoff.
- For a long episode, use setup, escalation, reversal, climax and ending.
- Make scene durations total approximately {duration} seconds.
- Return only the requested JSON object.
"""

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"models/{model}:generateContent?key={api_key}"
    )

    payload = {
        "contents": [
            {"parts": [{"text": prompt}]}
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": schema,
            "temperature": 0.8
        }
    }

    
response = None

for attempt in range(5):
    try:
        response = requests.post(
            url,
            json=payload,
            timeout=(20, 300)
        )

        if response.status_code not in (408, 429, 500, 502, 503, 504):
            break

        if attempt < 4:
            wait = 2 ** (attempt + 1)
            print(
                f"Gemini temporarily unavailable. "
                f"Retrying in {wait} seconds..."
            )
            time.sleep(wait)

    except (
        requests.exceptions.Timeout,
        requests.exceptions.ConnectionError
    ):
        if attempt == 4:
            raise

        wait = 2 ** (attempt + 1)
        print(f"Connection issue. Retrying in {wait} seconds...")
        time.sleep(wait)


    if response.status_code != 200:
        raise RuntimeError(
            f"Gemini API error {response.status_code}: {response.text[:1500]}"
        )

    data = response.json()

    try:
        text = "".join(
            part.get("text", "")
            for part in data["candidates"][0]["content"]["parts"]
        )
        
    try:
        text = "".join(
            part.get("text", "")
            for part in data["candidates"][0]["content"]["parts"]
        )
        return json.loads(text)

    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Gemini returned an invalid story response: {data}"
        ) from exc
        
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Gemini returned an invalid story response: {data}"
        ) from exc
