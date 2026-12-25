import json, os, tempfile
from datetime import datetime, timezone
from pathlib import Path
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from .config import ROOT, read_json, setting

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

def youtube_client():
    raw = setting("YOUTUBE_TOKEN_JSON")
    if raw:
        info = json.loads(raw)
    else:
        token_path = ROOT / "tokens/youtube_token.json"
        client_id = setting("YOUTUBE_CLIENT_ID")
        client_secret = setting("YOUTUBE_CLIENT_SECRET")
        refresh_token = setting("YOUTUBE_REFRESH_TOKEN")
        if client_id and client_secret and refresh_token:
            info = {
                "token": None,
                "refresh_token": refresh_token,
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": client_id,
                "client_secret": client_secret,
                "scopes": SCOPES,
            }
        elif token_path.exists():
            info = json.loads(token_path.read_text(encoding="utf-8"))
        else:
            raise RuntimeError(
                "Provide YOUTUBE_TOKEN_JSON, all three secrets "
                "(YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN), "
                "or tokens/youtube_token.json."
            )
    creds = Credentials.from_authorized_user_info(info, SCOPES)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
    if not creds.valid:
        raise RuntimeError("YouTube OAuth credentials are invalid. Repeat local OAuth.")
    return build("youtube", "v3", credentials=creds)

def upload_video(video_path: Path, story: dict, kind: str, publish_status: str, thumbnail_path: Path | None = None, publish_at: datetime | None = None):
    settings = read_json("config/settings.json")
    allow_public = setting("ALLOW_PUBLIC_UPLOAD", "false").lower() == "true"
    if publish_status not in ("private", "public", "unlisted"):
        raise ValueError("publish_status must be private, public or unlisted")
    if publish_at is not None:
        if publish_status != "private":
            raise ValueError("Scheduled public videos must be uploaded with private status.")
        if not allow_public:
            raise RuntimeError("Scheduled public release blocked: set ALLOW_PUBLIC_UPLOAD=true only after compliance review.")
        if publish_at.tzinfo is None or publish_at.utcoffset() is None:
            raise ValueError("publish_at must be timezone-aware")
        if publish_at <= datetime.now(timezone.utc):
            raise ValueError("publish_at must be in the future")
    elif publish_status == "public" and not allow_public:
        raise RuntimeError("Public upload blocked: set ALLOW_PUBLIC_UPLOAD=true only after compliance review.")
    status = {
        "privacyStatus": publish_status,
        "selfDeclaredMadeForKids": bool(settings.get("made_for_kids", False))
    }
    if publish_at is not None:
        status["publishAt"] = publish_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    body = {
        "snippet": {
            "title": story["title"][:100],
            "description": (story["description"] + "\n\n" + story.get("ending", ""))[:5000],
            "tags": (settings.get("default_tags", []) + story.get("tags", []))[:500],
            "categoryId": settings.get("youtube_category_id", "24")
        },
        "status": status
    }
    youtube = youtube_client()
    media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True, chunksize=8*1024*1024)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()
    print("Uploaded video ID:", response["id"])
    if thumbnail_path and Path(thumbnail_path).exists():
        thumb_media = MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg", resumable=False)
        youtube.thumbnails().set(videoId=response["id"], media_body=thumb_media).execute()
        print("Custom thumbnail uploaded.")
    return response["id"]
