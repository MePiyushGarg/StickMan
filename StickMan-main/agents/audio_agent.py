"""Agent 5 - Dojo Audio & 3-Layer SFX Agent.

Input : script.json, timing.json, voice.wav, beats.json
Output: work/<id>/mix.wav  (44.1kHz stereo, -14 LUFS)

Features:
  - Picks random variations inside assets/sfx/<bucket>/ with ±6% pitch jitter.
  - Stacks 3 layers on major strikes: whoosh + heavy_impact/clash/slash + sub_drop.
  - Ducks & low-passes music during silence_drop realization beat + adds heartbeat.
  - Triggers unlock chime when the RPG skill card appears.
"""
import random
import sys
from pathlib import Path

from .beat_mapper import pick_music
from .common import ASSETS, DATA, jload, log, run as sh, theme, workdir

BUCKETS = (
    "whoosh", "light_hit", "heavy_impact", "slash", "clash",
    "power_up", "sub_drop", "shatter", "heartbeat", "unlock",
)
LEGACY_MAP = {"pop": "light_hit", "vine_boom": "sub_drop", "ding": "unlock", "scribble": "slash"}


def pick_sfx(name, rnd):
    bucket = LEGACY_MAP.get(name, name)
    if bucket not in BUCKETS:
        bucket = "whoosh"
    folder = ASSETS / "sfx" / bucket
    if folder.is_dir():
        files = sorted(p for p in folder.glob("*.wav") if p.stat().st_size > 200)
        if files:
            return rnd.choice(files)
    flat = ASSETS / "sfx" / f"{bucket}.wav"
    if flat.exists():
        return flat
    # Fallback guaranteed stem
    for fb in ("heavy_impact", "whoosh"):
        p = ASSETS / "sfx" / f"{fb}.wav"
        if p.exists():
            return p
    raise FileNotFoundError(f"Missing SFX asset for {bucket} in {ASSETS / 'sfx'}")


def _synth_fallback_bed(path, dur, mood):
    base = {"tense": 98.0, "dark": 82.4, "uplifting": 146.8}.get(mood, 98.0)
    expr = (
        f"0.16*sin(2*PI*{base}*t)+0.12*sin(2*PI*{base*1.5}*t)"
        f"+0.08*sin(2*PI*{base*2}*t)*sin(2*PI*2.2*t)"
    )
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':d={dur}:s=44100",
        "-af", "lowpass=f=1500,tremolo=f=2.3:d=0.4", "-ar", "44100", "-ac", "1", path])


def build_sfx_events(sc, tm, th, seed):
    """Returns list of (timestamp_s, bucket_name, gain_db, pitch_factor)."""
    rnd = random.Random(str(seed))
    jitter_pct = float((th.get("audio") or {}).get("sfx_jitter_pct", 6)) / 100.0

    def jit():
        return round(1.0 + rnd.uniform(-jitter_pct, jitter_pct), 3)

    events = []
    # Cold-open frame 1 hit stack
    intro_sfx = (th.get("audio") or {}).get("intro_sfx", "heavy_impact")
    events.append((0.02, "whoosh", -11, jit()))
    events.append((0.05, intro_sfx, -6, jit()))
    events.append((0.05, "sub_drop", -8, jit()))

    for s, t in zip(sc["scenes"], tm["scenes"]):
        ts = float(t["start"])
        if ts < 0.15:
            continue
        sfx = s.get("sfx")
        poses = {c.get("pose") for c in (s.get("chars") or [])}

        if s.get("silence_drop"):
            events.append((ts + 0.05, "heartbeat", -5, 1.0))
            if "crater_down" in poses or "down" in poses:
                events.append((ts, "sub_drop", -8, jit()))
            continue

        if s.get("skill_card"):
            events.append((ts + 0.04, "unlock", -6, 1.0))
            events.append((ts + 0.04, "whoosh", -14, jit()))
            continue

        # 3-layer stack on heavy hits / clashes / finishers
        if sfx in ("heavy_impact", "clash", "shatter") or bool(poses & {"clash", "crater_down", "beam_clash", "uppercut", "roundhouse"}):
            lead = max(0.0, ts - 0.08)
            events.append((lead, "whoosh", -13, jit()))
            primary = sfx if sfx in ("heavy_impact", "clash", "shatter") else ("clash" if "clash" in poses else "heavy_impact")
            events.append((ts, primary, -6, jit()))
            events.append((ts + 0.01, "sub_drop", -9, jit()))
        elif sfx == "slash" or "slash" in poses:
            events.append((max(0.0, ts - 0.05), "whoosh", -13, jit()))
            events.append((ts, "slash", -7, jit()))
        elif sfx == "power_up" or "power" in poses or "blast" in poses:
            events.append((ts, "power_up", -8, jit()))
            if "blast" in poses or "beam_clash" in poses:
                events.append((ts + 0.18, "sub_drop", -8, jit()))
        elif sfx == "light_hit" or bool(poses & {"punch", "kick", "combo_flurry"}):
            events.append((max(0.0, ts - 0.05), "whoosh", -15, jit()))
            events.append((ts, "light_hit", -9, jit()))
            if "combo_flurry" in poses:
                events.append((ts + 0.18, "light_hit", -10, jit()))
                events.append((ts + 0.34, "heavy_impact", -8, jit()))
        elif sfx:
            events.append((ts, sfx, -9, jit()))
        else:
            events.append((ts, "whoosh", -19, jit()))

    # Keep total ffmpeg inputs reasonable (< 52 SFX nodes)
    return events[:48]


def _silence_windows(sc, tm):
    wins = []
    for s, t in zip(sc["scenes"], tm["scenes"]):
        if s.get("silence_drop"):
            wins.append((round(float(t["start"]), 2), round(float(t["end"]), 2)))
    return wins


def run_agent(item):
    wd = workdir(item["id"])
    sc, tm, th = jload(wd / "script.json"), jload(wd / "timing.json"), theme()
    D = float(tm["video_duration"])
    audio_cfg = th.get("audio") or {}
    mood = sc.get("mood") or audio_cfg.get("default_mood", "tense")
    music_vol = float(audio_cfg.get("music_volume_db", -14))

    beats = jload(wd / "beats.json", {}) or {}
    music = None
    if beats.get("music_file"):
        cand = ASSETS / "music" / beats["music_file"]
        if cand.exists():
            music = cand
    if music is None:
        music = pick_music(mood, item["id"])
    if music is None:
        music = wd / "bed.wav"
        _synth_fallback_bed(music, D + 1.0, mood)
        log(f"music: synthesized fallback {mood} bed")
    else:
        log(f"music: {music.name}")

    rnd = random.Random(str(item["id"]))
    events = build_sfx_events(sc, tm, th, item["id"])
    sil_wins = _silence_windows(sc, tm) if audio_cfg.get("silence_drop_before_lesson", True) else []

    inputs = ["-i", str(wd / "voice.wav"), "-stream_loop", "-1", "-i", str(music)]
    # Build music filter with silence-drop volume dip
    m_filters = [
        f"atrim=0:{D}",
        "asetpts=PTS-STARTPTS",
        f"volume={music_vol}dB",
        "afade=t=in:d=0.35",
        f"afade=t=out:st={max(0.1, D - 1.1):.2f}:d=1.1",
    ]
    if sil_wins:
        for w0, w1 in sil_wins:
            m_filters.append(f"volume=enable='between(t,{w0},{w1})':volume=0.18")
            m_filters.append(f"lowpass=enable='between(t,{w0},{w1})':f=380")

    chains = [
        f"[0:a]apad=whole_dur={D},asplit=2[vo][sc]",
        f"[1:a]{','.join(m_filters)}[m]",
        "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=400[md]",
    ]
    labels = ["[vo]", "[md]"]

    for i, (ts, name, vol, pitch) in enumerate(events):
        wav = pick_sfx(name, rnd)
        inputs += ["-i", str(wav)]
        ms = max(0, int(ts * 1000))
        # Pitch jitter via asetrate + aresample (safe, built-in to every ffmpeg build)
        sr_j = int(44100 * pitch)
        chains.append(
            f"[{i + 2}:a]aresample=44100,asetrate={sr_j},aresample=44100,"
            f"adelay={ms}|{ms},volume={vol}dB[s{i}]"
        )
        labels.append(f"[s{i}]")

    chains.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=first,"
        f"alimiter=limit=0.95,loudnorm=I=-14:TP=-1.5:LRA=11[out]"
    )
    sh(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(chains), "-map", "[out]",
        "-ar", "44100", "-ac", "2", wd / "mix.wav"])
    log(f"audio: mixed {len(events)} layered sfx cues, silence_drops={len(sil_wins)}")


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
