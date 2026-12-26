#!/usr/bin/env python3
"""Universal CLI toolkit for the `music-ranking-video` Antigravity skill.

Run via `uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py <subcommand> ...`.
All subcommands write structured output to files (--output / --out-dir) and emit
only concise status lines to stdout.
"""

import argparse
import colorsys
import csv
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

try:
    import msvcrt
except ImportError:
    msvcrt = None
try:
    import fcntl
except ImportError:
    fcntl = None

SR = 44100
DEFAULT_FPS = 30
DEFAULT_FFT_BINS = 48

BLACKLIST_TOKENS = (
    "cover", "covered by", "弾いてみた", "歌ってみた", "piano ver", "piano cover",
    "ピアノ楽譜", "楽譜", "钢琴谱", "synthesia", "karaoke", "カラオケ", "off vocal",
    "左右", "comparison", "新旧比較", "nightcore", "8d audio", "slowed", "mashup",
)


class RateLimitError(Exception):
    """Raised when an upstream HTTP API responds with HTTP 429 after retries."""


class CrossProcessRateLimiter:
    """File-lock backed rate limiter using monotonic/epoch pacing across subagents."""

    def __init__(self, namespace: str, min_interval_sec: float):
        self.min_interval = max(0.05, float(min_interval_sec))
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", namespace)
        self.lock_path = os.path.join(tempfile.gettempdir(), f"mrv_rl_{safe}.lock")
        self._last_mono = 0.0

    def wait(self):
        # Fast in-process monotonic guard
        now_m = time.monotonic()
        if self._last_mono > 0 and (now_m - self._last_mono) < self.min_interval:
            time.sleep(self.min_interval - (now_m - self._last_mono))

        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        with open(self.lock_path, "a+", encoding="utf-8") as fh:
            self._lock(fh)
            try:
                fh.seek(0)
                raw = fh.read().strip()
                last_ts = float(raw) if raw else 0.0
                now = time.time()
                delta = now - last_ts
                if delta < self.min_interval:
                    time.sleep(self.min_interval - delta)
                fh.seek(0)
                fh.truncate()
                fh.write(f"{time.time():.6f}")
                fh.flush()
                self._last_mono = time.monotonic()
            finally:
                self._unlock(fh)

    @staticmethod
    def _lock(fh):
        if msvcrt is not None:
            fh.seek(0)
            while True:
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
                    return
                except OSError:
                    time.sleep(0.05)
        elif fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)

    @staticmethod
    def _unlock(fh):
        if msvcrt is not None:
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        elif fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


class RateLimitedHTTPClient:
    """Stdlib urllib HTTP client with cross-process rate limiting & retry logic."""

    def __init__(self, namespace: str, min_interval_sec: float, default_headers=None):
        self.limiter = CrossProcessRateLimiter(namespace, min_interval_sec)
        self.min_interval = min_interval_sec
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MusicRankingVideoCLI/1.0",
            "Accept": "application/json",
        }
        if default_headers:
            self.headers.update(default_headers)

    def get_bytes(self, url: str, params=None, headers=None, retries: int = 3, timeout: int = 25) -> bytes:
        full_url = url
        if params:
            sep = "&" if "?" in url else "?"
            full_url = f"{url}{sep}{urllib_parse.urlencode(params)}"
        req_headers = dict(self.headers)
        if headers:
            req_headers.update(headers)

        for attempt in range(retries):
            self.limiter.wait()
            req = urllib_request.Request(full_url, headers=req_headers)
            try:
                with urllib_request.urlopen(req, timeout=timeout) as resp:
                    return resp.read()
            except urllib_error.HTTPError as e:
                if e.code == 429:
                    wait = 2 ** (attempt + 1)
                    print(f"[rate-limit 429] {full_url} retrying in {wait}s ({attempt+1}/{retries})", file=sys.stderr)
                    if attempt == retries - 1:
                        raise RateLimitError(
                            f"HTTP 429 from {full_url} (paced at {1.0/self.min_interval:.2f} req/s) after {retries} retries"
                        ) from e
                    time.sleep(wait)
                    continue
                if e.code >= 500:
                    wait = 2 ** attempt
                    print(f"[server {e.code}] {full_url} retrying in {wait}s ({attempt+1}/{retries})", file=sys.stderr)
                    if attempt == retries - 1:
                        raise RuntimeError(f"HTTP {e.code} from {full_url} after {retries} retries") from e
                    time.sleep(wait)
                    continue
                try:
                    body = e.read().decode("utf-8", errors="replace")[:800]
                except OSError:
                    body = str(e.reason)
                raise RuntimeError(f"HTTP {e.code} from {full_url}: {body}") from e
            except urllib_error.URLError as e:
                if attempt == retries - 1:
                    raise RuntimeError(f"Connection failed for {full_url}: {e}") from e
                time.sleep(2 ** attempt)
        raise RuntimeError(f"Exhausted retries for {full_url}")

    def get_json(self, url: str, params=None, headers=None, retries: int = 3):
        raw = self.get_bytes(url, params=params, headers=headers, retries=retries)
        return json.loads(raw.decode("utf-8", errors="replace"))


def write_json(path: str, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"Success! Wrote JSON to: {path}")


def parse_duration_sec(val) -> int:
    if val is None or val == "":
        return 0
    if isinstance(val, (int, float)):
        return int(round(float(val)))
    s = str(val).strip()
    if s.isdigit():
        return int(s)
    m = re.match(r"^(\d+):(\d+(?:\.\d+)?)$", s)
    if m:
        return int(m.group(1)) * 60 + int(round(float(m.group(2))))
    return 0


def fmt_mmss(sec: float) -> str:
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    r = sec - m * 60
    return f"{m:02d}:{r:04.1f}"


def fmt_dur(sec: int) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def clean_orig_title(title: str) -> str:
    t = str(title or "").strip()
    m = re.match(r"^(.+?)\s*[\(（][^\)）]+[\)）]\s*$", t)
    if m and len(m.group(1).strip()) >= 2:
        return m.group(1).strip()
    return t


def parse_input_songs(input_path: str):
    ext = os.path.splitext(input_path)[1].lower()
    songs = []

    if ext == ".json":
        with open(input_path, "r", encoding="utf-8-sig") as f:
            raw = json.load(f)
        items = raw["songs"] if isinstance(raw, dict) and "songs" in raw else raw
        for idx, it in enumerate(items, 1):
            rank = int(it.get("rank") or it.get("序号") or idx)
            title = str(it.get("title") or it.get("歌名") or it.get("歌曲名") or it.get("name") or "").strip()
            songs.append({
                "rank": rank,
                "title": title,
                "orig_title": str(it.get("orig_title") or clean_orig_title(title)),
                "artist": str(it.get("artist") or it.get("歌手") or "").strip(),
                "album": str(it.get("album") or it.get("专辑") or "").strip(),
                "duration_sec": parse_duration_sec(it.get("duration_sec") or it.get("duration") or it.get("时长")),
                "duration_str": str(it.get("duration_str") or it.get("时长") or "").strip(),
                "songmid": str(it.get("songmid") or "").strip(),
                "song_url": str(it.get("song_url") or it.get("链接") or it.get("歌曲链接") or "").strip(),
                "cover_url": str(it.get("cover_url") or it.get("专辑封面") or it.get("封面") or "").strip(),
            })
    elif ext == ".csv":
        with open(input_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for idx, row in enumerate(reader, 1):
                def pick(*keys):
                    for k in keys:
                        if k in row and row[k] is not None and str(row[k]).strip() != "":
                            return str(row[k]).strip()
                    return ""

                rank_s = pick("rank", "序号", "排名", "no", "NO", "#")
                rank = int(re.sub(r"[^\d]", "", rank_s)) if re.search(r"\d", rank_s) else idx
                title = pick("title", "歌名", "歌曲名", "歌曲", "曲名", "name", "Title", "Song")
                artist = pick("artist", "歌手", "艺术家", "Artist", "Singer")
                album = pick("album", "专辑", "唱片", "Album")
                dur_str = pick("duration", "duration_str", "时长", "Duration")
                dur_sec = parse_duration_sec(dur_str)
                url = pick("song_url", "歌曲链接", "链接", "url", "URL")
                mid = pick("songmid", "mid")
                if not mid and "songDetail/" in url:
                    mid = url.split("songDetail/")[1].split("?")[0].split("/")[0]
                cover = pick("cover_url", "专辑封面", "封面", "封面链接", "cover")
                songs.append({
                    "rank": rank,
                    "title": title,
                    "orig_title": clean_orig_title(title),
                    "artist": artist,
                    "album": album,
                    "duration_sec": dur_sec,
                    "duration_str": dur_str or (fmt_dur(dur_sec) if dur_sec else ""),
                    "songmid": mid,
                    "song_url": url,
                    "cover_url": cover,
                })
    else:
        # Plain text / Markdown numbered list: e.g. "1. Song Title - Artist" or "#10 Song Title"
        with open(input_path, "r", encoding="utf-8-sig") as f:
            lines = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("//")]
        auto_rank = 1
        for ln in lines:
            m = re.match(r"^(?:#|No\.?\s*|第)?(\d+)[\.\)）、:\s-]+(.+)$", ln, re.IGNORECASE)
            if m:
                rank = int(m.group(1))
                rest = m.group(2).strip()
            else:
                rank = auto_rank
                rest = ln
            auto_rank += 1
            artist = ""
            title = rest
            for sep in (" - ", " — ", " / ", " | "):
                if sep in rest:
                    parts = rest.split(sep, 1)
                    title, artist = parts[0].strip(), parts[1].strip()
                    break
            songs.append({
                "rank": rank,
                "title": title,
                "orig_title": clean_orig_title(title),
                "artist": artist,
                "album": "",
                "duration_sec": 0,
                "duration_str": "",
                "songmid": "",
                "song_url": "",
                "cover_url": "",
            })

    songs.sort(key=lambda s: s["rank"])
    return songs


def default_config_for_songs(songs, title, brand, order):
    total = len(songs)
    tiers = [
        {"id": "no1", "max_rank": 1, "dwell": 36.0, "label": "ANNUAL GRAND CHAMPION · 年度冠军", "vert_suffix": "至高之冠"},
        {"id": "top3", "max_rank": 3, "dwell": 27.0, "label": "TOP 3 PODIUM · 荣耀三甲", "vert_suffix": "荣耀三甲"},
        {"id": "top5", "max_rank": 5, "dwell": 17.0, "label": "TOP 5 HALL OF FAME · 殿堂五强", "vert_suffix": "殿堂五强"},
    ]
    if total > 10:
        tiers.append({"id": "top10", "max_rank": 10, "dwell": 12.5, "label": "TOP 10 ELITE SELECTION · 年度十佳", "vert_suffix": "年度十佳"})
    tiers.append({"id": "standard", "max_rank": 9999, "dwell": 10.5, "label": f"{brand} · 精选榜单", "vert_suffix": ""})

    return {
        "video_title": title,
        "brand_name": brand,
        "intro_eyebrow": "PERSONAL MUSIC RANKING AWARDS",
        "intro_subtitle": f"TOP {total} 原曲高潮全收录  ·  第 {total} 名 ⟶ 第 1 名 逐级加码揭晓" if order == "desc" else f"TOP {total} 原曲高潮全收录  ·  第 1 名 ⟶ 第 {total} 名 精选展映",
        "order": order,
        "fps": DEFAULT_FPS,
        "width": 1920,
        "height": 1080,
        "fft_bins": DEFAULT_FFT_BINS,
        "output_filename": "music_ranking_video.mp4",
        "tiers": tiers,
        "bumpers": {
            "unified_bgm_rank": songs[-1]["rank"] if songs else 1,
            "intro": {"dur": 5.5, "bgm_start": 2.0, "rms": 0.165, "title": brand, "subtitle": f"TOP {total} · #{total} → #1"},
            "top10": {"dur": 2.4, "bgm_start": 20.0, "rms": 0.172, "title": "TOP 10", "subtitle": f"{brand}十佳 · 进入核心殿堂"},
            "top5": {"dur": 2.8, "bgm_start": 40.0, "rms": 0.178, "title": "TOP 5", "subtitle": "殿堂五强 · 专属剧情动画与高光盛典"},
            "top3": {"dur": 3.4, "bgm_start": 60.0, "rms": 0.184, "title": "TOP 3", "subtitle": "荣耀三甲 · 终极悬念揭晓"},
            "no1": {"dur": 4.8, "bgm_start": 80.0, "rms": 0.195, "title": "NO. 1", "subtitle": f"{brand} · 冠军单曲 GRAND FINALE"},
            "outro": {"dur": 6.5, "bgm_start": 100.0, "rms": 0.160, "title": f"{brand} · TOP {min(10, total)} 荣耀殿堂", "subtitle": "THANK YOU FOR LISTENING"},
        },
        "top_stories": {
            "5": {"intro_dur": 7.0, "post_dur": 10.0, "cd_entrance": "drop_slam", "story_preset": "starry_stairs", "tagline": "殿堂五强 · 旋律高光", "quotes": []},
            "4": {"intro_dur": 7.0, "post_dur": 10.0, "cd_entrance": "drop_slam", "story_preset": "midnight_gallery", "tagline": "殿堂五强 · 艺术殿堂", "quotes": []},
            "3": {"intro_dur": 12.0, "post_dur": 15.0, "cd_entrance": "holo_flip_3d", "story_preset": "moonlit_voyage", "tagline": "荣耀季军 · 史诗启航", "quotes": []},
            "2": {"intro_dur": 12.0, "post_dur": 15.0, "cd_entrance": "holo_flip_3d", "story_preset": "starry_cypress", "tagline": "荣耀亚军 · 星夜流光", "quotes": []},
            "1": {"intro_dur": 16.0, "post_dur": 20.0, "cd_entrance": "golden_curtain_crown", "story_preset": "rain_smoke_bubbles", "tagline": "至高之冠 · 年度冠军单曲", "quotes": []},
        },
        "stats_pages": [
            {"kind": "stats_vocalists", "chart_key": "vocalists", "title": "年度歌手榜 · VOCALISTS", "subtitle": "仅统计人声曲目 · 不计入纯音乐", "champion_badge": "NO.1 MOST FEATURED VOCALIST", "dur": 10.5},
            {"kind": "stats_composers", "chart_key": "composers", "title": "年度作曲榜 · COMPOSERS", "subtitle": "全榜曲目作曲署名统计", "champion_badge": "NO.1 MOST FEATURED COMPOSER", "dur": 10.5},
            {"kind": "stats_arrangers", "chart_key": "arrangers", "title": "年度编曲榜 · ARRANGERS", "subtitle": "全榜曲目编曲署名统计", "champion_badge": "NO.1 MOST FEATURED ARRANGER", "dur": 10.5},
            {"kind": "stats_lyricists", "chart_key": "lyricists", "title": "年度作词榜 · LYRICISTS", "subtitle": "仅统计人声曲目作词署名 · 不计入纯音乐", "champion_badge": "NO.1 MOST FEATURED LYRICIST", "dur": 10.5},
            {"kind": "stats_albums", "chart_key": "albums", "title": "年度专辑榜 · ALBUMS", "subtitle": "全榜曲目所属专辑收录数排行", "champion_badge": "NO.1 MOST FEATURED ALBUM", "dur": 10.5},
        ],
    }


def extract_palette(img_path: str):
    from PIL import Image
    import numpy as np

    im = Image.open(img_path).convert("RGB").resize((64, 64))
    arr = np.asarray(im, dtype=np.float32).reshape(-1, 3) / 255.0
    hsv = np.array([colorsys.rgb_to_hsv(r, g, b) for r, g, b in arr])
    sat_mask = (hsv[:, 1] > 0.25) & (hsv[:, 2] > 0.22) & (hsv[:, 2] < 0.95)
    cand = arr[sat_mask] if np.sum(sat_mask) >= 16 else arr
    mean_rgb = cand.mean(axis=0)
    h, s, v = colorsys.rgb_to_hsv(*mean_rgb)
    acc = colorsys.hsv_to_rgb(h, max(0.55, min(0.88, s * 1.25)), max(0.78, min(0.98, v * 1.2)))
    sec = colorsys.hsv_to_rgb((h + 0.14) % 1.0, max(0.50, min(0.85, s * 1.15)), max(0.75, min(0.95, v * 1.15)))
    bg = colorsys.hsv_to_rgb(h, min(0.65, max(0.35, s)), 0.18)

    def to255(rgb):
        return [int(round(c * 255)) for c in rgb]

    acc_i, sec_i, bg_i = to255(acc), to255(sec), to255(bg)
    return {
        "accent": acc_i,
        "accent_hex": "#{:02x}{:02x}{:02x}".format(*acc_i),
        "secondary": sec_i,
        "secondary_hex": "#{:02x}{:02x}{:02x}".format(*sec_i),
        "bg": bg_i,
        "bg_hex": "#{:02x}{:02x}{:02x}".format(*bg_i),
    }


def cmd_init(args):
    songs = parse_input_songs(args.input)
    if not songs:
        print("Error: No songs parsed from input.", file=sys.stderr)
        sys.exit(1)
    write_json(args.output, songs)
    if args.config_out:
        cfg = default_config_for_songs(songs, args.title, args.brand or args.title, args.order)
        write_json(args.config_out, cfg)


def cmd_fetch_meta(args):
    with open(args.songs, "r", encoding="utf-8") as f:
        songs = json.load(f)
    os.makedirs(args.covers_dir, exist_ok=True)
    itunes = RateLimitedHTTPClient("itunes_search", 3.2)
    img_client = RateLimitedHTTPClient("cover_download", 0.25, {"Accept": "image/*,*/*"})

    subset = songs[: args.limit]
    for s in subset:
        rank = s["rank"]
        cov_path = os.path.join(args.covers_dir, f"rank_{rank:02d}.jpg")
        need_meta = not (s.get("artist") and s.get("album") and s.get("cover_url"))
        if need_meta:
            q = f"{s.get('orig_title') or s['title']} {s.get('artist', '')}".strip()
            try:
                res = itunes.get_json(
                    "https://itunes.apple.com/search",
                    params={"term": q, "country": args.country, "media": "music", "limit": 3},
                )
                hits = res.get("results") or []
                if hits:
                    h0 = hits[0]
                    if not s.get("artist"):
                        s["artist"] = h0.get("artistName", "")
                    if not s.get("album"):
                        s["album"] = h0.get("collectionName", "")
                    if not s.get("duration_sec") and h0.get("trackTimeMillis"):
                        s["duration_sec"] = int(round(h0["trackTimeMillis"] / 1000.0))
                        s["duration_str"] = fmt_dur(s["duration_sec"])
                    if not s.get("cover_url") and h0.get("artworkUrl100"):
                        s["cover_url"] = h0["artworkUrl100"].replace("100x100bb", "800x800bb")
                    if h0.get("previewUrl"):
                        s["itunes_preview_url"] = h0["previewUrl"]
            except Exception as e:
                print(f"[warn] meta lookup failed #{rank:02d}: {e}", file=sys.stderr)

        if not os.path.exists(cov_path) and s.get("cover_url"):
            url = s["cover_url"].replace("T002R300x300M000", "T002R800x800M000")
            try:
                raw = img_client.get_bytes(url)
                with open(cov_path, "wb") as cf:
                    cf.write(raw)
            except Exception as e:
                print(f"[warn] cover download failed #{rank:02d}: {e}", file=sys.stderr)

        if os.path.exists(cov_path):
            s["cover_file"] = f"rank_{rank:02d}.jpg"
            try:
                s["palette"] = extract_palette(cov_path)
            except Exception as e:
                print(f"[warn] palette extraction failed #{rank:02d}: {e}", file=sys.stderr)
        else:
            s.setdefault("palette", {
                "accent": [130, 195, 255], "accent_hex": "#82c3ff",
                "secondary": [210, 145, 255], "secondary_hex": "#d291ff",
                "bg": [16, 22, 42], "bg_hex": "#10162a",
            })

    write_json(args.output, songs)


def is_blacklisted_candidate(cand_title: str, orig_title: str) -> bool:
    low = (cand_title or "").lower()
    orig_low = (orig_title or "").lower()
    for tok in BLACKLIST_TOKENS:
        if tok in low and tok not in orig_low:
            return True
    return False


def cmd_fetch_audio(args):
    with open(args.songs, "r", encoding="utf-8") as f:
        songs = json.load(f)
    os.makedirs(args.audio_dir, exist_ok=True)
    yt_limiter = CrossProcessRateLimiter("yt_dlp", 1.5)
    itunes = RateLimitedHTTPClient("itunes_audio", 3.2)

    subset = songs[: args.limit]
    for s in subset:
        rank = s["rank"]
        if s.get("audio_file") and os.path.exists(s["audio_file"]) and not args.overwrite:
            continue

        out_path = os.path.join(args.audio_dir, f"rank_{rank:02d}_orig.m4a")
        if os.path.exists(out_path) and os.path.getsize(out_path) > 80_000 and not args.overwrite:
            s["audio_file"] = out_path
            s.setdefault("audio_status", "original_full")
            continue

        query = f"{s.get('artist', '')} {s.get('orig_title') or s['title']}".strip()
        exp_dur = s.get("duration_sec") or 0
        matched = None

        # 1. YouTube search -> filter blacklist & duration match
        yt_limiter.wait()
        try:
            p = subprocess.run(
                ["yt-dlp", "--flat-playlist", "--dump-json", "--no-warnings", f"ytsearch6:{query}"],
                capture_output=True, text=True, timeout=35,
            )
            cands = []
            for ln in p.stdout.splitlines():
                if not ln.strip():
                    continue
                d = json.loads(ln)
                ct = d.get("title") or ""
                cd = float(d.get("duration") or 0)
                if cd < 45 or is_blacklisted_candidate(ct, s["title"]):
                    continue
                score = 0.0
                if "topic" in (d.get("uploader") or "").lower() or "official" in (d.get("uploader") or "").lower():
                    score += 3.0
                if exp_dur > 0:
                    ratio = abs(cd - exp_dur) / max(exp_dur, 1)
                    score += max(0.0, 5.0 - ratio * 15.0)
                cands.append((score, d))
            cands.sort(key=lambda x: -x[0])
            if cands:
                best = cands[0][1]
                vid = best["id"]
                yt_limiter.wait()
                dl = subprocess.run(
                    [
                        "yt-dlp", "-f", "bestaudio[ext=m4a]/bestaudio",
                        "--no-playlist", "--no-warnings",
                        "-o", out_path, f"https://www.youtube.com/watch?v={vid}",
                    ],
                    capture_output=True, text=True, timeout=90,
                )
                if dl.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 50_000:
                    matched = ("original_full", "youtube_original", f"https://www.youtube.com/watch?v={vid}", best.get("title"), best.get("uploader"))
        except Exception as e:
            print(f"[warn] YT fetch failed #{rank:02d}: {e}", file=sys.stderr)

        # 2. SoundCloud fallback (uses --legacy-server-connect for OpenSSL 3 proxy resilience)
        if not matched:
            yt_limiter.wait()
            try:
                p = subprocess.run(
                    ["yt-dlp", "--legacy-server-connect", "--flat-playlist", "--dump-json", "--no-warnings", f"scsearch3:{query}"],
                    capture_output=True, text=True, timeout=35,
                )
                for ln in p.stdout.splitlines():
                    if not ln.strip():
                        continue
                    d = json.loads(ln)
                    ct = d.get("title") or ""
                    cd = float(d.get("duration") or 0)
                    if cd < 45 or is_blacklisted_candidate(ct, s["title"]):
                        continue
                    wurl = d.get("webpage_url") or d.get("url")
                    if not wurl:
                        continue
                    yt_limiter.wait()
                    dl = subprocess.run(
                        [
                            "yt-dlp", "--legacy-server-connect", "-x", "--audio-format", "m4a",
                            "--audio-quality", "0", "--no-playlist", "--no-warnings",
                            "-o", os.path.join(args.audio_dir, f"rank_{rank:02d}_orig.%(ext)s"),
                            wurl,
                        ],
                        capture_output=True, text=True, timeout=90,
                    )
                    if dl.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 50_000:
                        matched = ("original_full", "soundcloud_original", wurl, ct, d.get("uploader"))
                        break
            except Exception as e:
                print(f"[warn] SoundCloud fetch failed #{rank:02d}: {e}", file=sys.stderr)

        # 3. Official 30s preview fallback if enabled
        if not matched and args.allow_preview_fallback:
            purl = s.get("itunes_preview_url")
            if not purl:
                try:
                    res = itunes.get_json("https://itunes.apple.com/search", params={"term": query, "country": "jp", "media": "music", "limit": 2})
                    hits = res.get("results") or []
                    if hits:
                        purl = hits[0].get("previewUrl")
                except Exception:
                    purl = None
            if purl:
                try:
                    raw = itunes.get_bytes(purl, headers={"Accept": "*/*"})
                    with open(out_path, "wb") as af:
                        af.write(raw)
                    matched = ("official_preview", "itunes_jp", purl, s["title"], s.get("artist"))
                except Exception as e:
                    print(f"[warn] iTunes preview failed #{rank:02d}: {e}", file=sys.stderr)

        if matched:
            st, src, url, mt, ma = matched
            s["audio_status"] = st
            s["audio_source"] = src
            s["audio_file"] = out_path
            s["source_url"] = url
            s["matched_track"] = mt
            s["matched_artist"] = ma
        else:
            s["audio_status"] = "missing"
            s["audio_file"] = None
            print(f"[MISSING] #{rank:02d} {s['title']} — needs manual source", file=sys.stderr)

    write_json(args.output, songs)


def decode_audio_ffmpeg(path: str, sr: int = SR, channels: int = 2):
    import numpy as np
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", path, "-ac", str(channels), "-ar", str(sr), "-f", "f32le", "pipe:1",
    ]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    arr = np.frombuffer(raw, dtype=np.float32)
    if channels == 2:
        if len(arr) % 2 != 0:
            arr = arr[:-1]
        return arr.reshape(-1, 2)
    return arr


def cmd_audit_audio(args):
    import numpy as np

    with open(args.manifest, "r", encoding="utf-8") as f:
        songs = json.load(f)

    report = {"summary": {"total": len(songs), "ok": 0, "warn": 0, "fail": 0}, "tracks": []}
    for s in songs:
        rank = s["rank"]
        af = s.get("audio_file")
        entry = {"rank": rank, "title": s.get("orig_title") or s["title"], "audio_file": af, "status": "OK", "issues": []}
        if not af or not os.path.exists(af):
            entry["status"] = "FAIL"
            entry["issues"].append("Missing audio file")
            report["summary"]["fail"] += 1
            report["tracks"].append(entry)
            continue

        try:
            arr = decode_audio_ffmpeg(af, sr=SR, channels=2)
            dur = len(arr) / float(SR)
            l, r = arr[:, 0], arr[:, 1]
            rms_l = float(np.sqrt(np.mean(l ** 2) + 1e-12))
            rms_r = float(np.sqrt(np.mean(r ** 2) + 1e-12))
            diff_db = 20.0 * math.log10((rms_l + 1e-9) / (rms_r + 1e-9))
            corr = float(np.corrcoef(l, r)[0, 1]) if (rms_l > 1e-6 and rms_r > 1e-6) else 0.0

            mono = arr.mean(axis=1)
            nfft = 4096
            freqs = np.fft.rfftfreq(nfft, 1.0 / SR)
            spec = np.zeros(len(freqs), dtype=np.float64)
            step = max(1, len(mono) // 180)
            win = np.hanning(nfft)
            for i in range(0, max(1, len(mono) - nfft), step):
                seg = mono[i : i + nfft]
                if len(seg) == nfft:
                    spec += np.abs(np.fft.rfft(seg * win)) ** 2
            centroid = float(np.sum(freqs * spec) / (np.sum(spec) + 1e-12))
            hf_ratio = float(np.sum(spec[freqs > 4000.0]) / (np.sum(spec) + 1e-12))

            entry.update({
                "duration_sec": round(dur, 2),
                "expected_duration_sec": s.get("duration_sec") or 0,
                "lr_diff_db": round(diff_db, 2),
                "lr_corr": round(corr, 3),
                "spectral_centroid_hz": round(centroid, 1),
                "hf_over_4khz_pct": round(hf_ratio * 100.0, 2),
            })

            if abs(diff_db) > 3.5:
                entry["status"] = "FAIL"
                entry["issues"].append(f"Severe L/R imbalance ({diff_db:+.2f} dB)")
            if corr < 0.05:
                entry["status"] = "FAIL"
                entry["issues"].append(f"Broken stereo / split L-R comparison (corr={corr:+.3f})")

            exp = s.get("duration_sec") or 0
            if exp > 45 and abs(dur - exp) / exp > 0.12:
                if entry["status"] == "OK":
                    entry["status"] = "WARN"
                entry["issues"].append(f"Duration mismatch: actual {dur:.1f}s vs expected {exp}s (check MV intro or version)")
            if dur < 45.0:
                if entry["status"] == "OK":
                    entry["status"] = "WARN"
                entry["issues"].append("Short preview (<45s) instead of full track")
        except Exception as e:
            entry["status"] = "FAIL"
            entry["issues"].append(f"Decode error: {e}")

        report["summary"][entry["status"].lower()] += 1
        report["tracks"].append(entry)

    write_json(args.output, report)
    print(f"Audit summary: OK={report['summary']['ok']} WARN={report['summary']['warn']} FAIL={report['summary']['fail']}")


def parse_lrc_text(lrc_text: str):
    lines = []
    for raw_ln in (lrc_text or "").splitlines():
        matches = re.findall(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]", raw_ln)
        if not matches:
            continue
        text = re.sub(r"\[[^\]]+\]", "", raw_ln).strip()
        if not text:
            continue
        # Skip metadata credits lines inside LRC
        if re.match(r"^(词|曲|编曲|作词|作曲|演唱|制作人|混音|母带|Lyric|Composer|Arranger)\s*[:：]", text, re.IGNORECASE):
            continue
        for mm, ss, ms in matches:
            frac = float(f"0.{ms}") if ms else 0.0
            t = int(mm) * 60 + int(ss) + frac
            lines.append({"t": round(t, 2), "orig": text, "zh": ""})
    lines.sort(key=lambda x: x["t"])
    return lines


def cmd_fetch_lyrics(args):
    with open(args.manifest, "r", encoding="utf-8") as f:
        songs = json.load(f)

    qq_client = RateLimitedHTTPClient("qq_lyrics", 1.0, {"Referer": "https://y.qq.com/"})
    lrclib = RateLimitedHTTPClient("lrclib", 1.0)
    out = {}

    for s in songs[: args.limit]:
        rank = str(s["rank"])
        lines = []
        source = "none"

        # 1. QQ Music synced LRC if songmid is present
        if s.get("songmid"):
            try:
                data = qq_client.get_json(
                    "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg",
                    params={"songmid": s["songmid"], "format": "json", "nobase64": "1"},
                )
                lrc = data.get("lyric") or ""
                lines = parse_lrc_text(lrc)
                if lines:
                    source = "qq_music_lrc"
                    trans = data.get("trans") or ""
                    if trans:
                        zh_map = {round(x["t"], 1): x["orig"] for x in parse_lrc_text(trans)}
                        for ln in lines:
                            key = round(ln["t"], 1)
                            if key in zh_map:
                                ln["zh"] = zh_map[key]
            except Exception as e:
                print(f"[warn] QQ lyric failed #{s['rank']:02d}: {e}", file=sys.stderr)

        # 2. Public LRCLIB fallback
        if not lines:
            try:
                params = {"track_name": s.get("orig_title") or s["title"]}
                if s.get("artist"):
                    params["artist_name"] = s["artist"].split("/")[0].split("(")[0].strip()
                res = lrclib.get_json("https://lrclib.net/api/search", params=params)
                if isinstance(res, list):
                    for item in res:
                        if item.get("syncedLyrics"):
                            lines = parse_lrc_text(item["syncedLyrics"])
                            if lines:
                                source = "lrclib"
                                break
            except Exception as e:
                print(f"[warn] LRCLIB failed #{s['rank']:02d}: {e}", file=sys.stderr)

        out[rank] = {"rank": s["rank"], "title": s.get("orig_title") or s["title"], "source": source, "lines": lines}

    write_json(args.output, out)


def cmd_build_stats(args):
    with open(args.manifest, "r", encoding="utf-8") as f:
        songs = json.load(f)
    credits_per_song = {}
    if args.credits and os.path.exists(args.credits):
        with open(args.credits, "r", encoding="utf-8") as f:
            raw_c = json.load(f)
            credits_per_song = raw_c.get("per_song", raw_c)

    per_song = {}
    for s in songs:
        rk = str(s["rank"])
        c = dict(credits_per_song.get(rk) or {})
        is_vocal = c.get("is_vocal", True)
        default_artists = [a.strip() for a in re.split(r"[/、,&]", s.get("artist") or "") if a.strip()]
        per_song[rk] = {
            "is_vocal": bool(is_vocal),
            "vocalists": c.get("vocalists", default_artists if is_vocal else []),
            "composers": c.get("composers", default_artists),
            "arrangers": c.get("arrangers", c.get("composers", default_artists)),
            "lyricists": c.get("lyricists", default_artists if is_vocal else []),
            "albums": c.get("albums", [s["album"]] if s.get("album") else []),
        }

    def tally(field, only_vocal=False):
        counts, ranks_map = {}, {}
        for rk_s, info in sorted(per_song.items(), key=lambda kv: int(kv[0])):
            if only_vocal and not info["is_vocal"]:
                continue
            for name in info.get(field) or []:
                if not name:
                    continue
                counts[name] = counts.get(name, 0) + 1
                ranks_map.setdefault(name, []).append(int(rk_s))
        ranked = sorted(counts.keys(), key=lambda k: (-counts[k], min(ranks_map[k])))
        return [
            {"name": k, "count": counts[k], "ranks": ranks_map[k], "best_rank": min(ranks_map[k])}
            for k in ranked
        ]

    vocal_n = sum(1 for v in per_song.values() if v["is_vocal"])
    data = {
        "summary": {"total_songs": len(songs), "vocal_songs": vocal_n, "instrumental_songs": len(songs) - vocal_n},
        "per_song": per_song,
        "charts": {
            "vocalists": tally("vocalists", only_vocal=True),
            "composers": tally("composers", only_vocal=False),
            "arrangers": tally("arrangers", only_vocal=False),
            "lyricists": tally("lyricists", only_vocal=True),
            "albums": tally("albums", only_vocal=False),
        },
    }
    write_json(args.output, data)


def find_climax_window(audio, dur_sec: float, sr: int = SR, prefer_region=None):
    import numpy as np
    from scipy import signal

    total_samples = len(audio)
    total_sec = total_samples / float(sr)
    win_samples = int(round(dur_sec * sr))
    if total_samples <= win_samples + int(0.4 * sr):
        clip = audio[:win_samples]
        if len(clip) < win_samples:
            clip = np.vstack([clip, np.zeros((win_samples - len(clip), 2), dtype=np.float32)])
        return clip.copy(), 0.0, round(min(total_sec, dur_sec), 2), round(total_sec, 2)

    mono = audio.mean(axis=1)
    sos = signal.butter(4, [250, 4500], btype="bandpass", fs=sr, output="sos")
    mid = signal.sosfilt(sos, mono)

    hop = int(0.1 * sr)
    n_frames = len(mono) // hop
    rms_full = np.array([math.sqrt(float(np.mean(mono[i * hop : (i + 1) * hop] ** 2)) + 1e-12) for i in range(n_frames)])
    rms_mid = np.array([math.sqrt(float(np.mean(mid[i * hop : (i + 1) * hop] ** 2)) + 1e-12) for i in range(n_frames)])
    diff_pos = np.maximum(0.0, np.diff(rms_full, prepend=rms_full[0]))
    score = 0.45 * (rms_full / (np.max(rms_full) + 1e-8)) + 0.45 * (rms_mid / (np.max(rms_mid) + 1e-8)) + 0.10 * (diff_pos / (np.max(diff_pos) + 1e-8))

    win_frames = max(1, int(round(dur_sec / 0.1)))
    if prefer_region is not None:
        r0, r1 = prefer_region
        min_f = max(0, int(n_frames * r0))
        max_f = min(n_frames - win_frames, int(n_frames * r1) - win_frames)
    elif total_sec > 60.0:
        min_f = int(n_frames * 0.18)
        max_f = max(min_f + 1, int(n_frames * 0.85) - win_frames)
    else:
        min_f = min(8, max(0, n_frames - win_frames - 1))
        max_f = max(min_f + 1, n_frames - win_frames - 8)
    if max_f <= min_f:
        min_f, max_f = 0, max(1, n_frames - win_frames)

    csum = np.concatenate([[0.0], np.cumsum(score)])
    best_f, best_val = min_f, -1.0
    for f in range(min_f, max_f):
        val = csum[f + win_frames] - csum[f] + 0.08 * float(np.mean(score[f : min(f + 8, f + win_frames)])) * win_frames
        if val > best_val:
            best_val, best_f = val, f

    start_sec = round(best_f * 0.1, 2)
    start_samp = min(max(0, int(round(start_sec * sr))), max(0, total_samples - win_samples))
    start_sec = round(start_samp / float(sr), 2)
    clip = audio[start_samp : start_samp + win_samples].copy()
    return clip, start_sec, round(start_sec + dur_sec, 2), round(total_sec, 2)


def extract_fixed_window(audio, start_sec: float, dur_sec: float, sr: int = SR):
    import numpy as np

    total_samples = len(audio)
    total_sec = total_samples / float(sr)
    win_samples = int(round(dur_sec * sr))
    s_sec = max(0.0, min(float(start_sec), max(0.0, total_sec - dur_sec - 0.1)))
    s_samp = int(round(s_sec * sr))
    clip = audio[s_samp : s_samp + win_samples].copy()
    if len(clip) < win_samples:
        clip = np.vstack([clip, np.zeros((win_samples - len(clip), 2), dtype=np.float32)])
    return clip, round(s_sec, 2), round(s_sec + dur_sec, 2), round(total_sec, 2)


def normalize_and_fade(clip, target_rms=0.19, fade_in=0.18, fade_out=0.28, sr=SR):
    import numpy as np

    out = clip.astype(np.float32, copy=True)
    rms = math.sqrt(float(np.mean(out ** 2)) + 1e-12)
    if rms > 1e-6:
        out *= min(target_rms / rms, 5.0)
    peak = float(np.max(np.abs(out)))
    if peak > 0.92:
        out = np.tanh(out * 1.15) / math.tanh(1.15) * 0.92
    n_in = min(int(fade_in * sr), len(out) // 3)
    n_out = min(int(fade_out * sr), len(out) // 3)
    if n_in > 0:
        out[:n_in] *= np.sin(np.linspace(0, math.pi / 2, n_in))[:, None]
    if n_out > 0:
        out[-n_out:] *= np.cos(np.linspace(0, math.pi / 2, n_out))[:, None]
    return out


def compute_fft_frames(master_audio, fps: int, sr: int, n_bins: int):
    import numpy as np

    mono = master_audio.mean(axis=1)
    total_frames = int(math.ceil(len(mono) / float(sr) * fps))
    fft_size = 2048
    window = np.hanning(fft_size).astype(np.float32)
    freqs = np.fft.rfftfreq(fft_size, 1.0 / sr)
    edges = np.geomspace(40.0, 12000.0, n_bins + 1)
    bin_indices = [
        np.where((freqs >= edges[b]) & (freqs < edges[b + 1]))[0]
        for b in range(n_bins)
    ]
    bin_indices = [idx if len(idx) else np.array([int(np.argmin(np.abs(freqs - edges[b])))]) for b, idx in enumerate(bin_indices)]
    bass_idx = np.where((freqs >= 35.0) & (freqs <= 160.0))[0]

    out = np.zeros((total_frames, n_bins + 2), dtype=np.float32)
    prev = np.zeros(n_bins, dtype=np.float32)
    for fi in range(total_frames):
        center = int(fi * sr / fps)
        start = max(0, center - fft_size // 2)
        seg = mono[start : start + fft_size]
        if len(seg) < fft_size:
            seg = np.pad(seg, (0, fft_size - len(seg)))
        spec = np.abs(np.fft.rfft(seg * window)) / (fft_size * 0.25)
        vals = np.array([min(1.0, math.log1p(float(np.mean(spec[idx])) * 14.0) / math.log1p(14.0)) for idx in bin_indices], dtype=np.float32)
        smooth = np.where(vals > prev, 0.68 * vals + 0.32 * prev, 0.32 * vals + 0.68 * prev)
        prev = smooth
        out[fi, :n_bins] = smooth
        out[fi, n_bins] = min(1.0, math.sqrt(float(np.mean(seg ** 2)) + 1e-12) * 3.8)
        out[fi, n_bins + 1] = min(1.0, float(np.mean(spec[bass_idx])) * 4.5)
    return out


def cmd_build_master(args):
    import numpy as np

    with open(args.config, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    with open(args.manifest, "r", encoding="utf-8") as f:
        songs = json.load(f)
    lyrics_map = {}
    if args.lyrics and os.path.exists(args.lyrics):
        with open(args.lyrics, "r", encoding="utf-8") as f:
            lyrics_map = json.load(f)
    stats_data = None
    if args.stats and os.path.exists(args.stats):
        with open(args.stats, "r", encoding="utf-8") as f:
            stats_data = json.load(f)

    fps = int(cfg.get("fps", DEFAULT_FPS))
    fft_bins = int(cfg.get("fft_bins", DEFAULT_FFT_BINS))
    by_rank = {s["rank"]: s for s in songs}
    missing = [s["rank"] for s in songs if not s.get("audio_file") or not os.path.exists(s["audio_file"])]
    if missing:
        print(f"Error: Missing original audio for ranks {missing}. Zero synthesized audio allowed.", file=sys.stderr)
        sys.exit(1)

    audio_cache = {}
    def get_audio(path):
        if path not in audio_cache:
            audio_cache[path] = decode_audio_ffmpeg(path, SR, 2)
        return audio_cache[path]

    tiers_cfg = sorted(cfg.get("tiers") or [], key=lambda x: x["max_rank"])
    def resolve_tier(rank):
        for tc in tiers_cfg:
            if rank <= tc["max_rank"]:
                return tc
        return {"id": "standard", "dwell": 10.5, "label": "PERSONAL CHART", "vert_suffix": ""}

    segments, audio_chunks = [], []
    cur_t = 0.0
    bumpers_cfg = cfg.get("bumpers") or {}
    unified_rank = bumpers_cfg.get("unified_bgm_rank") or songs[-1]["rank"]
    if unified_rank not in by_rank:
        unified_rank = songs[-1]["rank"]

    def add_bumper(kind):
        nonlocal cur_t
        bc = bumpers_cfg.get(kind)
        if not bc:
            return
        dur = float(bc.get("dur", 3.0))
        bgm_rank = bc.get("bgm_rank", unified_rank)
        bgm_song = by_rank.get(bgm_rank, by_rank[unified_rank])
        raw = get_audio(bgm_song["audio_file"])
        clip, cs, ce, _ = extract_fixed_window(raw, float(bc.get("bgm_start", 0.0)), dur)
        clip = normalize_and_fade(clip, target_rms=float(bc.get("rms", 0.17)), fade_in=0.22, fade_out=0.28)
        adur = len(clip) / float(SR)
        segments.append({
            "type": "bumper", "kind": kind,
            "title": bc.get("title", kind.upper()), "subtitle": bc.get("subtitle", ""),
            "bgm_rank": bgm_song["rank"], "bgm_title": bgm_song.get("orig_title") or bgm_song["title"],
            "bgm_clip_start": cs, "bgm_clip_end": ce,
            "start": round(cur_t, 4), "end": round(cur_t + adur, 4), "duration": round(adur, 4),
        })
        audio_chunks.append(clip)
        cur_t += adur

    top_stories = cfg.get("top_stories") or {}
    def add_song(rank):
        nonlocal cur_t
        s = by_rank[rank]
        tc = resolve_tier(rank)
        tier = tc["id"]
        story = top_stories.get(str(rank)) or {}
        intro_dur = float(story.get("intro_dur", 0.0))
        post_dur = float(story.get("post_dur", tc.get("dwell", 10.5))) if intro_dur > 0 else float(tc.get("dwell", 10.5))
        dur = intro_dur + post_dur

        raw = get_audio(s["audio_file"])
        raw_dur = len(raw) / float(SR)
        chorus_drop = story.get("chorus_drop_sec") or s.get("chorus_sec")
        if intro_dur > 0 and chorus_drop is not None and raw_dur > 45.0:
            clip, cs, ce, src_d = extract_fixed_window(raw, max(0.0, float(chorus_drop) - intro_dur), dur)
            reason = "choreographed_chorus_drop"
            evidence = f"前置 {intro_dur:.0f}s 剧情动画铺垫，卡点 {float(chorus_drop):.1f}s 切封面直入 {post_dur:.0f}s 副歌"
        elif intro_dur > 0:
            _, peak_s, _, _ = find_climax_window(raw, post_dur, prefer_region=(0.20, 0.85))
            clip, cs, ce, src_d = extract_fixed_window(raw, max(0.0, peak_s - intro_dur), dur)
            reason = "choreographed_dsp_drop"
            evidence = f"前置 {intro_dur:.0f}s 剧情动画铺垫，卡点 {peak_s:.1f}s 切封面直入 {post_dur:.0f}s 高潮"
        elif chorus_drop is not None and raw_dur > 45.0:
            clip, cs, ce, src_d = extract_fixed_window(raw, float(chorus_drop), dur)
            reason = "curated_chorus"
            evidence = s.get("climax_evidence") or f"指定副歌高潮起点 {float(chorus_drop):.1f}s"
        else:
            clip, cs, ce, src_d = find_climax_window(raw, dur)
            reason = "dsp_climax"
            evidence = "声学人声频段能量高潮自动定位"

        clip = normalize_and_fade(clip, target_rms=0.195, fade_in=0.18, fade_out=0.28)
        is_vocal = True
        if stats_data and str(rank) in (stats_data.get("per_song") or {}):
            is_vocal = bool(stats_data["per_song"][str(rank)].get("is_vocal", True))

        clip_lyrics = []
        if is_vocal and raw_dur > 45.0:
            all_lines = (lyrics_map.get(str(rank)) or {}).get("lines") or []
            in_idx = [i for i, l in enumerate(all_lines) if (cs - 2.5) <= l["t"] <= (ce + 1.0)]
            if in_idx:
                clip_lyrics = all_lines[max(0, in_idx[0] - 1) : min(len(all_lines), in_idx[-1] + 2)]

        adur = len(clip) / float(SR)
        segments.append({
            "type": "song", "rank": rank, "tier": tier,
            "tier_label": tc.get("label", ""), "vert_suffix": tc.get("vert_suffix", ""),
            "intro_dur": intro_dur, "post_dur": post_dur,
            "story": story if intro_dur > 0 else None,
            "is_vocal": is_vocal, "clip_lyrics": clip_lyrics,
            "title": s["title"], "orig_title": s.get("orig_title") or s["title"],
            "artist": s.get("artist", ""), "album": s.get("album", ""),
            "duration_str": s.get("duration_str") or fmt_dur(s.get("duration_sec") or int(src_d)),
            "cover_file": s.get("cover_file") or f"rank_{rank:02d}.jpg",
            "palette": s.get("palette") or {},
            "audio_status": s.get("audio_status", "original_full"),
            "audio_source": s.get("audio_source", "original"),
            "clip_start_in_source": cs, "clip_end_in_source": ce, "source_duration": src_d,
            "climax_reason": reason, "climax_evidence": evidence,
            "start": round(cur_t, 4), "end": round(cur_t + adur, 4), "duration": round(adur, 4),
        })
        audio_chunks.append(clip)
        cur_t += adur

    # Build ordered ranking sequence with tier bumpers
    ranks_ordered = sorted(by_rank.keys(), reverse=(cfg.get("order", "desc") == "desc"))
    add_bumper("intro")
    prev_tier = None
    for idx, r in enumerate(ranks_ordered):
        cur_tier = resolve_tier(r)["id"]
        if cfg.get("order", "desc") == "desc" and prev_tier is not None and cur_tier != prev_tier and cur_tier in ("top10", "top5", "top3", "no1"):
            add_bumper(cur_tier)
        add_song(r)
        prev_tier = cur_tier
    add_bumper("outro")

    # End-of-video multi-chart statistics pages (each uses a distinct song by its #1 winner!)
    used_stats_bgm = set()
    stats_pages_cfg = cfg.get("stats_pages") or []
    if stats_data and stats_pages_cfg:
        valid_pages = [sp for sp in stats_pages_cfg if (stats_data.get("charts") or {}).get(sp["chart_key"])]
        total_pages = len(valid_pages)
        for p_idx, sp in enumerate(valid_pages, 1):
            ckey = sp["chart_key"]
            chart = stats_data["charts"][ckey]
            champ = chart[0]
            bgm_rank = sp.get("bgm_rank")
            if not bgm_rank:
                for cand_r in champ["ranks"]:
                    if cand_r not in used_stats_bgm:
                        bgm_rank = cand_r
                        break
                if not bgm_rank:
                    bgm_rank = champ["ranks"][0]
            used_stats_bgm.add(bgm_rank)
            bgm_song = by_rank[bgm_rank]
            sdur = float(sp.get("dur", 10.5))
            raw = get_audio(bgm_song["audio_file"])
            clip, cs, ce, _ = find_climax_window(raw, sdur, prefer_region=(0.25, 0.78))
            clip = normalize_and_fade(clip, target_rms=0.185, fade_in=0.35, fade_out=0.55)
            adur = len(clip) / float(SR)

            denom = stats_data["summary"]["vocal_songs"] if ckey in ("vocalists", "lyricists") else stats_data["summary"]["total_songs"]
            denom = max(1, denom)

            display_items, singles = [], []
            for entry in chart:
                if (entry["count"] >= 2 or len(display_items) < 5) and len(display_items) < 7:
                    if entry["count"] == 1 and len(display_items) >= 4:
                        singles.append(entry)
                    else:
                        sample = " / ".join((by_rank[r].get("orig_title") or by_rank[r]["title"]).split(" (")[0] for r in entry["ranks"][:2])
                        display_items.append({
                            "name": entry["name"], "count": entry["count"],
                            "count_label": f"{entry['count']} 首", "sample_note": f"代表：{sample}",
                        })
                else:
                    singles.append(entry)
            if singles:
                min_c, max_c = min(e["count"] for e in singles), max(e["count"] for e in singles)
                unit = "张专辑" if ckey == "albums" else "位"
                preview_n = " / ".join(e["name"] for e in singles[:2])
                display_items.append({
                    "name": f"{preview_n} 等 {len(singles)} {unit}" if len(singles) > 2 else preview_n,
                    "count": min_c,
                    "count_label": f"各 {min_c} 首" if min_c == max_c else f"{min_c}–{max_c} 首",
                    "sample_note": f"共 {len(singles)} {unit}上榜",
                })

            distinct_ranks, seen_alb = [], set()
            for r in champ["ranks"]:
                alb = by_rank[r].get("album") or str(r)
                if alb not in seen_alb:
                    seen_alb.add(alb)
                    distinct_ranks.append(r)
                if len(distinct_ranks) == 4:
                    break
            for r in champ["ranks"]:
                if len(distinct_ranks) >= 4:
                    break
                if r not in distinct_ranks:
                    distinct_ranks.append(r)

            segments.append({
                "type": "stats", "kind": sp["kind"], "page_index": p_idx, "total_pages": total_pages,
                "title": sp["title"], "subtitle": sp.get("subtitle", ""),
                "bgm_rank": bgm_rank, "bgm_title": bgm_song.get("orig_title") or bgm_song["title"],
                "bgm_clip_start": cs, "bgm_clip_end": ce,
                "champion_badge": sp.get("champion_badge", "NO.1 CHAMPION"),
                "champion": {
                    "name": champ["name"], "sub_note": sp.get("sub_note", ""),
                    "count": champ["count"], "share_pct": round(champ["count"] / denom * 100.0, 1),
                    "best_rank": champ["best_rank"], "cover_ranks": distinct_ranks,
                },
                "items": display_items, "footnote": sp.get("footnote", ""),
                "start": round(cur_t, 4), "end": round(cur_t + adur, 4), "duration": round(adur, 4),
            })
            audio_chunks.append(clip)
            cur_t += adur

    os.makedirs(args.out_dir, exist_ok=True)
    master = np.vstack(audio_chunks)
    wav_path = os.path.join(args.out_dir, "master_audio.wav")
    pcm = (np.clip(master, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    fft_data = compute_fft_frames(master, fps, SR, fft_bins)
    fft_path = os.path.join(args.out_dir, "fft_frames.bin")
    fft_data.tofile(fft_path)

    timeline = {
        "brand_name": cfg.get("brand_name", "Music Ranking"),
        "video_title": cfg.get("video_title", "Music TOP Ranking"),
        "intro_eyebrow": cfg.get("intro_eyebrow", "PERSONAL MUSIC RANKING AWARDS"),
        "intro_subtitle": cfg.get("intro_subtitle", ""),
        "order": cfg.get("order", "desc"),
        "total_songs": len(songs),
        "fps": fps, "width": int(cfg.get("width", 1920)), "height": int(cfg.get("height", 1080)),
        "total_duration": round(len(master) / float(SR), 4),
        "total_frames": int(fft_data.shape[0]),
        "fft_bins": fft_bins,
        "segments": segments,
        "all_songs": [
            {
                "rank": s["rank"], "orig_title": s.get("orig_title") or s["title"], "title": s["title"],
                "artist": s.get("artist", ""), "album": s.get("album", ""),
                "duration_str": s.get("duration_str", ""),
                "cover_file": s.get("cover_file") or f"rank_{s['rank']:02d}.jpg",
                "palette": s.get("palette") or {}, "tier": resolve_tier(s["rank"])["id"],
            }
            for s in sorted(songs, key=lambda x: x["rank"])
        ],
    }
    tl_path = os.path.join(args.out_dir, "timeline.json")
    write_json(tl_path, timeline)
    print(f"Master ready: {len(master)/SR:.2f}s ({fft_data.shape[0]} frames @ {fps}fps) -> {wav_path}")


def cmd_generate_doc(args):
    with open(args.timeline, "r", encoding="utf-8") as f:
        tl = json.load(f)
    size_mb = os.path.getsize(args.video) / (1024 * 1024) if (args.video and os.path.exists(args.video)) else 0.0

    songs = [seg for seg in tl["segments"] if seg["type"] == "song"]
    bumpers = [seg for seg in tl["segments"] if seg["type"] == "bumper"]
    stats_segs = [seg for seg in tl["segments"] if seg["type"] == "stats"]
    brand = tl.get("brand_name") or tl.get("video_title") or "Music Ranking"

    lines = [
        f"# {brand} · TOP {tl.get('total_songs', len(songs))} 排名视频制作说明与时间轴",
        "",
        "## 一、成品规格",
        f"- **成品视频**：`{os.path.basename(args.video) if args.video else 'output.mp4'}`（`{size_mb:.2f} MB`）",
        f"- **画面规格**：`{tl['width']} × {tl['height']}` · `{tl['fps']} fps` · H.264 + AAC 256 kbps 立体声",
        f"- **视频总时长**：`{fmt_mmss(tl['total_duration'])}`（共 `{tl['total_frames']}` 帧）",
        f"- **音频原则**：100% 原曲音频，零合成音 / 零合成音效",
        "",
        "## 二、过场配乐与片尾统计榜明细",
        "",
        "### 1. 开场、段位转场与片尾配乐",
    ]
    for b in bumpers:
        lines.append(f"- `{fmt_mmss(b['start'])} – {fmt_mmss(b['end'])}` **{b['title']}** — 原曲：`#{b['bgm_rank']:02d} {b['bgm_title']}`（`{fmt_mmss(b['bgm_clip_start'])}–{fmt_mmss(b['bgm_clip_end'])}`）")
    if stats_segs:
        lines.extend(["", f"### 2. 片尾统计榜单（共 {len(stats_segs)} 页）"])
        for st in stats_segs:
            c = st["champion"]
            lines.append(f"- `{fmt_mmss(st['start'])} – {fmt_mmss(st['end'])}` **({st['page_index']}/{st['total_pages']}) {st['title']}** — 榜首 `{c['name']}`（{c['count']} 首，{c['share_pct']}%）· 背景原曲 `#{st['bgm_rank']:02d} {st['bgm_title']}`")

    lines.extend([
        "",
        "## 三、全曲目时间轴与高潮片段明细",
        "",
        "| 名次 | 段位 | 类型 | 曲名 | 歌手 | 视频内时间 | 停留 | 原曲截取起止 | 定位依据 |",
        "| :---: | --- | :---: | --- | --- | :---: | :---: | :---: | --- |",
    ])
    for s in songs:
        rk = f"**#{s['rank']:02d}**" if s["rank"] <= 10 else f"#{s['rank']:02d}"
        kind_s = "人声(滚动歌词)" if s.get("is_vocal") else "纯音乐"
        dur_lbl = f"{s['intro_dur']:.0f}+{s['post_dur']:.0f}s" if s.get("intro_dur") else f"{s['duration']:.1f}s"
        ev = (s.get("climax_evidence") or "").replace("|", "\\|")
        lines.append(
            f"| {rk} | {s['tier']} | {kind_s} | {s['orig_title'].replace('|', '/')} | {s['artist'].replace('|', '/')} "
            f"| `{fmt_mmss(s['start'])}–{fmt_mmss(s['end'])}` | {dur_lbl} | `{fmt_mmss(s['clip_start_in_source'])}–{fmt_mmss(s['clip_end_in_source'])}` | {ev} |"
        )

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Success! Wrote timeline doc to: {args.output}")


def main():
    parser = argparse.ArgumentParser(description="Universal Music Ranking Video CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Parse TXT/CSV/JSON song list into normalized songs.json + config.json")
    p_init.add_argument("--input", required=True, help="Input song list (.txt, .md, .csv, or .json)")
    p_init.add_argument("--output", required=True, help="Output songs.json path")
    p_init.add_argument("--config-out", help="Optional output config.json path")
    p_init.add_argument("--title", default="Music TOP Ranking", help="Video main title")
    p_init.add_argument("--brand", default="", help="Channel / personal brand signature")
    p_init.add_argument("--order", choices=["desc", "asc"], default="desc", help="Countdown (desc) or ascending (asc)")

    p_meta = sub.add_parser("fetch-meta", help="Fill missing metadata, download HD covers & extract color palettes")
    p_meta.add_argument("--songs", required=True, help="Input songs.json")
    p_meta.add_argument("--covers-dir", required=True, help="Directory to save rank_XX.jpg covers")
    p_meta.add_argument("--output", required=True, help="Output enriched meta.json")
    p_meta.add_argument("--limit", type=int, required=True, help="Maximum number of songs to process")
    p_meta.add_argument("--country", default="jp", help="iTunes store country code (default: jp)")

    p_aud = sub.add_parser("fetch-audio", help="Acquire 100% original audio via multi-source fallback")
    p_aud.add_argument("--songs", required=True, help="Input meta.json / songs.json")
    p_aud.add_argument("--audio-dir", required=True, help="Directory to save downloaded original audio")
    p_aud.add_argument("--output", required=True, help="Output audio_manifest.json")
    p_aud.add_argument("--limit", type=int, required=True, help="Maximum number of songs to process")
    p_aud.add_argument("--allow-preview-fallback", action="store_true", help="Allow 30s official preview if full audio unavailable")
    p_aud.add_argument("--overwrite", action="store_true", help="Re-download existing files")

    p_qa = sub.add_parser("audit-audio", help="Run DSP stereo, harshness & duration quality audit on all tracks")
    p_qa.add_argument("--manifest", required=True, help="Input audio_manifest.json")
    p_qa.add_argument("--output", required=True, help="Output audit_report.json")

    p_lyr = sub.add_parser("fetch-lyrics", help="Fetch synced LRC lyrics with bilingual translation slots")
    p_lyr.add_argument("--manifest", required=True, help="Input audio_manifest.json")
    p_lyr.add_argument("--output", required=True, help="Output lyrics.json")
    p_lyr.add_argument("--limit", type=int, required=True, help="Maximum number of songs to process")

    p_st = sub.add_parser("build-stats", help="Aggregate vocalists, composers, arrangers, lyricists & albums stats")
    p_st.add_argument("--manifest", required=True, help="Input audio_manifest.json")
    p_st.add_argument("--credits", help="Optional curated credits.json")
    p_st.add_argument("--output", required=True, help="Output stats.json")

    p_mst = sub.add_parser("build-master", help="Assemble 100% original master WAV, FFT binary & timeline.json")
    p_mst.add_argument("--config", required=True, help="Input config.json")
    p_mst.add_argument("--manifest", required=True, help="Input audio_manifest.json")
    p_mst.add_argument("--lyrics", help="Optional lyrics.json")
    p_mst.add_argument("--stats", help="Optional stats.json")
    p_mst.add_argument("--out-dir", required=True, help="Output assets directory for master_audio.wav, fft_frames.bin, timeline.json")

    p_doc = sub.add_parser("generate-doc", help="Generate final Markdown timeline & attribution documentation")
    p_doc.add_argument("--timeline", required=True, help="Input timeline.json")
    p_doc.add_argument("--video", help="Final rendered MP4 path (for size metadata)")
    p_doc.add_argument("--output", required=True, help="Output Markdown path")

    args = parser.parse_args()
    dispatch = {
        "init": cmd_init,
        "fetch-meta": cmd_fetch_meta,
        "fetch-audio": cmd_fetch_audio,
        "audit-audio": cmd_audit_audio,
        "fetch-lyrics": cmd_fetch_lyrics,
        "build-stats": cmd_build_stats,
        "build-master": cmd_build_master,
        "generate-doc": cmd_generate_doc,
    }
    try:
        dispatch[args.command](args)
    except RateLimitError as e:
        print(f"RATE LIMIT ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR [{args.command}]: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
