"""Agent 5 - Music & SFX Agent.

Input : script.json (mood, scene sfx), timing.json, voice.wav
Output: work/<id>/mix.wav  (voice + ducked music + SFX, normalised to -14 LUFS)

Music comes from assets/music (files starting with the mood). If none exist, a soft ambient bed is
synthesised with FFmpeg. Missing SFX files are synthesised once into assets/sfx.
Ducking: music is set -16 dB, then sidechain-compressed by the voice so it sits near -22 dB under speech.
"""
import random
import sys

from .common import ASSETS, DATA, jload, log, run as sh, theme, workdir

SFX_SYNTH = {
    "whoosh": ["-f", "lavfi", "-i", "anoisesrc=d=0.6:c=pink:a=0.7", "-af",
               "highpass=f=250,lowpass=f=7000,afade=t=in:d=0.25,afade=t=out:st=0.25:d=0.35"],
    "pop": ["-f", "lavfi", "-i", "aevalsrc='sin(2*PI*(500+2500*t)*t)*exp(-30*t)':d=0.15:s=44100"],
    "vine_boom": ["-f", "lavfi", "-i",
                  "aevalsrc='(sin(2*PI*52*t)*exp(-2.5*t)+0.5*sin(2*PI*104*t)*exp(-4*t))*0.9':d=1.0:s=44100"],
    "ding": ["-f", "lavfi", "-i", "aevalsrc='sin(2*PI*1320*t)*exp(-6*t)*0.7':d=0.8:s=44100"],
    "scribble": ["-f", "lavfi", "-i", "anoisesrc=d=0.5:c=white:a=0.35", "-af",
                 "highpass=f=2200,tremolo=f=18:d=0.9,afade=t=out:st=0.3:d=0.2"],
}


def ensure_sfx(name):
    p = ASSETS / "sfx" / f"{name}.wav"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        sh(["ffmpeg", "-y", *SFX_SYNTH[name], "-ar", "44100", "-ac", "1", p])
        log(f"synthesised sfx {name}")
    return p


def pick_music(mood, seed):
    files = [p for p in (ASSETS / "music").glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a")]
    rnd = random.Random(seed)
    m = [p for p in files if p.name.lower().startswith(mood)]
    pool = m or files
    return rnd.choice(sorted(pool)) if pool else None


def synth_bed(path, dur, mood):
    base = {"lofi": 110, "tense": 98, "funny": 130.8, "curious": 123.5, "uplifting": 146.8, "dark": 82.4}.get(mood, 110)
    expr = (f"0.18*sin(2*PI*{base}*t)+0.13*sin(2*PI*{base * 1.5}*t)+0.09*sin(2*PI*{base * 2}*t)"
            f"+0.05*sin(2*PI*{base * 3}*t)*sin(2*PI*0.25*t)")
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':d={dur}:s=44100", "-af",
         "lowpass=f=1800,tremolo=f=0.4:d=0.35", "-ar", "44100", "-ac", "1", path])


def run_agent(item):
    wd = workdir(item["id"])
    sc, tm, th = jload(wd / "script.json"), jload(wd / "timing.json"), theme()
    D = tm["video_duration"]
    mood = sc.get("mood") or th["audio"].get("default_mood", "lofi")
    music = pick_music(mood, item["id"])
    if music is None:
        music = wd / "bed.wav"
        synth_bed(music, D + 1, mood)
        log(f"music: synthesised {mood} bed (add tracks to assets/music)")
    else:
        log(f"music: {music.name}")

    events = [(0.05, th["audio"]["intro_sfx"], -9)]
    for s, t in zip(sc["scenes"], tm["scenes"]):
        if t["start"] < 0.2:
            continue
        events.append((t["start"], s.get("sfx") or "whoosh", -9 if s.get("sfx") else -18))

    inputs = ["-i", str(wd / "voice.wav"), "-stream_loop", "-1", "-i", str(music)]
    chains = [f"[0:a]apad=whole_dur={D},asplit=2[vo][sc]",
              f"[1:a]atrim=0:{D},asetpts=PTS-STARTPTS,volume=-16dB,afade=t=in:d=0.5,afade=t=out:st={D - 1.2}:d=1.2[m]",
              "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=450[md]"]
    labels = ["[vo]", "[md]"]
    for i, (t, name, vol) in enumerate(events):
        inputs += ["-i", str(ensure_sfx(name))]
        ms = int(t * 1000)
        chains.append(f"[{i + 2}:a]adelay={ms}|{ms},volume={vol}dB[s{i}]")
        labels.append(f"[s{i}]")
    chains.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=first,"
                  f"loudnorm=I=-14:TP=-1.5:LRA=11[out]")
    sh(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(chains), "-map", "[out]",
         "-ar", "44100", "-ac", "2", wd / "mix.wav"])
    log(f"audio: mixed {len(events)} sfx cues")


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
