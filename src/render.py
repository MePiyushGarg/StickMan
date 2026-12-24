import json
import os
import subprocess
import tempfile
from pathlib import Path
from .config import ROOT, setting

def render_video(story: dict, kind: str, preview: bool = False) -> Path:
    """Render animated scenes using Blender background mode."""
    output_dir=ROOT/"output"
    output_dir.mkdir(exist_ok=True)
    safe="".join(ch for ch in story.get("title","episode") if ch.isalnum() or ch in "-_ ")[:55].strip().replace(" ","_")
    final=output_dir/f"{kind}_{safe or 'episode'}.mp4"
    story_file=output_dir/f"{kind}_story.json"
    story_file.write_text(json.dumps(story,ensure_ascii=False,indent=2),encoding="utf-8")
    blender=setting("BLENDER_BIN","blender")
    ffmpeg=setting("FFMPEG_BIN","ffmpeg")
    fps=setting("FPS","30")
    env=os.environ.copy()
    if preview:
        width,height=(540,960) if kind=="short" else (960,540)
        fps="15"
        env.update({
            "VIDEO_WIDTH":str(width),
            "VIDEO_HEIGHT":str(height),
            "FPS":fps,
        })
        print(f"Rendering preview at {width}x{height}, {fps} fps.")
    script=ROOT/"blender"/"animate.py"
    with tempfile.TemporaryDirectory(prefix="stickman-frames-") as frame_dir:
        cmd=[blender,"-b","--python",str(script),"--",str(story_file),str(final),frame_dir,kind]
        subprocess.run(cmd,check=True,env=env)
        ffmpeg_cmd=[
            ffmpeg,"-y","-framerate",fps,"-start_number","1",
            "-i",str(Path(frame_dir)/"frame_%04d.png"),
            "-c:v","libx264","-preset","medium","-crf","18",
            "-pix_fmt","yuv420p","-movflags","+faststart",str(final)
        ]
        subprocess.run(ffmpeg_cmd,check=True)
    if not final.exists() or final.stat().st_size < 100_000:
        raise RuntimeError("FFmpeg did not produce a valid MP4.")
    return final
