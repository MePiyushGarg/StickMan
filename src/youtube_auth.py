import json, os
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow
from .config import ROOT, setting

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

def main():
    raw = setting("YOUTUBE_CLIENT_SECRETS_JSON")
    if not raw:
        raise SystemExit("Set YOUTUBE_CLIENT_SECRETS_JSON to the full OAuth client JSON.")
    client_file = ROOT / "client_secret.json"
    client_file.write_text(raw, encoding="utf-8")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    token_dir = ROOT / "tokens"
    token_dir.mkdir(exist_ok=True)
    (token_dir / "youtube_token.json").write_text(creds.to_json(), encoding="utf-8")
    client_file.unlink(missing_ok=True)
    print("OAuth complete. Store tokens/youtube_token.json as GitHub secret YOUTUBE_TOKEN_JSON.")
if __name__ == "__main__":
    main()
