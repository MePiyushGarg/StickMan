import json
import os
import subprocess
import tempfile
from pathlib import Path
from .config import ROOT, setting

def make_preview_story(story: dict) -> dict:
    """Build a short sample from the first two storyboard scenes."""
    scenes = story.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Cannot render a preview without storyboard scenes.")

    preview = dict(story)
    preview_scenes = [dict(item) for item in scenes[:2] if isinstance(item, dict)]
    if not preview_scenes:
        raise ValueError("Cannot render a preview without valid storyboard scenes.")

    preview_seconds = 6
    base_duration, remainder = divmod(preview_seconds, len(preview_scenes))
    for index, item in enumerate(preview_scenes):
        duration = base_duration + (1 if index < remainder else 0)
        item["duration"] = duration
        item["duration_seconds"] = duration
    preview["scenes"] = preview_scenes
    preview["target_duration_seconds"] = preview_seconds
    preview["title"] = f"{story.get('title', 'episode')} | Preview"
    return preview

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
        width,height=(360,640) if kind=="short" else (640,360)
        fps="8"
        env.update({
            "VIDEO_WIDTH":str(width),
            "VIDEO_HEIGHT":str(height),
            "FPS":fps,
        })
        print(f"Rendering a 6-second sample at {width}x{height}, {fps} fps.")
    script=ROOT/"blender"/"animate.py"
    with tempfile.TemporaryDirectory(prefix="stickman-frames-") as frame_dir:
        render_story_file = story_file
        if preview:
            render_story_file = Path(frame_dir)/"preview_story.json"
            render_story_file.write_text(
                json.dumps(make_preview_story(story),ensure_ascii=False,indent=2),
                encoding="utf-8",
            )
        cmd=[blender,"-b","--python",str(script),"--",str(render_story_file),str(final),frame_dir,kind]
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
