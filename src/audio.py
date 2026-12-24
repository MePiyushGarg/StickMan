import math, struct, wave, subprocess
from pathlib import Path
from .config import setting

def make_original_sound_bed(path: Path, seconds: float, sample_rate=44100):
    """Create a quiet, original synthetic ambient pulse; no third-party music."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n=int(seconds*sample_rate)
    with wave.open(str(path),"wb") as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(sample_rate)
        chunk=bytearray()
        for i in range(n):
            t=i/sample_rate
            fade=min(1,t/1.5,max(0,(seconds-t)/2))
            val=(0.045*math.sin(2*math.pi*55*t)+0.018*math.sin(2*math.pi*(82+3*math.sin(t))*t))*fade
            chunk.extend(struct.pack("<h",int(max(-1,min(1,val))*32767)))
        wav.writeframes(chunk)

def mix_audio(video: Path, voice: Path|None, out: Path):
    ffmpeg=setting("FFMPEG_BIN","ffmpeg")
    duration_probe=subprocess.run([ffmpeg,"-i",str(video)],capture_output=True,text=True).stderr
    import re
    m=re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)",duration_probe)
    seconds=(int(m.group(1))*3600+int(m.group(2))*60+float(m.group(3))) if m else 45
    bed=video.with_suffix(".bed.wav")
    make_original_sound_bed(bed,seconds)
    if voice and voice.exists():
        cmd=[ffmpeg,"-y","-i",str(video),"-i",str(bed),"-i",str(voice),
             "-filter_complex","[1:a]volume=0.22[bed];[2:a]volume=1.0[vo];[bed][vo]amix=inputs=2:duration=longest:dropout_transition=2[a]",
             "-map","0:v:0","-map","[a]","-c:v","copy","-c:a","aac","-b:a","192k","-shortest",str(out)]
    else:
        cmd=[ffmpeg,"-y","-i",str(video),"-i",str(bed),"-map","0:v:0","-map","1:a:0",
             "-c:v","copy","-c:a","aac","-shortest",str(out)]
    subprocess.run(cmd,check=True,capture_output=True)
    bed.unlink(missing_ok=True)
    return out
