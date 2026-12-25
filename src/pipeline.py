import argparse, json, subprocess
from pathlib import Path
from .config import ROOT, read_json, setting
from .schedule import scheduled_publish_at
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
    parser.add_argument("--publish-slot",choices=["short-morning","short-evening","long-weekly"])
    args=parser.parse_args()
    if args.publish_slot and args.dry_run:
        parser.error("--publish-slot cannot be used with --dry-run")
    if args.publish_slot:
        slot_kind = "long" if args.publish_slot == "long-weekly" else "short"
        if args.kind != slot_kind:
            parser.error(f"{args.publish_slot} is not a valid publish slot for {args.kind} videos")
        if args.publish:
            parser.error("--publish cannot be combined with --publish-slot")
    publish_at = None
    if args.publish_slot:
        if setting("ALLOW_PUBLIC_UPLOAD", "false").lower() != "true":
            raise SystemExit("Scheduled public release blocked: set the Actions variable ALLOW_PUBLIC_UPLOAD=true.")
        separate_youtube_credentials = all(
            setting(key)
            for key in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
        )
        if (
            not setting("YOUTUBE_TOKEN_JSON")
            and not separate_youtube_credentials
            and not (ROOT/"tokens/youtube_token.json").exists()
        ):
            raise SystemExit(
                "Scheduled upload requires YOUTUBE_TOKEN_JSON, all three separate YouTube "
                "OAuth secrets, or tokens/youtube_token.json."
            )
        publish_at = scheduled_publish_at(args.publish_slot)
        print(f"Video will be scheduled to publish at {publish_at.isoformat()}.")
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
    if args.publish_slot:
        updated_publish_at = scheduled_publish_at(args.publish_slot)
        if updated_publish_at != publish_at:
            print(f"Render finished after the target time; scheduling the next slot at {updated_publish_at.isoformat()}.")
        publish_at = updated_publish_at
    status="private" if publish_at else args.publish or settings.get("publish_status","private")
    video_id=upload_video(final,story,args.kind,status,thumb,publish_at=publish_at)
    print(f"https://youtu.be/{video_id}")
if __name__=="__main__":
    main()
