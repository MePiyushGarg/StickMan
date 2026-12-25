# thestickriot — AI YouTube Animation Studio v2

A GitHub Actions project for producing original anime-inspired stick-figure action animation using Blender, English narration, procedural sound beds, custom thumbnails and YouTube uploads.

## Publishing target
- Two Shorts daily: 09:00 and 18:00 IST (UTC cron schedules)
- One weekly long episode: Sunday 11:00 IST
- Scheduled runs start 12 hours before publication and upload videos privately with a YouTube `publishAt` time.
- YouTube makes each scheduled video public at its target time; manual uploads remain private by default.
- Channel identity: `thestickriot`
- Series: `RIFTBOUND: THE MOTION WARS`

## What v2 implements
1. Gemini creates a structured original script, scene plan and scene captions.
2. `blender/animate.py` builds a Blender scene with reusable character rigs, consistent colors/silhouettes, camera motion, anime-inspired lighting and scene-by-scene keyframes.
3. `src/voice.py` optionally generates narration using ElevenLabs when credentials are configured.
4. `src/audio.py` creates an original synthetic ambient audio bed and mixes optional English narration with FFmpeg.
5. `src/thumbnail.py` generates a custom 1280x720 thumbnail.
6. `src/upload.py` uploads the MP4 and sets the custom thumbnail through YouTube Data API.
7. Existing GitHub Actions workflows are preserved and upgraded to install Blender + FFmpeg.

### Honest quality note
The Blender pipeline is a functional procedural 2D/3D hybrid starter with stylized stick characters, keyframed poses, scene transitions and camera motion. It is not equivalent to a hand-animated anime production or a polished commercial rig. More advanced choreography, lip-sync, hand-drawn effects and custom character meshes require iterative art direction and testing on your runner.

## Requirements
- Python 3.11+
- Blender 4.x
- FFmpeg
- Gemini API key
- Google Cloud project with YouTube Data API v3 enabled
- YouTube OAuth token with `youtube.upload` scope
- Optional ElevenLabs API key and voice ID for English voiceover

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
```

Install Blender and FFmpeg and ensure `blender` and `ffmpeg` are on PATH.

Copy `.env.example` to `.env` and set:
- `GEMINI_API_KEY`
- `YOUTUBE_CLIENT_SECRETS_JSON` for initial OAuth
- `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` (optional)
- `ALLOW_PUBLIC_UPLOAD=false` until the first private test is reviewed

Authenticate YouTube once:

```bash
python -m src.youtube_auth
```

Store the resulting `tokens/youtube_token.json` as the GitHub Actions secret `YOUTUBE_TOKEN_JSON`.

Render a reduced-resolution preview without uploading. Dry runs use 540x960 at
15 fps for Shorts, or 960x540 at 15 fps for long videos; use a normal run for
full-resolution output.

```bash
python -m src.pipeline --kind short --dry-run
python -m src.pipeline --kind long --dry-run
```

Upload private for initial test:

```bash
python -m src.pipeline --kind short --publish private
```

Public upload (after review):

```bash
ALLOW_PUBLIC_UPLOAD=true python -m src.pipeline --kind short --publish public
```

## GitHub setup

Repository → Settings → Secrets and variables → Actions.

Secrets:
- `GEMINI_API_KEY`
- `YOUTUBE_TOKEN_JSON`
- Or all three YouTube secrets: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, and `YOUTUBE_REFRESH_TOKEN`
- `ELEVENLABS_API_KEY` (optional)

Variables:
- `GEMINI_MODEL` (e.g. `gemini-3.5-flash-lite`)
- `ELEVENLABS_VOICE_ID` (optional)
- `ALLOW_PUBLIC_UPLOAD` — set to `false` for testing, then `true` after approval

The scheduled workflows:
- `.github/workflows/shorts.yml` — starts 12 hours before the two daily release times
- `.github/workflows/long-video.yml` — starts 12 hours before the Sunday release
- `.github/workflows/manual-build.yml` — manual render/test

GitHub cron schedules are UTC and may be delayed. The workflows allow up to six hours for rendering; a run that exceeds the limit or starts too late may miss its publication time.

## Character consistency

The character bible lives in `config/characters.json`. Character colors, silhouettes and abilities are fixed in the Blender script:
- Kairo: cyan accent, Pulse Step
- Vexa: magenta accent, Vector Shift
- Bront: amber accent, Anchor Field

Edit the character bible and `PALETTE`/`make_character()` in `blender/animate.py` together when changing designs.

## Voice and sound
- English narration is generated only if both ElevenLabs credentials are supplied.
- If voice credentials are absent, the pipeline still renders with an original synthesized ambient bed.
- Only use voices, music and sound effects that you own or are licensed to use.
- Add voice-consent and provider-policy checks before using any cloned voice.

## YouTube upload and thumbnails
The uploader sends video metadata and then calls `thumbnails.set` for the generated 1280x720 thumbnail. Custom thumbnail eligibility and API limits are controlled by YouTube. YouTube Data API quota and OAuth validity apply.

## Scheduled publishing safety
Scheduled videos are uploaded privately with their target publication time; YouTube makes them public at that time. Scheduled public releases are blocked unless the Actions variable `ALLOW_PUBLIC_UPLOAD` is set to `true`. Review the MP4, audio, thumbnail, rights and content suitability before enabling it. Without that variable, scheduled runs stop before rendering. Manual uploads remain private by default unless explicitly requested otherwise.

The workflow does not guarantee exact cron execution time. If rendering or upload finishes after the target time, the code schedules the next occurrence of that release slot.

## Cost and operational notes
- Gemini and ElevenLabs usage may be separately billed.
- Blender rendering can be CPU-intensive; GitHub-hosted runner time limits may make longer episodes slow or unreliable.
- For consistent long-form production, consider a self-hosted runner with Blender installed or a dedicated render worker.
- GitHub scheduled jobs can be delayed and may be disabled for inactive repositories.

## Troubleshooting
- `blender: command not found`: install Blender or set `BLENDER_BIN`.
- `Couldn't open libEGL.so.1`: install the `libegl1` runtime package.
- `ffmpeg: command not found`: install FFmpeg or set `FFMPEG_BIN`.
- `invalid_grant`: repeat YouTube OAuth and replace `YOUTUBE_TOKEN_JSON`.
- `quotaExceeded`: wait for YouTube quota reset or request a quota review.
- Missing narration: set both ElevenLabs secrets/variables; otherwise ambience-only output is expected.
- Thumbnail rejected: verify channel eligibility and JPEG dimensions/size.
