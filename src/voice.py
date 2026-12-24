import os, requests
from pathlib import Path
from .config import ROOT, setting

def create_voiceover(story: dict, out_path: Path):
    """Optional ElevenLabs narration. Returns None when not configured."""
    api_key = setting("ELEVENLABS_API_KEY")
    voice_id = setting("ELEVENLABS_VOICE_ID")
    if not api_key or not voice_id:
        return None
    text = story.get("narration") or story.get("hook") or story.get("description") or ""
    text = text.strip()
    if not text:
        return None
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    response = requests.post(
        url,
        headers={"xi-api-key": api_key, "Content-Type": "application/json",
                 "Accept": "audio/mpeg"},
        json={"text": text, "model_id": "eleven_multilingual_v2",
              "voice_settings": {"stability": 0.48, "similarity_boost": 0.78}},
        timeout=180
    )
    response.raise_for_status()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(response.content)
    return out_path
