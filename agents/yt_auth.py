"""YouTube OAuth from a stored refresh token (GitHub Secrets)."""
import os

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",   # comment replies
]


def creds():
    return Credentials(
        None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        # no scopes here: a refresh uses whatever the token was granted. Asking for a scope the token
        # does not have (e.g. youtube.force-ssl) makes Google reject the refresh with invalid_scope.
    )


def youtube():
    return build("youtube", "v3", credentials=creds(), cache_discovery=False)


def analytics():
    return build("youtubeAnalytics", "v2", credentials=creds(), cache_discovery=False)
