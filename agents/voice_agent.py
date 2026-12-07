"""Agent 4 (runs before motion) - Voiceover Agent.

Input : script.json
Output: voice.wav (-14 LUFS, trailing silence trimmed), timing.json (word timestamps + scene times)

ElevenLabs (TTS_PROVIDER=elevenlabs + TTS_API_KEY) returns character alignment, converted to words.
Edge-TTS (free default) streams WordBoundary events. Only TRAILING silence is trimmed so word
timestamps stay frame-accurate (trimming leading/middle silence would shift them).
"""
import asyncio
import base64
import os
import sys

import requests

from .common import DATA, jload, jsave, log, probe_duration, run as sh, theme, workdir


# ---------- providers ----------
def tts_edge(text, out_mp3, voice, rate):
    import edge_tts

    async def go():
        try:
            com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
        except TypeError:  # older edge-tts: WordBoundary is already the default
            com = edge_tts.Communicate(text, voice, rate=rate)
        words, sents = [], []
        with open(out_mp3, "wb") as f:
            async for ch in com.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    s = ch["offset"] / 1e7
                    words.append({"w": ch["text"], "s": s, "e": s + ch["duration"] / 1e7})
                elif ch["type"] == "SentenceBoundary":  # newer service versions only send these
                    s = ch["offset"] / 1e7
                    sents.append((ch["text"], s, s + ch["duration"] / 1e7))
        if not words and sents:  # spread each sentence's words across its time span
            for t, s0, e0 in sents:
                ws = t.split()
                tot = sum(len(w) for w in ws) or 1
                cur = s0
                for w in ws:
                    d = (e0 - s0) * len(w) / tot
                    words.append({"w": w, "s": cur, "e": cur + d})
                    cur += d
        return words

    return asyncio.run(go())


def tts_eleven(text, out_mp3, voice_id):
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": os.environ["TTS_API_KEY"]},
        json={"text": text, "model_id": "eleven_multilingual_v2",
              "voice_settings": {"stability": 0.4, "similarity_boost": 0.75, "style": 0.35,
                                 "use_speaker_boost": True}},
        timeout=180)
    r.raise_for_status()
    j = r.json()
    open(out_mp3, "wb").write(base64.b64decode(j["audio_base64"]))
    al = j["alignment"]
    chars, st, en = al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]
    words, cur, s0, e0 = [], "", None, None
    for c, s, e in zip(chars, st, en):
        if c.isspace():
            if cur:
                words.append({"w": cur, "s": s0, "e": e0})
            cur, s0 = "", None
        else:
            if s0 is None:
                s0 = s
            cur += c
            e0 = e
    if cur:
        words.append({"w": cur, "s": s0, "e": e0})
    return words


def even_words(text, dur):
    ws = text.split()
    tot = sum(len(w) for w in ws)
    t, out = 0.0, []
    for w in ws:
        d = dur * len(w) / tot
        out.append({"w": w, "s": t, "e": t + d})
        t += d
    return out


# ---------- main ----------
def run_agent(item):
    wd = workdir(item["id"])
    sc = jload(wd / "script.json")
    th = theme()
    text = " ".join(s["narration"].strip() for s in sc["scenes"])
    raw = wd / "voice_raw.mp3"
    words = None
    if os.getenv("TTS_PROVIDER", "edge").lower() == "elevenlabs" and os.getenv("TTS_API_KEY"):
        try:
            words = tts_eleven(text, raw, th["audio"]["voice"]["elevenlabs_voice_id"])
            log("voice: ElevenLabs")
        except Exception as e:
            log("ElevenLabs failed, falling back to Edge-TTS:", str(e)[:200])
    if words is None:
        v = th["audio"]["voice"]
        words = tts_edge(text, raw, v["edge_voice"], v.get("edge_rate", "+0%"))
        log("voice: Edge-TTS")

    # trim trailing silence only, then normalise loudness to -14 LUFS
    wav = wd / "voice.wav"
    sh(["ffmpeg", "-y", "-i", raw, "-af",
         "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse,"
         "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "1", wav])
    dur = probe_duration(wav)
    if not words:
        words = even_words(text, dur)
    for w in words:
        w["s"], w["e"] = round(min(w["s"], dur), 3), round(min(w["e"], dur), 3)

    # scene timing from words (cumulative-word proportional map -> robust to tokenisation differences)
    counts = [len(s["narration"].split()) for s in sc["scenes"]]
    total, nb = sum(counts), len(words)
    scenes, cum = [], 0
    for i, c in enumerate(counts):
        a = words[min(nb - 1, round(cum / total * nb))]["s"] if i else 0.0
        cum += c
        b = words[min(nb - 1, round(cum / total * nb))]["s"] if i < len(counts) - 1 else dur + 0.4
        scenes.append({"n": i + 1, "start": round(a, 3), "end": round(max(b, a + 0.4), 3)})
    scenes[-1]["end"] = round(dur + 0.4, 3)
    jsave(wd / "timing.json", {"voice_duration": round(dur, 3), "video_duration": round(dur + 0.4, 3),
                               "words": words, "scenes": scenes})
    log(f"voice: {dur:.1f}s, {len(words)} words")


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
