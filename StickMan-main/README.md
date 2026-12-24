# Stick Riot — Dojo v2 ("Lose, Learn, Level Up")

Automated 8-agent GitHub Actions pipeline producing anime-inspired stickman martial-arts + stoic motivation YouTube Shorts (3/day Mon–Sat) plus a Sunday 16:9 Rematch Boss Finale.

## What Changed in Dojo v2

1. **Theme & Monetization-Safe Storytelling:** Hero **RIOT** (`#FFE600`) fights 16 distinct human weaknesses (`config/rivals.json`: Procrastination, Distraction, Comfort, Ego, Overthinking, Self-Doubt, Excuses, Anger, Comparison, Perfectionism, Fear, Burnout, Impulse, Isolation, Apathy, Regret). Every Short earns an original behavioral insight through defeat and updates `config/story.json` (persistent XP, level, aura tier, learned moves).
2. **Dojo Sakuga Graphics (`agents/motion_agent.py`):** 32 combat poses, hand-attached weapons, multi-segment flowing scarf physics, 16 rival accessories, shadow-core rim light, 2-frame pure B&W radial speedline impact inversions, 3-frame hitstop freezes, tapered smear arcs, ghost afterimages, manga-ink close-up cut-ins (`closeup_face` / `closeup_fist`), top Versus HUD, RPG `+ SKILL LEARNED` card, and desaturated arenas with rotating 3D wireframe blocks + weather + ground cracks.
3. **Beat-Synced Audio & Combat SFX (`agents/beat_mapper.py`, `agents/audio_agent.py`):** Pure NumPy/SciPy STFT beat & drop detector (no heavy `librosa` needed). 10 tagged combat SFX folders (24 variations) with 3-layer impact stacks and ±6% pitch jitter, `silence_drop` low-pass + heartbeat before the realization lesson, `unlock` chime swell, and 3 original copyright-free synthesized instrumental loops in `assets/music/`.
4. **Reusable Skills (`skills/*.md`):** Five rulebooks injected into agent prompts (`beat_sync_choreography`, `sakuga_impact_rules`, `stick_rig_kinematics`, `anime_sfx_layering`, `motivation_storytelling`).
5. **Expanded QA & Community Loop (`agents/composer_qa.py`, `agents/comment_agent.py`):** Adds `impact_density`, `motion_energy`, and `motivation_check` gates. Viewer comments are scanned for weakness names to tally `data/rival_votes.json`, prioritizing community-voted opponents next week.
6. **Bug Fixes From Your v1 Logs:**
   - Fixed `FileExistsError` on `assets/sfx` creation.
   - Removed retired `gemini-2.0-flash` fallback from `agents/llm.py` in favor of `gemini-2.5-flash` + dynamic discovery.
   - Added retry + fallback voices to `agents/voice_agent.py` to handle `ConnectionClosedBeforeAudio`.
   - Archived your old *Aren's Journey* schedule/story logs in `data/*_archive*` and preserved `INDEX.md`, `channel_audit.json`, `velocity_log.json`, `completed_topics.json`, `replied_comments.json`, and `posting_schedule.json`.

## First-Time Setup Checklist

1. **Fix `invalid_grant` OAuth Token Expiry (important!):**
   - Open [Google Cloud Console](https://console.cloud.google.com) → **OAuth consent screen**.
   - Make sure Publishing status is **In production** (if left in *Testing*, tokens expire after 7 days).
   - Run locally: `python scripts/get_refresh_token.py client_secret.json`
   - Update GitHub Secret `YOUTUBE_REFRESH_TOKEN` (along with `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, and `LLM_API_KEY`).
2. **Upload This Repo to GitHub** (replace the files in your repository or push cleanly; keep `.gitignore` intact so secrets/work folders are never committed).
3. **Verify Everything:** Go to **Actions → Preflight & Season 1 replan → Run workflow** (`replan_arc=false`). Every critical check should show `PASS`.
4. **Dry-Run Test Render:** Go to **Actions → Daily video factory → Run workflow** with `dry_run=true` and `max_videos=1`. Download the `video-and-logs` artifact to inspect `final.mp4`, `qa_frame.png`, `qa.json`, and `beats.json`.
5. **Go Live:** Turn `dry_run` off — daily automation runs automatically at `14:30 UTC`, comment replies + rival voting every 4 hours, Sunday 16:9 Rematch Finale Saturday `16:00 UTC`, and weekly planning Sunday `00:00 UTC`.

## Adding More Copyright-Free Music
Drop `.mp3` / `.wav` / `.m4a` tracks from YouTube Audio Library or Pixabay Music into `assets/music/` prefixed by mood: `tense_*`, `dark_*`, or `uplifting_*`. Never add copyrighted anime OSTs or rock tracks (Content ID claims block monetization).

## v2.1 Caption & Reliability Patch
- Proportional subtitle `stroke_px` scaling plus an enforced inter-word gap so outlines stay separated even when long phrases auto-shrink.
- Symmetric centered safe bounds in 16:9 Sunday compilation mode (fixes the -96 px left offset).
- Framed `closeup_fist` manga panel ending at `0.60 * H` so the bandaged forearm clears vertical Shorts captions cleanly.
- Dynamic `captions.y_center` read from `config/brand_theme.json` in both `motion_agent.py` and `composer_qa.py`.
- Punctuation-weighted fallback word timing in `voice_agent.py` when `edge-tts` emits `SentenceBoundary` only (common in v7.2.x).
- Excluded `omni` / `video` models from Gemini Flash auto-discovery in `agents/llm.py`.
