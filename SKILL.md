---
name: music-ranking-video
description: >-
  Build broadcast-grade 1080p music ranking and countdown videos (TOP 10/20/30/50/100,
  annual playlists, anime/game/artist/genre charts) from any song list (plain text
  rank+title up to full CSV/JSON). Handles multi-source original audio acquisition
  (zero synthesized audio), DSP stereo/harshness/version auditing, chorus climax
  detection, synced bilingual scrolling lyrics, unified transition music, configurable
  Japanese Music Awards open-stage Canvas 2D rendering with tiered escalations, custom
  Top-N story animations, distinct CD-cover entrances, multi-chart end statistics,
  preview PNG QA, multi-worker GPU encoding, and timeline documentation.
---

# Music Ranking Video Studio (`music-ranking-video`)

Distills an end-to-end, production-tested workflow for generating lavish 1080p 30fps music ranking videos from **any** song list — ranging from a minimal `rank + song title` list to a rich CSV/JSON export (QQ Music, NetEase, Spotify, custom spreadsheets).

## Core Non-Negotiable Principles

1. **100% Original Audio — Zero Synthesized Audio or SFX**: Every song clip, opening/tier transition bumper, and end-of-video statistics page MUST use genuine original recordings (pure instrumental original tracks for transitions; each stats chart's `#1` winner's track for its stats page). Never generate beep/whoosh/MIDI placeholder audio.
2. **Mandatory DSP Audio QA Before Rendering**: Always run `audit-audio` to catch stereo channel faults (e.g., L/R split comparison uploads where `corr < 0.1`), piercing MIDI/piano-sheet renders, and version mismatches before assembling the master audio.
3. **Mandatory Pre-Render Visual QA Gate**: Never jump directly to full GPU rendering. Always render preview keyframes (`--preview`), inspect every tier, Top-N story animation, CD-cover entrance cut, bilingual lyrics alignment, and stats page, and present any flagged tracks from `audit_report.json` to the user before launching the full render.
4. **No Anti-Bot or Access-Control Bypasses**: Only fetch legally accessible public sources; never bypass CAPTCHAs, paywalls, or HTTP 403 blocks.
5. **Clean Delivery**: After verifying the newly rendered MP4 (`ffprobe` + frame extraction check), delete temporary chunk folders and replace/remove stale old MP4 files.

## Dependencies

- **`uv` skill**: Read and use the `uv` skill to ensure `uv` is available on PATH. Run all Python commands via `uv run` (never bare `python` or `python3`).
- **System CLIs**: `ffmpeg` & `ffprobe` (audio decoding/muxing & NVENC/x264 encoding), `yt-dlp` (public multi-source audio search/download), Node.js with `playwright-core` and local Chrome/Chromium (deterministic Canvas 2D frame rendering).

## Quick Start

```powershell
# 1. Initialize a workspace project from any song list (TXT, CSV, or JSON)
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py init `
  --input songs.csv `
  --output project/songs.json `
  --config-out project/config.json `
  --title "My 2026 Music TOP 50" `
  --brand "MyName's Annual Chart" `
  --order desc

# 2. Enrich missing metadata, download HD covers & extract color palettes
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py fetch-meta `
  --songs project/songs.json `
  --covers-dir project/assets/covers `
  --output project/assets/meta.json `
  --limit 50

# 3. Acquire 100% original audio (multi-source fallback: YouTube -> Bilibili -> SoundCloud -> Preview)
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py fetch-audio `
  --songs project/assets/meta.json `
  --audio-dir project/assets/audio_raw `
  --output project/assets/audio_manifest.json `
  --limit 50

# 4. Run mandatory DSP stereo, harshness & duration audit
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py audit-audio `
  --manifest project/assets/audio_manifest.json `
  --output project/assets/audit_report.json

# 5. Fetch synced lyrics (fill bilingual translations in lyrics.json if foreign-language)
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py fetch-lyrics `
  --manifest project/assets/audio_manifest.json `
  --output project/assets/lyrics.json `
  --limit 50

# 6. Build end-of-video multi-chart statistics (vocalists, composers, arrangers, lyricists, albums)
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py build-stats `
  --manifest project/assets/audio_manifest.json `
  --credits project/assets/credits.json `
  --output project/assets/stats.json

# 7. Assemble 100% original master WAV, 48-bin FFT binary & timeline.json
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py build-master `
  --config project/config.json `
  --manifest project/assets/audio_manifest.json `
  --lyrics project/assets/lyrics.json `
  --stats project/assets/stats.json `
  --out-dir project/assets

# 8. Preview PNG visual QA gate -> inspect previews -> Full multi-worker GPU render
node scripts/render_video.js --project project --scene templates/scene.html --preview
node scripts/render_video.js --project project --scene templates/scene.html --workers 6 --encoder auto

# 9. Generate full timeline & attribution Markdown doc
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py generate-doc `
  --timeline project/assets/timeline.json `
  --video project/output_ranking.mp4 `
  --output project/制作说明与曲目时间轴.md
```

## End-to-End Workflow & Decision Guide

### Phase 1: Project Scoping & Configuration (`init`)
- Accept any input format:
  - **Minimal plain text** (`1. Song A - Artist` or `1. Song A`)
  - **CSV** (QQ Music, NetEase, Spotify, or custom columns — auto-detects Chinese/English headers like `序号/rank`, `歌名/title`, `歌手/artist`, `专辑/album`, `时长/duration`, `songmid/url`, `封面/cover`)
  - **JSON** array of song objects
- Customize `config.json` (see [config.example.json](./templates/config.example.json)):
  - `brand_name` & `video_title` (rendered in intro title, top-left HUD, vertical right-edge editorial strip, countdown, outro, and stats headers).
  - `tiers`: Configurable rank thresholds (e.g., `standard`, `top10`, `top5`, `top3`, `no1`) and dwell durations (`10.5s`–`20s+`).
  - `transition_bgm`: **Unified pure-instrumental track** (recommended: one cohesive instrumental track with rising progressive timestamps for `intro`, `top10`, `top5`, `top3`, `no1`, `outro`).
  - `top_stories`: Per-rank extended story animations (`intro_dur` + `post_dur`), choreographed `chorus_drop_sec` (so the chorus hits at the exact millisecond the CD cover enters!), floating lore/dialogue/MV quotes, and CD-cover entrance style (`drop_slam`, `holo_flip_3d`, or `golden_curtain_crown`).

### Phase 2: Audio Acquisition & Mandatory DSP Audit (`fetch-audio` + `audit-audio`)
Read [audio_sourcing_and_qa.md](./references/audio_sourcing_and_qa.md) for full heuristics.
- Multi-source fallback order: YouTube official/Topic/MV → Bilibili public `fnval=1` stream → SoundCloud (`--legacy-server-connect` if OpenSSL TLS EOF occurs) → iTunes JP / Deezer official preview.
- Always reject obvious non-original uploads (`cover`, `piano`, `楽譜`, `karaoke`, `左右比較`, `remix`, `nightcore`, `8d`).
- Inspect `audit_report.json` after `audit-audio`:
  - **FAIL (`corr < 0.05` or `|L/R diff| > 3.5 dB`)**: Broken stereo or split L/R comparison video — MUST replace.
  - **WARN (duration mismatch > 12% or harsh centroid / MIDI signature)**: Check version accuracy (cross-correlate against official 30s preview using `audit-audio --ref-preview`) and replace if wrong version.
  - Under **Option A error handling**, automatically attempt replacement from secondary sources; list any remaining flagged tracks clearly for the user before final render.

### Phase 3: Chorus Climax Detection & Bilingual Scrolling Lyrics (`fetch-lyrics`)
- For vocal tracks: prioritize LRC chorus line detection + YouTube replay heatmap / comments + DSP vocal-band energy (`250–4500 Hz`).
- For foreign-language vocal tracks, populate poetic Chinese translations in each lyric line's `"zh"` field inside `lyrics.json`.
- For pure instrumental tracks, set `"is_vocal": false` in `credits.json` so the renderer automatically displays the elegant `♪ 純音楽 · INSTRUMENTAL` notice.
- For Top-N tracks with story animations (`intro_dur`), set `chorus_drop_sec` so `clip_start = chorus_drop_sec - intro_dur`. The pre-chorus builds during the story animation and explodes directly into the chorus when the CD cover slams onto screen!

### Phase 4: Visual Styling, Top-N Storyboards & Multi-Chart Stats
Read [visual_design_and_storyboarding.md](./references/visual_design_and_storyboarding.md) for aesthetic rules and storyboard patterns.
- Aesthetic: Full-bleed **Japanese Music Awards Open Stage** (saturated blurred cover backdrop, astrolabe filigree rings, vertical right-edge strip with sideways ASCII handle + upright CJK, anamorphic flares, 4-point star sparkles, 48-bin fluid mirror spectrum — zero boxy SaaS cards!).
- Three distinct CD-cover reveal entrances built into [scene.html](./templates/scene.html):
  - `drop_slam` (e.g., #05 & #04): Z-depth impact drop slam + screen shake + prism shockwave & star sparks.
  - `holo_flip_3d` (e.g., #03 & #02): 3D metallic vinyl card flip (1.5 turns) + astrolabe diamond lock-in + double shockwave.
  - `golden_curtain_crown` (e.g., #01): Twin velvet-gold curtains parting + rising cover slam + descending jeweled crown lock-in + solar flare & iridescent bubble burst.
- Optional end-of-video statistics charts (`vocalists` [excl. instrumentals], `composers`, `arrangers`, `lyricists` [excl. instrumentals], `albums` [single spinning vinyl hero sleeve for #1 album!]), each accompanied by a distinct original track from that chart's `#1` winner.

### Phase 5: Preview QA Gate, Multi-Worker GPU Render & Delivery
1. Run `render_video.js --preview` and visually inspect key PNGs (Intro branding, standard/Top-10 lyrics, Top-N story acts + floating quotes, all CD-cover entrance cuts, Outro, and every Stats page).
2. Fix any text truncation, overlap, or visual polish issues before committing to full render.
3. Run full render (`render_video.js --workers 6 --encoder auto`). It auto-detects `h264_nvenc` and falls back to `libx264` if no NVIDIA GPU is present, safely replaces any previous output MP4 only after verifying size > 10 MB, and cleans up temp chunks.
4. Verify the final MP4 with `ffprobe` + extract 2–3 sanity frames from the final MP4, then run `generate-doc`.

## Utility Scripts Reference

| Script | Role | Key Commands / Flags |
| --- | --- | --- |
| [scripts/ranking_cli.py](./scripts/ranking_cli.py) | All data, audio, DSP audit, lyrics, stats, master WAV/FFT, and doc generation | `init`, `fetch-meta`, `fetch-audio`, `audit-audio`, `fetch-lyrics`, `build-stats`, `build-master`, `generate-doc` |
| [scripts/render_video.js](./scripts/render_video.js) | Headless Chrome Playwright + FFmpeg parallel renderer | `--project <dir>`, `--scene <html_path>`, `--preview`, `--workers <N>`, `--encoder <auto\|nvenc\|x264>`, `--output <mp4>` |
| [templates/scene.html](./templates/scene.html) | Parameterized 1080p Canvas 2D broadcast stage engine | Reads `timeline.json` + `fft_frames.bin`, exposes `window.initRenderer()` & `window.renderFrame(fi)` |
| [templates/config.example.json](./templates/config.example.json) | Complete configuration schema example | Branding, tiers, unified transition BGM, Top-N storyboards & quotes, CD entrances, stats charts |

## Rate Limiting

All external HTTP API calls inside `scripts/ranking_cli.py` use a cross-process file-lock rate limiter (`time.monotonic()`) with exponential backoff on HTTP `429` / `5xx` and full response-body diagnostics on `4xx`:
- **iTunes Search API**: `≤ 1 req / 3.2s` (~18 req/min, safely under Apple's 20 req/min limit).
- **QQ Music / Lyric APIs**: `≤ 1 req / 1.0s`.
- **Bilibili Public API**: `≤ 1 req / 1.5s`.
- **`yt-dlp` searches/downloads**: `≥ 1.5s` pacing between requests.

## Common Mistakes

1. **Trusting YouTube search #1 without DSP auditing**: Mashups, piano-sheet MIDI videos, and "L/R old-vs-new comparison" uploads often rank high in search results. Always run `audit-audio` and verify stereo correlation (`> 0.1`), duration match, and vocal/instrumental type.
2. **Skipping MV intro offset alignment**: Official MVs frequently have 5–25 seconds of intro dialogue/silence before the music begins, which breaks LRC scrolling lyric sync. Measure offset against the album/preview track and trim or shift timestamps.
3. **Starting full GPU render without `--preview` inspection**: A single truncated title, overlapping quote, or duplicated mosaic tile wastes 10–15 minutes of rendering. Always inspect `--preview` PNGs first.
4. **Using bare `python` or broken `npm` shims on Windows**: Always run Python via `uv run` and verify Node/Playwright paths cleanly.
