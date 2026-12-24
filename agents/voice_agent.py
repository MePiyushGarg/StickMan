"""Agent 4 (runs before motion) - Voiceover Agent, one voice per character.

Input : script.json (cast + scenes with speaker)
Output: voice.wav (-14 LUFS), timing.json (word timestamps, scene start/end/speech, speakers)

Every scene is synthesised separately with its speaker's voice, so scene timing is exact and
word timestamps need no forced alignment. ElevenLabs (TTS_PROVIDER=elevenlabs + TTS_API_KEY) or free Edge-TTS.
Only trailing silence is trimmed per line, so timestamps stay frame-accurate.
"""
import asyncio
import base64
import os
import sys

import requests

from .common import DATA, jload, jsave, log, probe_duration, run as sh, theme, workdir

GAP = 0.10  # seconds of air between lines

# voice tag -> (edge voice, rate, pitch, elevenlabs voice id)
VOICE_MAP = {
    "monster":      ("en-US-EricNeural", "-8%", "-14Hz", "TxGEqnHWrfWFTfGW9XjX"),
    "male_deep":    ("en-US-ChristopherNeural", "+4%", "-6Hz", "TxGEqnHWrfWFTfGW9XjX"),
    "male_young":   ("en-US-GuyNeural", "+10%", "+0Hz", "ErXwobaYiN019PkySvjV"),
    "female":       ("en-US-JennyNeural", "+8%", "+0Hz", "21m00Tcm4TlvDq8ikWAM"),
    "female_young": ("en-US-AriaNeural", "+12%", "+4Hz", "EXAVITQu4vr4xvTIOnpV"),
    "old_man":      ("en-GB-RyanNeural", "-2%", "-8Hz", "pNInz6obpgDQGcFmaJgB"),
}


# ---------- providers ----------
def tts_edge(text, out_mp3, voice, rate="+0%", pitch="+0Hz"):
    import edge_tts

    async def go():
        kw = dict(rate=rate)
        if pitch and pitch != "+0Hz":
            kw["pitch"] = pitch
        try:
            com = edge_tts.Communicate(text, voice, boundary="WordBoundary", **kw)
        except TypeError:  # older edge-tts: WordBoundary is the default
            com = edge_tts.Communicate(text, voice, **kw)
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
        if not words and sents:
            for t, s0, e0 in sents:
                words += even_words(t, e0 - s0, s0)
        return words

    return asyncio.run(go())


def tts_eleven(text, out_mp3, voice_id):
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": os.environ["TTS_API_KEY"]},
        json={"text": text, "model_id": "eleven_multilingual_v2",
              "voice_settings": {"stability": 0.35, "similarity_boost": 0.75, "style": 0.45,
                                 "use_speaker_boost": True}},
        timeout=180)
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


def even_words(text, dur, offset=0.0):
    ws = text.split()
    tot = sum(len(w) for w in ws) or 1
    t, out = offset, []
    for w in ws:
        d = dur * len(w) / tot
        out.append({"w": w, "s": t, "e": t + d})
        t += d
    return out


# ---------- main ----------
def synth_line(text, speaker_voice, th, out_mp3, use_eleven):
    base = th["audio"]["voice"]
    if speaker_voice == "hero" or speaker_voice not in VOICE_MAP:
        edge = (base["edge_voice"], base.get("edge_rate", "+0%"), "+0Hz", base["elevenlabs_voice_id"])
    else:
        edge = VOICE_MAP[speaker_voice]
    if use_eleven:
        try:
            return tts_eleven(text, out_mp3, edge[3])
        except Exception as e:
            log("ElevenLabs failed, falling back to Edge-TTS:", str(e)[:150])
    return tts_edge(text, out_mp3, edge[0], edge[1], edge[2])


def run_agent(item, tts=None):
    wd = workdir(item["id"])
    sc, th = jload(wd / "script.json"), theme()
    voice_of = {c["id"]: c.get("voice", "hero") for c in sc.get("cast", [])}
    use_eleven = os.getenv("TTS_PROVIDER", "edge").lower() == "elevenlabs" and bool(os.getenv("TTS_API_KEY"))
    synth = tts or (lambda text, v, out: synth_line(text, v, th, out, use_eleven))

    parts, all_words, scenes, t = [], [], [], 0.0
    for i, s in enumerate(sc["scenes"]):
        mp3, wav = wd / f"line_{i:02d}.mp3", wd / f"line_{i:02d}.wav"
        words = synth(s["narration"].strip(), voice_of.get(s.get("speaker"), "hero"), mp3)
        sh(["ffmpeg", "-y", "-i", mp3, "-af",
            f"areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,areverse,"
            f"apad=pad_dur={GAP}", "-ar", "44100", "-ac", "1", wav])
        dur = probe_duration(wav)
        speech = max(0.3, dur - GAP)
        if not words:
            words = even_words(s["narration"], speech)
        for w in words:
            all_words.append({"w": w["w"], "s": round(t + min(w["s"], speech), 3),
                              "e": round(t + min(w["e"], speech), 3), "sc": i, "spk": s.get("speaker")})
        scenes.append({"n": i + 1, "start": round(t, 3), "end": round(t + dur, 3), "speech": round(speech, 3),
                       "speaker": s.get("speaker")})
        parts.append(wav)
        t += dur

    lst = wd / "concat.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", wd / "voice_raw.wav"])
    sh(["ffmpeg", "-y", "-i", wd / "voice_raw.wav", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-ar", "44100", "-ac", "1", wd / "voice.wav"])
    total = probe_duration(wd / "voice.wav")
    scenes[-1]["end"] = round(total + 0.4, 3)
    jsave(wd / "timing.json", {"voice_duration": round(total, 3), "video_duration": round(total + 0.4, 3),
                               "words": all_words, "scenes": scenes})
    for p in parts + [wd / "voice_raw.wav"]:
        p.unlink(missing_ok=True)
    for p in wd.glob("line_*.mp3"):
        p.unlink(missing_ok=True)
    log(f"voice: {total:.1f}s, {len(all_words)} words, voices={sorted(set(voice_of.values()))}")


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
