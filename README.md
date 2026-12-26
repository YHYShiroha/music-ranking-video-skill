# Music Ranking Video Skill (`music-ranking-video`)

An Antigravity / AI Agent Skill for building **broadcast-grade 1080p 30fps music ranking and countdown videos** (TOP 10 / 20 / 30 / 50 / 100, annual playlists, anime/game OST charts, artist discography rankings, genre charts) from any song list.

## Highlights

- **Flexible Input**: Works with anything from a plain-text `rank + song title` list to full CSV/JSON metadata exports (QQ Music, NetEase, Spotify, custom spreadsheets).
- **100% Original Audio (Zero Synth)**: Multi-source original audio acquisition (`YouTube → Bilibili → SoundCloud → Official Preview`) + mandatory **DSP Audio Audit** (stereo L/R balance, phase correlation to catch split comparison videos, spectral harshness check to reject piercing MIDI renders, and preview envelope cross-correlation).
- **Choreographed Chorus Drops & Bilingual Scrolling Lyrics**: Auto-detects chorus climaxes from synced LRC, replay heatmaps, and vocal-band energy; displays synced original + Chinese translated scrolling lyrics (or a clean `純音楽 · INSTRUMENTAL` badge for instrumentals).
- **Japanese Music Awards Open-Stage Canvas 2D Engine**:
  - Full-bleed saturated album aura, rotating Astrolabe filigree rings, vertical right-edge editorial typography (`縦書き` supporting sideways ASCII handles + upright CJK), anamorphic flares, 4-point star sparkles, and 48-bin real FFT mirror spectrum.
  - **Unified pure-instrumental transition theme** across Intro & all tier bumpers.
  - **Extended Top-N Story Animations + Floating Lore/Dialogue/MV Quotes** (6 built-in animated presets + JSON-driven quote choreography).
  - **3 Distinct CD-Cover Reveal Entrances**: `drop_slam` (Z-depth slam + screen shake + prism shockwave), `holo_flip_3d` (3D metallic vinyl card flip + astrolabe diamond lock-in), and `golden_curtain_crown` (twin velvet-gold curtains parting + rising slam + descending crown lock-in + solar flare & bubbles).
  - **End-of-Video Multi-Chart Statistics**: Vocalists (excl. instrumentals), Composers, Arrangers, Lyricists (excl. instrumentals), and Albums (with a dedicated single spinning vinyl hero sleeve), each scored by its `#1` winner's original song.
- **Pre-Render Visual QA Gate + Multi-Worker GPU Rendering**: Automated `--preview` PNG capture before launching 6-worker Playwright + FFmpeg (`h264_nvenc` with automatic `libx264` fallback), auto-replacing stale output videos and generating a complete Markdown timeline report.

## Installation

### Global Antigravity Skill (Recommended)
Clone directly into your global Antigravity skills folder:
```bash
git clone https://github.com/YHYShiroha/music-ranking-video-skill.git ~/.gemini/config/skills/music-ranking-video
```

### Workspace-Local Skill
```bash
git clone https://github.com/YHYShiroha/music-ranking-video-skill.git .agents/skills/music-ranking-video
```

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python package & runner — executes `scripts/ranking_cli.py` with `numpy`, `scipy`, `pillow`)
- `ffmpeg` & `ffprobe` on `PATH`
- `yt-dlp` on `PATH`
- Node.js + `playwright-core` + local Chrome/Chromium

## Directory Structure

```text
music-ranking-video/
├── SKILL.md                                  # Agent instructions & workflow
├── README.md                                 # Repository overview
├── scripts/
│   ├── ranking_cli.py                        # Unified CLI (init, fetch-meta, fetch-audio, audit-audio, fetch-lyrics, build-stats, build-master, generate-doc)
│   └── render_video.js                       # Parallel Playwright + FFmpeg GPU/CPU renderer
├── templates/
│   ├── config.example.json                   # Full configuration schema
│   └── scene.html                            # Data-driven 1080p Canvas 2D broadcast stage
└── references/
    ├── audio_sourcing_and_qa.md              # Multi-source audio waterfall & DSP audit rules
    └── visual_design_and_storyboarding.md    # Broadcast visual design & storyboard presets
```

## License

MIT
