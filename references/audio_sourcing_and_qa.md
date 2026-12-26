# Audio Sourcing, DSP Quality Auditing & Lyric Alignment Guide

Reference playbook for `music-ranking-video` Phase 2 & Phase 3.

## 1. Multi-Source Original Audio Waterfall

Always pursue **100% genuine original recordings** in the following priority order:

1. **YouTube Official / Topic / MV (`yt-dlp`)**
   - Query pattern: `"<artist> <title> Topic"` or `"<artist> <title> Official"` or `"<game/anime> OST <title>"`.
   - **Mandatory Title Blacklist** (reject unless explicitly requested): `cover`, `covered by`, `弾いてみた`, `歌ってみた`, `piano`, `ピアノ`, `楽譜`, `synthesia`, `karaoke`, `カラオケ`, `off vocal`, `左右`, `comparison`, `新旧比較`, `nightcore`, `8d`, `slowed`, `mashup`, `remix` (unless original title contains `Mix` / `Remix`).
   - Duration check: Compare candidate duration against expected track duration. Allow `±10%` (or up to `+45s` for Official MVs with intro/outro scenes, which must then be offset-aligned!).
2. **Bilibili Public Stream**
   - Use public `api.bilibili.com/x/player/pagelist?bvid=...` and `playurl?bvid=...&cid=...&fnval=1&qn=32` (`durl` MP4 → `ffmpeg -vn -c:a copy`).
   - Avoid `fnval=16` DASH `.m4s` when mirror hosts return transient 5xx/567 errors.
   - Respect `412` or auth-gated endpoints — never attempt to bypass anti-bot or access checks.
3. **SoundCloud (`yt-dlp scsearch`)**
   - Surprisingly strong source for Japanese VN/game OST tracks missing from YouTube.
   - On Windows with OpenSSL 3 behind local proxies, if `yt-dlp` hits `SSL: UNEXPECTED_EOF_WHILE_READING`, pass `--legacy-server-connect`.
4. **Official 30-Second Preview Fallback (iTunes JP / US / Deezer)**
   - Acceptable only when no full original exists publicly (e.g., strictly DMCA'd studio instrumentals). Mark `audio_status: "official_preview"` in manifest and note transparently in the final timeline Markdown doc.

## 2. Mandatory DSP Audit Thresholds (`audit-audio`)

Every downloaded audio file is decoded to 44.1 kHz stereo float32 and checked against four objective metrics:

| Metric | Healthy Range | Flag / Action |
| --- | --- | --- |
| **L/R RMS Balance (`diff_db`)** | `-2.5 dB` to `+2.5 dB` | `|diff_db| > 3.5 dB` → **FAIL** (one-sided / broken channel; replace audio) |
| **L/R Phase Correlation (`corr`)** | `+0.10` to `+0.99` | `corr < 0.05` → **FAIL** (inverted phase or L/R split dual-recording comparison; replace audio!) |
| **Duration Ratio (`actual / expected`)** | `0.88` to `1.12` | Outside range → **WARN** (verify if MV intro/outro or wrong version / short TV size) |
| **Spectral Centroid & >4kHz Ratio** | Warm piano/OST `< 650 Hz`, rock/pop `< 1800 Hz` | Unusually bright/thin MIDI timbre or low-bitrate artifacts → **WARN** (listen/verify & seek studio OST) |
| **Reference Preview Cross-Correlation** | `best_corr >= 0.60` | When an official 30s preview exists, energy-envelope xcorr proves 100% exact version/mix match and measures exact MV intro offset (`off_sec`) to trim via `ffmpeg -ss <off_sec>`! |

## 3. Chorus Climax & Bilingual Lyric Alignment

1. **Chorus Targeting Priority**:
   - **Priority 1 — Curated / LRC Chorus Line**: Scan synced LRC for repeated chorus hooks (typically 2nd or final chorus for highest emotional payoff).
   - **Priority 2 — Audience Replay Heatmap / Comments**: Check YouTube `heatmap` peak (`value == 1.0`) or comment timestamps (`MM:SS`).
   - **Priority 3 — DSP Vocal-Band Energy**: Bandpass `250–4500 Hz` RMS + onset flux weighted inside `[18%, 85%]` of track duration.
2. **Choreographed Top-N Chorus Drop**:
   - When a Top-N track has a bespoke story animation of `intro_dur` seconds (e.g., `7s`, `12s`, `16s`), start its audio clip at `max(0, chorus_drop_sec - intro_dur)`.
   - Result: Pre-chorus / bridge builds emotional tension during the story animation, and **at `localT == intro_dur`**, the CD cover slams onto screen at the exact millisecond the iconic chorus explodes!
3. **Bilingual Scrolling Lyrics**:
   - Store lines in `lyrics.json` as `[{"t": 109.05, "orig": "大人のあなたは煙草", "zh": "成熟的你宛如指尖香烟"}, ...]`.
   - Always check MV intro offset (`a_minus_b`) so `songTime = clip_start_in_source + localT` highlights each line within `±0.3s` of the vocal entry.
   - Pure instrumental tracks (`is_vocal: false`) automatically render `♪ 純音楽 · INSTRUMENTAL` instead of empty lyric space.
