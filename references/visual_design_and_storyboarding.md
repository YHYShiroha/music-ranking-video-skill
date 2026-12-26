# Visual Design, Escalation Tiers & Storyboarding Guide

Reference playbook for `music-ranking-video` Phase 4 & Phase 5.

## 1. Visual Aesthetic: Japanese Music Awards Open Stage

Avoid generic "AI SaaS dashboard" looks (dark opaque rectangle boxes, flat borders, cramped progress bars, dull dark backgrounds). Instead follow these broadcast motion-design principles:

- **Full-Bleed Saturated Backdrop**: Blur (`12px`) and saturate (`1.65x`, brightness `0.62`) each song's `800×800` cover art with subtle Ken Burns drift + dual radial silk-aurora stage spotlights.
- **Open Typography Stage**: Place rank numerals, title, artist, album, and scrolling lyrics directly on open luminous space with crisp drop shadows and hairline accent bars — no heavy opaque card wrappers around main song text.
- **Luxury Motion Primitives**:
  - **Astrolabe Filigree Rings**: Counter-rotating astronomical degree-tick rings behind album art, escalating from 1 ring (standard) to 4 imperial rings (NO.1).
  - **Vertical Right-Edge Editorial Strip (`縦書き`)**: Sideways Latin handle (`rotate(90°)`) seamlessly flowing into upright CJK tier text (`YHYShiroha的年度歌单・至高之冠`).
  - **Anamorphic Horizontal Lens Flares & 4-Point Diamond Star Sparkles**: Triggered on rank reveal, progress playhead tip, and #1 bar tips.
  - **48-Bin Fluid Mirror Spectrum**: Glowing spline aurora wave behind tapered jewel-gradient bars with soft floor reflection.
- **Non-Linear Milestone Progress Rail**: Allocate proportional visual space for dense standard ranks (`#N → TOP 10`) and spacious spotlight segments for elite ranks (`TOP 10 → TOP 5 → TOP 3 → NO.1`) so milestone labels never collide regardless of whether the chart has 10, 20, 50, or 100 songs.

## 2. Recommended Escalation Blueprint (Customizable for Any TOP N)

| Tier | Default Ranks | Unified Transition Bumper | Story Intro | CD-Cover Entrance | Post-Cut Stage | Total Dwell |
| --- | :---: | :---: | :---: | --- | :---: | :---: |
| **Standard** | `#N – #11` | Opening Mosaic (`5.5s`) | — | Slide + Spinning Vinyl + 1-Ring Astrolabe | `10.5s` | `10.5s` |
| **TOP 10** | `#10 – #06` | `2.4s` Starburst | — | Ice-Blue Volumetric Rays + 2-Ring Astrolabe | `12.5s` | `12.5s` |
| **TOP 5** | `#05 – #04` | `2.8s` Neon Warp | `7.0s` (2 quotes) | **`drop_slam`**: Z-depth slam + heavy shake + prism shockwave | `10.0s` | `17.0s` |
| **TOP 3** | `#03 – #02` | `3.4s` Podium Surge | `12.0s` (3 acts, 3 quotes) | **`holo_flip_3d`**: 3D metallic vinyl flip + diamond astrolabe lock | `15.0s` | `27.0s` |
| **NO. 1** | `#01` | `4.8s` 3-2-1 Countdown | `16.0s` (4 acts, 4 quotes) | **`golden_curtain_crown`**: Twin gold curtains + rising slam + descending crown + solar flare & bubbles | `20.0s` | `36.0s` |

*(For shorter charts like TOP 10 or TOP 20, scale tiers cleanly in `config.json`, e.g., Standard `#20–#6`, TOP 5 `#5–#4`, TOP 3 `#3–#2`, NO.1 `#1`.)*

## 3. Top-N Story Animation & Non-Obstructive Lore Quotes

Every Top-N story animation should tie visually and textually to the song's world (game plot, anime arc, MV imagery, or iconic lyrics):

- **Placement Rule**: Keep floating quotes in open negative space (top-left, upper-right, bottom-right, or subtle upper/lower editorial bands) with a soft horizontal mist fade behind text so they **never obscure the animated subject or central title**.
- **Built-In Story Presets** (selectable via `story_preset` in `config.json`):
  1. `starry_stairs`: Twilight constellation sky + flowing staff ribbons + 12 ascending crystal steps + rising sakura petals.
  2. `midnight_gallery`: Slow dolly-in midnight art museum + 5 gilded spotlight frames revealing sequentially + golden fireflies.
  3. `moonlit_voyage`: Shooting stars + majestic rising full moon + silhouette ark sailing across moonlit waves into rose-gold dawn.
  4. `starry_cypress`: Van Gogh impasto starry vortices + crescent sun-moon + swaying flame-cypress silhouette + erupting sakura snow.
  5. `rain_smoke_bubbles`: 4-act arc — rainy neon twilight window → clearing mountain night with meteors → curling smoke meeting iridescent soap bubbles → golden solar bloom & descending crown.
  6. `aurora_prism` (generic reusable preset): Flowing aurora ribbons, orbiting constellations, geometric light shards, and album-palette bloom — ideal for any song without a custom canvas preset!

## 4. End-of-Video Multi-Chart Statistics Design

- Supported out-of-the-box charts: `vocalists` (excluding instrumentals), `composers`, `arrangers`, `lyricists` (excluding instrumentals), `albums` (all songs), or any custom credit dimension.
- **Deduplicated Covers**: For person/artist charts, show up to 4 **distinct** album covers in the champion's 2×2 pedestal mosaic. For the **Albums** chart (where `#1` is a single album), automatically switch the pedestal to **one grand vinyl-framed album sleeve** with a spinning record peeking out the right side.
- **Distinct Champion BGM**: Assign each stats page a distinct original song by that chart's `#1` winner so the ending stays musically fresh.

## 5. Pre-Render Visual QA Checklist

Before starting full multi-worker rendering, inspect `--preview` PNGs for:
1. Brand text in Intro, Top-Left HUD, Vertical Right Strip, Countdown, Outro, and Stats (`1/K..K/K`).
2. Zero overlapping labels on the top milestone rail.
3. Top-N story quotes legible and never blocking focal animations.
4. CD-cover entrance keyframes (`drop_slam`, `holo_flip_3d`, `golden_curtain_crown`) crisp and dynamic.
5. Bilingual lyrics active line + Chinese translation crisp, centered, and matching the exact playback timestamp.
6. Stats bars, long titles (especially albums), and champion pedestals clean without truncation glitches or duplicate tiles.
