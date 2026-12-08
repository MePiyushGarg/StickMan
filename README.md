# Stickman Shorts Factory

Fully automated, multi-agent YouTube Shorts pipeline that runs on GitHub Actions.
Three Shorts a day, a fixed signature look, weekly trend planning, and posting times that tune themselves from your Analytics after week 1.

## Repository tree

```
stickman-factory/
├── .github/workflows/
│   ├── weekly_plan_and_analytics.yml   # Sun 00:00 UTC: audit, recalibrate peaks, trends, 21-slot calendar
│   └── daily_video_factory.yml         # daily: render -> QA -> upload (private + publishAt) -> commit logs
├── agents/
│   ├── common.py  llm.py  yt_auth.py   # helpers, Gemini/OpenAI JSON client, OAuth from refresh token
│   ├── channel_analyst.py              # Phase 1: audit + locks config/brand_theme.json
│   ├── trend_scheduler.py              # Phase 2: YouTube/Google Trends/Reddit -> weekly_schedule.json
│   ├── hook_agent.py                   # 1. 3 hooks, scores, picks winner + frame-1 direction
│   ├── script_agent.py                 # 2. 90-125 word script, loop ending, storyboard JSON
│   ├── voice_agent.py                  # 4. ElevenLabs / Edge-TTS, -14 LUFS, word timestamps  (runs before motion)
│   ├── motion_agent.py                 # 3. Pillow stickman renderer -> FFmpeg, 1080x1920@30, kinetic captions
│   ├── audio_agent.py                  # 5. music pick/synth, ducking, SFX on every scene change
│   ├── composer_qa.py                  # 6. mux + 5 QA gates
│   ├── publisher_agent.py              # 7. SEO metadata, upload, INDEX.md, ledger
│   └── peak_time_optimizer.py          # Phase 4: Phase A baseline, Phase B analytics-calibrated
├── config/
│   ├── channel_config.json             # EDIT FIRST: niche, audience, theme request
│   ├── brand_theme.json                # locked after first audit
│   ├── posting_schedule.json           # 3 daily slots (timezone!)
│   └── schemas/                        # JSON Schemas for the three configs
├── data/  INDEX.md  completed_topics.json  weekly_schedule.json  (+ channel_audit.json, velocity_log.json, errors.log)
├── assets/  music/ (your tracks)  sfx/ (auto-synthesised)  fonts/ (optional Anton-Regular.ttf)
├── scripts/get_refresh_token.py        # run once locally
├── run_pipeline.py                     # orchestrator with QA retry policy
└── requirements.txt
```

Data flow per Short: `hook.json -> script.json -> voice.wav + timing.json -> visual.mp4 -> mix.wav -> final.mp4 + qa.json -> metadata.json -> YouTube`.
Voice runs before Motion on purpose: the animation and captions need the real word timestamps.

## 1. Google Cloud setup (about 15 minutes)

1. Go to https://console.cloud.google.com and create a project (e.g. `stickman-factory`).
2. **APIs & Services -> Library**: enable **YouTube Data API v3** and **YouTube Analytics API**.
3. **APIs & Services -> OAuth consent screen**: user type **External**, fill the app name and your email, add your own Google account as a test user.
   Add scopes: `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`.
   **Then click "Publish app" (status: In production).** If you leave it in *Testing*, Google expires the refresh token after 7 days and the factory silently stops.
   (For a personal-use app you can ignore the "unverified app" warning during sign-in: Advanced -> Go to app.)
4. **APIs & Services -> Credentials -> Create credentials -> OAuth client ID -> Application type: Desktop app**. Download the JSON as `client_secret.json`.
5. On your computer:
   ```bash
   pip install google-auth-oauthlib
   python scripts/get_refresh_token.py client_secret.json
   ```
   Sign in with the Google account that owns the channel (choose the brand account if prompted).
   The script prints `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` and `YOUTUBE_REFRESH_TOKEN`.
6. **Quota and audit (important):**
   - Each upload costs 1,600 quota units; the default 10,000/day allows about 6 uploads. 3/day is fine.
   - API projects created after 28 Jul 2020 that have not passed the **YouTube API Services compliance audit** have uploads locked to private, and scheduled `publishAt` will not flip them public. Submit the audit/quota form at https://support.google.com/youtube/contact/yt_api_form once. Until approved, upload a test Short and check in Studio that it shows as *Scheduled*, not just *Private*.

## 2. GitHub setup

1. Create a **private** repo and push this folder.
2. **Settings -> Actions -> General -> Workflow permissions: Read and write**.
3. **Settings -> Secrets and variables -> Actions -> New repository secret**:

| Secret | Required | Value |
|---|---|---|
| `YOUTUBE_CLIENT_ID` | yes | from step 5 above (needed by the OAuth library in addition to the secret) |
| `YOUTUBE_CLIENT_SECRET` | yes | from step 5 |
| `YOUTUBE_REFRESH_TOKEN` | yes | from step 5 |
| `LLM_API_KEY` | yes | Gemini key (free tier at https://aistudio.google.com/apikey) or OpenAI key |
| `TTS_API_KEY` | only for ElevenLabs | ElevenLabs API key |

4. Optional **Variables** (same page, Variables tab): `LLM_PROVIDER` (`gemini` default or `openai`), `LLM_MODEL` (override if a default model is retired), `TTS_PROVIDER` (`edge` default or `elevenlabs`).
5. Edit `config/channel_config.json` and `config/posting_schedule.json` (set `timezone` to your audience, e.g. `America/New_York`) and push.
6. **Actions -> Weekly plan and analytics -> Run workflow** (this is the bootstrap run: audits the channel, locks the theme, plans 21 Shorts starting tomorrow).
7. **Actions -> Daily video factory -> Run workflow** with *dry_run = true* first. It renders and QA-checks without uploading. Download the artifact or check logs, then run with dry_run off.
   After that both workflows run on their own.

## 3. Zero / low cost mode

| Piece | Free setup | Paid upgrade |
|---|---|---|
| LLM | Gemini free tier or OpenAI small model (about 4 calls per Short) | any bigger model via `LLM_MODEL` |
| Voice | Edge-TTS (`TTS_PROVIDER=edge`, no key) | ElevenLabs (`TTS_PROVIDER=elevenlabs` + `TTS_API_KEY`) |
| Video | Pillow + FFmpeg on the runner (no GPU, no APIs) | n/a |
| Music | your own copyright-free tracks, or the built-in synthesised bed | licensed library |
| Compute | public repo = free minutes; private repo free tier is 2,000 min/month. One Short renders in roughly 4-8 min, so 90 Shorts/month fits only if the repo is public or you have a paid plan. | |

## 4. How the two-phase scheduling works

- **Phase A (days 1-7):** slots are the baseline `09:00 / 14:00 / 19:30` in your timezone.
- **Phase B (day 8+):** each Sunday the optimizer pulls views and watch minutes per video from the Analytics API for the last 28 days, buckets them by the local hour each video went live, shrinks thin buckets toward the channel average, picks the top 3 hours at least 3 h apart, and sets slots `lead_minutes` (30) before them. It needs at least 9 public videos with 2+ days of data, otherwise it keeps the current slots.
- Honest limit: the Analytics API has no hour-of-day viewer dimension (only Studio shows "when your viewers are on YouTube"). Peak hours are therefore inferred from publish-hour performance, which gets more reliable as videos accumulate. Likewise the API does not expose Shorts swipe-away rate; `averageViewPercentage` is used as the retention proxy, and view velocity is tracked with periodic view-count snapshots in `data/velocity_log.json` (not a true first-2-hours reading).

## 5. QA gates and retries

`composer_qa.py` checks: duration 25-58 s, audio/video length difference < 0.5 s, black-frame total < 0.8 s, loudness within -17..-11 LUFS, caption legibility (size, contrast ratio >= 4.5, text actually present in a sampled frame) and caption position inside the Shorts-safe zone.
Failure -> retry 1 re-renders visuals/audio, retry 2 rewrites hook and script, then the slot is marked `failed` and logged to `data/errors.log` (picked up again on the next run, up to 3 attempts).

## 6. Known caveats

- Edge-TTS uses an unofficial Microsoft endpoint; it can occasionally be rate limited from datacenter IPs. Set `TTS_PROVIDER=elevenlabs` if it becomes unreliable.
- Reddit often blocks GitHub runner IPs and Google Trends can rate limit; both are best effort and the planner still works from YouTube trends alone.
- Whisper alignment is not used: both TTS providers return native word timings, which is lighter and exact. Only trailing silence is trimmed so those timings stay valid.
- Add `assets/fonts/Anton-Regular.ttf` (free, Google Fonts) for the bold caption look; otherwise DejaVu Sans Bold is used.
- Videos are pure stickman animation, not realistic altered media, but check YouTube's current AI-content disclosure rules for your channel.
- Respect YouTube's policies on repetitive/mass-produced content: vary hooks, keep scripts genuinely distinct, and review the first week's uploads manually.

## 7. Funny multi-character mode (current)

- Scripts are comedy skits with 1-3 characters. The hero (your scarf stickman) always appears; extra characters (boss, mom, friend...) get their own accessory, colour, name tag and a **different voice**.
- Layout: a short title sits **above** the characters' heads, everyone stands on one ground line, subtitles sit **below the feet**.
- Edit the comedy style in `config/channel_config.json` (`niche`, `reply_style`).

## 8. Auto comment replies

The agent replies to new top-level comments on your last 14 days of Shorts (max 20 per run, every 4 hours). It skips spam, links, hate and anything it is unsure about, never replies twice to a thread, and never replies to your own comments.
It needs the extra scope `https://www.googleapis.com/auth/youtube.force-ssl`:
1. Add that scope on the OAuth consent screen (Data access / Scopes).
2. Re-create `YOUTUBE_REFRESH_TOKEN` with all four scopes (OAuth Playground: paste all four in "Input your own scopes").
3. Update the GitHub secret. Test with *Comment replies -> Run workflow -> dry_run = true* first.
