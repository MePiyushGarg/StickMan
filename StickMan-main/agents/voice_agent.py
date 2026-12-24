"""Agent 3 - Voiceover Agent (stoic mentor hero + distinct rival voices).

Input : script.json
Output: work/<id>/voice.wav (-14 LUFS), work/<id>/timing.json

Fixes from v1:
  - Adds retry + fallback voice for Edge-TTS ConnectionClosedBeforeAudio errors.
  - Adds a 0.45s cinematic breath before silence_drop realization scenes so the lesson hits hard.
"""
import asyncio
import base64
import os
import sys
import time

import requests

from .common import DATA, jload, jsave, log, probe_duration, run as sh, theme, workdir

GAP = 0.09
DROP_BREATH = 0.45

VOICE_MAP = {
    "hero":          ("en-US-AndrewNeural", "+2%", "-4Hz", "pNInz6obpgDQGcFmaJgB"),
    "rival_deep":    ("en-US-ChristopherNeural", "-4%", "-10Hz", "TxGEqnHWrfWFTfGW9XjX"),
    "rival_calm":    ("en-GB-RyanNeural", "-5%", "-6Hz", "onwK4e9ZLuTAKqWW03F9"),
    "rival_fast":    ("en-US-GuyNeural", "+10%", "-2Hz", "ErXwobaYiN019PkySvjV"),
    "rival_whisper": ("en-US-EricNeural", "-8%", "-8Hz", "N2lVS1w4EtoT3dr4eOWO"),
    "monster":       ("en-US-EricNeural", "-10%", "-16Hz", "TxGEqnHWrfWFTfGW9XjX"),
}
FALLBACK_EDGE_VOICES = ["en-US-GuyNeural", "en-US-ChristopherNeural", "en-GB-RyanNeural"]


def even_words(text, dur, offset=0.0):
    """Fallback timing weighted by character length + natural pause weight after punctuation."""
    ws = [w.strip() for w in str(text or "").split() if w.strip()]
    if not ws:
        return []

    def weight(w):
        base = max(2, len(w))
        if w.endswith((".", "!", "?")):
            return base + 2.8
        if w.endswith((",", ";", ":", "—", "-")):
            return base + 1.5
        return float(base)

    wts = [weight(w) for w in ws]
    tot = sum(wts) or 1.0
    t, out = float(offset), []
    for w, wt in zip(ws, wts):
        d = float(dur) * wt / tot
        out.append({"w": w, "s": max(0.0, t), "e": max(0.0, t + d)})
        t += d
    return out


def tts_edge(text, out_mp3, voice, rate="+0%", pitch="+0Hz", retries=4):
    import edge_tts

    candidates = [voice] + [v for v in FALLBACK_EDGE_VOICES if v != voice]
    last_err = None
    for attempt in range(retries):
        use_voice = candidates[min(attempt, len(candidates) - 1)]
        try:
            async def go():
                kw = dict(rate=rate)
                if pitch and pitch != "+0Hz":
                    kw["pitch"] = pitch
                try:
                    com = edge_tts.Communicate(text, use_voice, boundary="WordBoundary", **kw)
                except TypeError:
                    com = edge_tts.Communicate(text, use_voice, **kw)
                words, sents = [], []
                with open(out_mp3, "wb") as f:
                    async for ch in com.stream():
                        if ch["type"] == "audio":
                            f.write(ch["data"])
                        elif ch["type"] == "WordBoundary":
                            s = ch["offset"] / 1e7
                            words.append({"w": ch["text"], "s": s, "e": s + ch["duration"] / 1e7})
                        elif ch["type"] == "SentenceBoundary":
                            s = ch["offset"] / 1e7
                            sents.append((ch["text"], s, s + ch["duration"] / 1e7))
                if not words and sents:
                    for t_, s0, e0 in sents:
                        words += even_words(t_, e0 - s0, s0)
                return words

            words = asyncio.run(go())
            if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 400:
                return words
            raise RuntimeError("Empty audio returned by Edge-TTS")
        except Exception as e:
            last_err = e
            wait = 2.0 * (attempt + 1)
            log(f"Edge-TTS attempt {attempt + 1}/{retries} ({use_voice}) failed: {str(e)[:120]}; retry in {wait:.0f}s")
            time.sleep(wait)
    raise RuntimeError(f"Edge-TTS failed after {retries} attempts: {last_err}")


def tts_eleven(text, out_mp3, voice_id):
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": os.environ["TTS_API_KEY"]},
        json={
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.42, "similarity_boost": 0.78, "style": 0.40, "use_speaker_boost": True},
        },
        timeout=180,
    )
    r.raise_for_status()
    j = r.json()
    open(out_mp3, "wb").write(base64.b64decode(j["audio_base64"]))
    al = j["alignment"]
    words, cur, s0, e0 = [], "", None, None
    for c, s, e in zip(al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]):
        if c.isspace():
            if cur:
                words.append({"w": cur, "s": s0, "e": e0})
            cur, s0 = "", None
        else:
            s0 = s if s0 is None else s0
            cur += c
            e0 = e
    if cur:
        words.append({"w": cur, "s": s0, "e": e0})
    return words


def synth_line(text, speaker_voice, th, out_mp3, use_eleven, is_lesson=False):
    base = (th.get("audio") or {}).get("voice") or {}
    if speaker_voice == "hero" or speaker_voice not in VOICE_MAP:
        ev = base.get("edge_voice", "en-US-AndrewNeural")
        er = "-5%" if is_lesson else base.get("edge_rate", "+2%")
        ep = "-6Hz" if is_lesson else base.get("edge_pitch", "-4Hz")
        el = base.get("elevenlabs_voice_id", "pNInz6obpgDQGcFmaJgB")
        spec = (ev, er, ep, el)
    else:
        spec = VOICE_MAP[speaker_voice]
    if use_eleven:
        try:
            return tts_eleven(text, out_mp3, spec[3])
        except Exception as e:
            log("ElevenLabs failed, falling back to Edge-TTS:", str(e)[:140])
    return tts_edge(text, out_mp3, spec[0], spec[1], spec[2])


def run_agent(item, tts=None):
    wd = workdir(item["id"])
    sc, th = jload(wd / "script.json"), theme()
    voice_of = {c["id"]: c.get("voice", "hero") for c in sc.get("cast", [])}
    use_eleven = os.getenv("TTS_PROVIDER", "edge").lower() == "elevenlabs" and bool(os.getenv("TTS_API_KEY"))
    synth = tts or (lambda text, v, out, is_les: synth_line(text, v, th, out, use_eleven, is_les))

    parts, all_words, scenes, t = [], [], [], 0.0
    for i, s in enumerate(sc["scenes"]):
        mp3, wav = wd / f"line_{i:02d}.mp3", wd / f"line_{i:02d}.wav"
        is_lesson = bool(s.get("silence_drop") or s.get("beat_role") in ("realization", "unlock"))
        lead_pad = DROP_BREATH if s.get("silence_drop") else 0.0
        narr_clean = " ".join(str(s.get("narration", "")).replace("\u200b", "").split())
        words = synth(narr_clean, voice_of.get(s.get("speaker"), "hero"), mp3, is_lesson)

        af = (
            f"areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,areverse,"
            f"{f'adelay={int(lead_pad*1000)}|{int(lead_pad*1000)},' if lead_pad > 0 else ''}"
            f"apad=pad_dur={GAP}"
        )
        sh(["ffmpeg", "-y", "-i", mp3, "-af", af, "-ar", "44100", "-ac", "1", wav])
        dur = probe_duration(wav)
        speech = max(0.3, dur - GAP - lead_pad)
        if not words:
            words = even_words(s["narration"], speech)
        for w in words:
            ws_t = max(0.0, min(float(w["s"]), speech))
            we_t = max(ws_t, min(float(w["e"]), speech))
            all_words.append({
                "w": str(w["w"]).strip(),
                "s": round(t + lead_pad + ws_t, 3),
                "e": round(t + lead_pad + we_t, 3),
                "sc": i,
                "spk": s.get("speaker"),
            })
        scenes.append({
            "n": i + 1,
            "start": round(t, 3),
            "end": round(t + dur, 3),
            "speech": round(speech, 3),
            "lead_pad": round(lead_pad, 3),
            "speaker": s.get("speaker"),
        })
        parts.append(wav)
        t += dur

    lst = wd / "concat.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", wd / "voice_raw.wav"])
    sh(["ffmpeg", "-y", "-i", wd / "voice_raw.wav", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-ar", "44100", "-ac", "1", wd / "voice.wav"])
    total = probe_duration(wd / "voice.wav")
    scenes[-1]["end"] = round(total + 0.5, 3)
    jsave(wd / "timing.json", {
        "voice_duration": round(total, 3),
        "video_duration": round(total + 0.5, 3),
        "words": all_words,
        "scenes": scenes,
    })
    for p in parts + [wd / "voice_raw.wav"]:
        p.unlink(missing_ok=True)
    for p in wd.glob("line_*.mp3"):
        p.unlink(missing_ok=True)
    log(f"voice: {total:.1f}s, {len(all_words)} words, voices={sorted(set(voice_of.values()))}")


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
