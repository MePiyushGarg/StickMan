"""Thin JSON-mode LLM client (Gemini or OpenAI) over plain REST — no SDK needed.

Env:
  LLM_PROVIDER  gemini (default) | openai
  LLM_API_KEY   required
  LLM_MODEL     optional first-choice model; fallbacks are tried automatically

Fixes:
  - Prioritizes active Gemini Flash models (2.5-flash / flash-latest) and dynamically discovers usable ones.
  - Drops 404/retired models immediately so retries never stall on dead names.
  - Scrubs secrets from all logs/exceptions before GitHub commits.
"""
import json
import os
import re
import time

import requests

DEFAULT_MODELS = {
    "gemini": ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest", "gemini-2.5-flash-lite"],
    "openai": ["gpt-4o-mini", "gpt-4.1-mini"],
}
RETRY_STATUS = {404, 408, 429, 500, 502, 503, 504}
_DISCOVERED = {}


def _scrub(s):
    s = re.sub(r"(key|token|secret)=[^&\s'\"]+", r"\1=***", str(s), flags=re.I)
    k = os.getenv("LLM_API_KEY", "")
    return s.replace(k, "***") if len(k) > 6 else s


def _discover_gemini():
    if "gemini" in _DISCOVERED:
        return _DISCOVERED["gemini"]
    found = []
    try:
        r = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": os.environ["LLM_API_KEY"], "pageSize": 200},
            timeout=30,
        )
        r.raise_for_status()
        for m in r.json().get("models", []):
            n = m["name"].split("/")[-1]
            if (
                "generateContent" in m.get("supportedGenerationMethods", [])
                and "flash" in n
                and "2.0" not in n
                and "1.5" not in n
                and not re.search(r"tts|image|live|audio|embed|thinking|exp|robotics|computer|native|omni|video", n)
            ):
                found.append(n)
    except Exception as e:
        print(f"[llm] model discovery skipped: {_scrub(str(e))[:120]}", flush=True)

    def rank(n):
        ver = re.search(r"(\d+(?:\.\d+)?)", n)
        return (
            ("preview" in n) + 2 * ("lite" in n),
            -float(ver.group(1)) if ver else 0.0,
        )

    found.sort(key=rank)
    _DISCOVERED["gemini"] = found
    if found:
        print(f"[llm] usable Gemini models: {found[:8]}", flush=True)
    return found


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


def _models(provider):
    first = os.getenv("LLM_MODEL", "").strip()
    extra = _discover_gemini() if provider == "gemini" else []
    out = ([first] if first else []) + extra[:6] + DEFAULT_MODELS.get(provider, DEFAULT_MODELS["gemini"])
    seen, uniq = set(), []
    for m in out:
        if m and m not in seen:
            seen.add(m)
            uniq.append(m)
    return uniq


def _call(provider, model, system, prompt, temperature):
    key = os.environ["LLM_API_KEY"]
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
        }
        r = requests.post(url, params={"key": key}, json=body, timeout=90)
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    body = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    }
    r = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json=body,
        timeout=90,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def generate_json(system, prompt, temperature=0.8, retries=12):
    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    models = _models(provider)
    dead, last = set(), None
    for i in range(retries):
        model = models[i % len(models)]
        try:
            return _extract_json(_call(provider, model, system, prompt, temperature))
        except requests.HTTPError as e:
            code = e.response.status_code if e.response is not None else 0
            body = _scrub(e.response.text[:400]) if e.response is not None else ""
            flat = " ".join(body.split())[:140]
            last = f"{model}: HTTP {code} {flat}"
            if code not in RETRY_STATUS:
                raise RuntimeError(f"LLM request rejected (HTTP {code}) by {model}: {body[:300]}") from None
            if code == 404:
                dead.add(model)
                models = [m for m in models if m not in dead] or models
                wait = 2
            elif code == 429:
                m = re.search(r"retry in ([\d.]+)s|\"retryDelay\": ?\"(\d+)s", body)
                wait = min(70, float(next(g for g in m.groups() if g)) + 2) if m else min(60, 15 + 10 * (i // 2))
                if "limit: 0" in body or "PerDay" in body:
                    wait = 3
            else:
                wait = 6
        except Exception as e:
            last = f"{model}: {_scrub(str(e))}"
            wait = 6
        print(f"[llm] attempt {i + 1}/{retries} failed ({last[:200]}); next in {int(wait)}s", flush=True)
        time.sleep(wait)
    raise RuntimeError(f"LLM call failed after {retries} tries: {last}")
