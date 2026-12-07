"""Thin JSON-mode LLM client (Gemini or OpenAI) over plain REST - no SDK needed.

Env:
  LLM_PROVIDER  gemini (default) | openai
  LLM_API_KEY   required
  LLM_MODEL     optional override (defaults below; change if a model is retired)
"""
import json
import os
import re
import time

import requests

DEFAULT_MODELS = {"gemini": "gemini-2.5-flash", "openai": "gpt-4o-mini"}


def _extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", text, flags=re.S)
        if not m:
            raise
        return json.loads(m.group(1))


def _call(system, prompt, temperature):
    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    key = os.environ["LLM_API_KEY"]
    model = os.getenv("LLM_MODEL") or DEFAULT_MODELS[provider]
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
        }
        r = requests.post(url, params={"key": key}, json=body, timeout=120)
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    body = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    }
    r = requests.post("https://api.openai.com/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}"}, json=body, timeout=120)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def generate_json(system, prompt, temperature=0.8, retries=3):
    last = None
    for i in range(retries):
        try:
            return _extract_json(_call(system, prompt, temperature))
        except Exception as e:  # network, rate limit, bad JSON
            last = e
            time.sleep(4 * (i + 1))
    raise RuntimeError(f"LLM call failed after {retries} tries: {last}")
