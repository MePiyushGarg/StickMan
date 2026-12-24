"""Agent 3B - Beat Mapper (pure NumPy/SciPy — no heavy librosa/numba install).

Input : selected music track (assets/music/*) and timing.json duration
Output: work/<id>/beats.json  {music_file, bpm, beats[], drops[], energy_curve[]}

Used by audio_agent.py (align combat layers & drops) and motion_agent.py (beat-pulse camera/aura hits).
"""
import random
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy import signal

from .common import ASSETS, DATA, jload, jsave, log, theme, workdir

TARGET_SR = 22050


def pick_music(mood, seed):
    music_dir = ASSETS / "music"
    if not music_dir.exists():
        return None
    files = sorted(p for p in music_dir.glob("*") if p.suffix.lower() in (".wav", ".mp3", ".m4a", ".ogg"))
    if not files:
        return None
    rnd = random.Random(str(seed))
    pref = [p for p in files if p.name.lower().startswith(str(mood).lower())]
    pool = pref or files
    return rnd.choice(pool)


def _read_audio_mono(path, tmp_wav=None):
    p = Path(path)
    if p.suffix.lower() == ".wav":
        with wave.open(str(p), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw == 2:
            x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 4:
            x = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        if ch > 1:
            x = x.reshape(-1, ch).mean(axis=1)
        if sr != TARGET_SR and len(x) > 0:
            x = signal.resample_poly(x, TARGET_SR, sr).astype(np.float32)
        return x, TARGET_SR
    # Decode non-WAV (mp3/m4a) via ffmpeg
    out = tmp_wav or p.with_suffix(".decode_tmp.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(p), "-ac", "1", "-ar", str(TARGET_SR), str(out)],
        capture_output=True,
        check=True,
    )
    try:
        return _read_audio_mono(out)
    finally:
        if tmp_wav is None and out.exists():
            out.unlink(missing_ok=True)


def analyze_track(path, total_dur=45.0):
    x, sr = _read_audio_mono(path)
    if len(x) < sr:
        return {"bpm": 138.0, "beats": [round(i * (60 / 138), 3) for i in range(int(total_dur * 138 / 60))], "drops": [4.0, 20.0]}

    # Compute STFT onset envelope (positive spectral flux)
    n_fft, hop = 1024, 256
    _, times, Z = signal.stft(x, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
    mag = np.abs(Z)
    log_mag = np.log1p(10.0 * mag)
    flux = np.maximum(0.0, np.diff(log_mag, axis=1, prepend=log_mag[:, :1])).mean(axis=0)
    fps = sr / hop

    # Smooth lightly & normalize
    if flux.max() > 1e-6:
        flux = flux / flux.max()

    # Estimate BPM via autocorrelation in 90-175 BPM range
    ac = np.correlate(flux - flux.mean(), flux - flux.mean(), mode="full")[len(flux) - 1:]
    min_lag = int(fps * 60.0 / 175.0)
    max_lag = min(len(ac) - 1, int(fps * 60.0 / 90.0))
    if max_lag > min_lag:
        best_lag = min_lag + int(np.argmax(ac[min_lag:max_lag]))
        bpm = float(60.0 * fps / best_lag)
    else:
        bpm = 138.0

    # Pick rhythmic onset peaks inside one loop
    min_dist = max(1, int(fps * 60.0 / max(bpm * 1.35, 100.0)))
    peaks, _ = signal.find_peaks(flux, distance=min_dist, prominence=0.14)
    loop_dur = len(x) / sr
    loop_beats = [float(times[p]) for p in peaks] if len(peaks) >= 4 else [
        i * (60.0 / bpm) for i in range(int(loop_dur * bpm / 60.0))
    ]

    # Tile beat grid cleanly across the full video duration
    all_beats = []
    reps = max(1, int(np.ceil(total_dur / max(0.5, loop_dur))))
    for r in range(reps):
        for b in loop_beats:
            tb = r * loop_dur + b
            if tb <= total_dur + 0.5:
                all_beats.append(round(tb, 3))

    # Identify major energy drops (RMS jumps across ~0.5s windows)
    win = max(1, int(fps * 0.5))
    rms = np.sqrt(np.mean(mag ** 2, axis=0))
    smooth_rms = np.convolve(rms, np.ones(win) / win, mode="same")
    if smooth_rms.max() > 1e-6:
        smooth_rms = smooth_rms / smooth_rms.max()
    d_rms = np.diff(smooth_rms, prepend=smooth_rms[0])
    drop_pks, _ = signal.find_peaks(d_rms, distance=int(fps * 2.5), prominence=0.10)
    loop_drops = [float(times[p]) for p in drop_pks] if len(drop_pks) else [0.0, loop_dur * 0.5]
    drops = []
    for r in range(reps):
        for d in loop_drops:
            td = r * loop_dur + d
            if 0.2 <= td <= total_dur:
                drops.append(round(td, 3))

    # Downsampled 2 Hz energy curve for motion subtle scaling
    step_2hz = max(1, int(fps * 0.5))
    curve = [round(float(v), 3) for v in smooth_rms[::step_2hz]]

    return {
        "music_file": Path(path).name,
        "loop_duration": round(loop_dur, 3),
        "bpm": round(bpm, 1),
        "beats": sorted(set(all_beats)),
        "drops": sorted(set(drops))[:24],
        "energy_curve": curve,
    }


def run(item):
    wd = workdir(item["id"])
    sc = jload(wd / "script.json", {}) or {}
    tm = jload(wd / "timing.json", {}) or {}
    th = theme()
    mood = sc.get("mood") or (th.get("audio") or {}).get("default_mood", "tense")
    total = float(tm.get("video_duration", sc.get("est_duration", 42.0)))
    music = pick_music(mood, item["id"])
    if music is None:
        bpm = 138.0
        out = {
            "music_file": None,
            "loop_duration": 0.0,
            "bpm": bpm,
            "beats": [round(i * 60.0 / bpm, 3) for i in range(int(total * bpm / 60.0) + 1)],
            "drops": [round(total * p, 2) for p in (0.05, 0.28, 0.55, 0.80)],
            "energy_curve": [],
        }
    else:
        out = analyze_track(music, total)
    jsave(wd / "beats.json", out)
    log(f"beats: {out['music_file']} | {out['bpm']} BPM | {len(out['beats'])} beats | {len(out['drops'])} drops")
    return out


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
