import json
from openai import OpenAI
from .config import read_json, setting

def generate_story(kind: str) -> dict:
    client = OpenAI(api_key=setting("OPENAI_API_KEY"))
    settings = read_json("config/settings.json")
    bible = read_json("config/characters.json")
    duration = settings["shorts_duration_seconds"] if kind == "short" else settings["long_duration_seconds"]
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "title": {"type": "string"},
            "description": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "hook": {"type": "string"},
            "scenes": {
                "type": "array",
                "minItems": 3,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "duration": {"type": "integer"},
                        "location": {"type": "string"},
                        "action": {"type": "string"},
                        "camera": {"type": "string"},
                        "caption": {"type": "string"},
                        "characters": {"type": "array", "items": {"type": "string"}},
                        "mood": {"type": "string"}
                    },
                    "required": ["duration", "location", "action", "camera", "caption", "characters", "mood"]
                }
            },
            "ending": {"type": "string"},
            "narration": {"type": "string"}
        },
        "required": ["title", "description", "tags", "hook", "scenes", "ending", "narration"]
    }
    prompt = f'''
Create a completely original {kind} for a continuing animated action series.
Target runtime: about {duration} seconds. Language: {settings["language"]}.
Series bible: {json.dumps(bible, ensure_ascii=False)}
Visual style: {settings["visual_style"]}
Rules:
- Create fresh choreography and story beats; never imitate a named channel, film, game, creator or existing scene.
- Use only characters from the bible.
- Each scene must be visually filmable by a simple 2D animator.
- Give the opening a strong visual hook in the first 2 seconds.
- Use concise on-screen captions; provide a natural English narration track that complements the action.
- For a Short, create a self-contained micro-story with a satisfying payoff.
- For a long episode, use setup, escalation, reversal, climax and ending.
- Make scene durations sum to approximately {duration} seconds.
Return only the requested structured object.
'''
    response = client.responses.create(
        model=setting("OPENAI_MODEL", "gpt-4.1-mini"),
        input=prompt,
        text={"format": {"type": "json_schema", "name": "animation_story", "strict": True, "schema": schema}}
    )
    return json.loads(response.output_text)
