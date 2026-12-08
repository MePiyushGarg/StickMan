"""Run ONCE on your own computer to mint a YouTube refresh token.

  pip install google-auth-oauthlib
  python scripts/get_refresh_token.py client_secret.json

Opens a browser; sign in with the Google account that OWNS the YouTube channel
(pick the channel/brand account if asked). Copy the printed values into GitHub Secrets.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",   # comment replies
]

path = sys.argv[1] if len(sys.argv) > 1 else "client_secret.json"
flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
cfg = json.load(open(path)).get("installed") or json.load(open(path)).get("web")
print("\n=== Add these as GitHub Actions secrets ===")
print("YOUTUBE_CLIENT_ID     =", cfg["client_id"])
print("YOUTUBE_CLIENT_SECRET =", cfg["client_secret"])
print("YOUTUBE_REFRESH_TOKEN =", creds.refresh_token)
