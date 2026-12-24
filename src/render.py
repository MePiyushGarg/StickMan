import subprocess
from pathlib import Path
from .config import ROOT, setting

def render_video(story: dict, kind: str) -> Path:
    """Render animated scenes using Blender background mode."""
    output_dir=ROOT/"output"
    output_dir.mkdir(exist_ok=True)
    safe="".join(ch for ch in story.get("title","episode") if ch.isalnum() or ch in "-_ ")[:55].strip().replace(" ","_")
    final=output_dir/f"{kind}_{safe or 'episode'}.mp4"
    story_file=output_dir/f"{kind}_story.json"
    import json
    story_file.write_text(json.dumps(story,ensure_ascii=False,indent=2),encoding="utf-8")
    blender=setting("BLENDER_BIN","blender")
    script=ROOT/"blender"/"animate.py"
    cmd=[blender,"-b","--python",str(script),"--",str(story_file),str(final),kind]
    subprocess.run(cmd,check=True)
    if not final.exists() or final.stat().st_size < 100_000:
        raise RuntimeError("Blender did not produce a valid MP4.")
    return final
