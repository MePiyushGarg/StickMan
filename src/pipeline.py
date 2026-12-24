import argparse, json, subprocess
from pathlib import Path
from .config import ROOT, read_json, setting
from .story import generate_story
from .render import render_video
from .voice import create_voiceover
from .audio import mix_audio
from .thumbnail import make_thumbnail
from .upload import upload_video

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--kind",choices=["short","long"],required=True)
    parser.add_argument("--dry-run",action="store_true")
    parser.add_argument("--publish",choices=["private","public","unlisted"])
    args=parser.parse_args()
    story=generate_story(args.kind)
    out=ROOT/"output"; out.mkdir(exist_ok=True)
    raw=out/f"{args.kind}_story.json"
    raw.write_text(json.dumps(story,ensure_ascii=False,indent=2),encoding="utf-8")
    rendered=render_video(story,args.kind,preview=args.dry_run)
    voice=create_voiceover(story,out/f"{args.kind}_voice.mp3")
    final=out/f"{args.kind}_final.mp4"
    mix_audio(rendered,voice,final)
    thumb=make_thumbnail(story,args.kind,out/f"{args.kind}_thumbnail.jpg")
    print(f"Rendered video: {final}")
    print(f"Thumbnail: {thumb}")
    if args.dry_run:
        print("Dry run: upload skipped.")
        return
    settings=read_json("config/settings.json")
    status=args.publish or settings.get("publish_status","private")
    video_id=upload_video(final,story,args.kind,status,thumb)
    print(f"https://youtu.be/{video_id}")
if __name__=="__main__":
    main()
