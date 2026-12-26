<div align="center">

# 🎵 Music Ranking Video Skill (`music-ranking-video`)

**简体中文** | [English](./README.en.md)

一个用于 **Antigravity / AI Agent** 的通用技能套件，可将**任意歌曲排行榜单**（年度歌单、TOP 10/20/30/50/100 盘点、动画/游戏 OST 排行、歌手专题榜、曲风周榜）全自动制作成 **1080p 30fps 广播级排名倒数视频**。

</div>

---

## ✨ 核心特性

- **极简到完整的任意输入**：支持最简单的 `排名 + 歌名` 纯文本列表，也支持 QQ 音乐 / 网易云 / Spotify 导出的完整元数据 CSV 或 JSON。
- **100% 全原曲，零合成音**：
  - 多源原曲自动获取瀑布流（`YouTube → Bilibili → SoundCloud → 官方试听`），自动过滤翻唱、MIDI 钢琴谱、卡拉 OK 与左右分轨对比等误配音源。
  - **强制 DSP 音质与版本体检（`audit-audio`）**：自动检测左右声道电平差、相位相关性（揪出左右分轨对比版）、频谱质心与 `>4kHz` 刺耳度（揪出刺耳 MIDI 钢琴谱），支持与官方试听包络互相关校验版本一致性及 MV 前奏偏移。
- **副歌高潮精准卡点 + 实时双语滚动歌词**：结合 LRC 歌词、热播峰值与声学人声频段自动定位副歌；外语曲目支持原文 + 中文精译同步滚动，纯音乐自动切换优雅的 `♪ 純音楽 · INSTRUMENTAL` 提示。
- **日系音乐大赏开放舞台渲染引擎（HTML5 Canvas 2D）**：
  - 彻底摒弃生硬的后台卡片风格，采用全屏高饱和封面极光舞台、多层反向旋转星轨天文仪（Astrolabe）、右侧竖排纵书署名（支持横排英文 ID + 竖排汉字）、宽银幕拉丝光斑、十字星芒粒子与 48 频段真实 FFT 流体镜像频谱。
  - **统一过场纯音乐**：开场与各段位转场（进入 TOP 10 / TOP 5 / TOP 3 / NO.1）可统一使用同一首纯音乐原曲的递进乐段。
  - **Top-N 专属多幕剧情动画 + 浮层名句**：内置 6 套可扩展剧情动画预设（含通用极光预设），支持在画面空域浮现游戏台词、背景导语或 MV 歌词意象，且**自动前置铺垫时长，使切入封面瞬间精准卡在副歌爆发点**。
  - **三种差异化 CD 封面入场特效**：
    - `drop_slam`：Z 轴高空砸屏 + 强烈震屏 + 棱镜冲击波与星芒迸射；
    - `holo_flip_3d`：3D 金属黑胶卡面翻转 1.5 圈 + 星轨菱形几何锁阵 + 双重冲击波；
    - `golden_curtain_crown`：双开丝绒金幕拉开 + 英雄封面升起砸屏 + 皇冠空降加冕 + 太阳耀斑与虹彩肥皂泡爆发。
  - **片尾多维度统计颁奖页**：默认支持歌手榜（排除纯音乐）、作曲榜、编曲榜、作词榜（排除纯音乐）、专辑榜（榜首自动切换单张旋转黑胶大封面展示），每一页均配对应榜首的一首独立代表原曲。
- **预览抽检门禁 + 多进程 GPU 硬件渲染**：全片出片前自动执行 `--preview` 抽取关键帧 PNG 视觉核验；正式渲染通过 Playwright + FFmpeg 多 Worker 并发直喂编码（自动启用 NVIDIA `h264_nvenc`，无独显自动回退 `libx264`），完成后自动替换旧成品、清理临时分块并生成完整 Markdown 时间轴文档。

---

## 📦 安装方式

### 方式一：安装为 Antigravity 全局 Skill（推荐，所有项目通用）
```bash
git clone https://github.com/YHYShiroha/music-ranking-video-skill.git ~/.gemini/config/skills/music-ranking-video
```

### 方式二：安装到单个工作区
```bash
git clone https://github.com/YHYShiroha/music-ranking-video-skill.git .agents/skills/music-ranking-video
```

---

## 🛠️ 环境依赖

- [uv](https://docs.astral.sh/uv/)（用于免配置执行 Python CLI，自动按需拉取 `numpy` / `scipy` / `pillow`）
- `ffmpeg` 与 `ffprobe`（已加入系统 `PATH`）
- `yt-dlp`（已加入系统 `PATH`）
- Node.js + `playwright-core` + 本机 Chrome / Chromium

---

## 🚀 快速使用

安装完成后，只需在对话中给 AI 提供一份包含**排名与歌名**的文本列表或歌单 CSV，例如：

> “请使用 `music-ranking-video` 这个 skill，把这份歌单做成一个「我的动画神曲 TOP 20」1080p 排名视频，前 3 名要加长剧情动画和名台词浮层，片尾加上歌手、作曲、作词和专辑统计榜。”

也可直接通过内置 CLI 独立运行各阶段：

```bash
# 1. 解析任意 TXT/CSV/JSON 榜单并生成默认配置
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py init \
  --input songs.csv --output project/songs.json --config-out project/config.json \
  --title "2026 年度歌单 TOP 50" --brand "我的年度歌单" --order desc

# 2. 补全元数据、下载高清封面并提取调色板
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py fetch-meta \
  --songs project/songs.json --covers-dir project/assets/covers --output project/assets/meta.json --limit 50

# 3. 多源获取 100% 原曲 + DSP 音质体检 + 同步歌词 + 统计榜 + 母带/FFT 合成
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py fetch-audio --songs project/assets/meta.json --audio-dir project/assets/audio_raw --output project/assets/audio_manifest.json --limit 50
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py audit-audio --manifest project/assets/audio_manifest.json --output project/assets/audit_report.json
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py fetch-lyrics --manifest project/assets/audio_manifest.json --output project/assets/lyrics.json --limit 50
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py build-stats --manifest project/assets/audio_manifest.json --output project/assets/stats.json
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py build-master --config project/config.json --manifest project/assets/audio_manifest.json --lyrics project/assets/lyrics.json --stats project/assets/stats.json --out-dir project/assets

# 4. 关键帧视觉抽检 -> 多进程 GPU 渲染成片 -> 生成时间轴说明文档
node scripts/render_video.js --project project --scene templates/scene.html --preview
node scripts/render_video.js --project project --scene templates/scene.html --workers 6 --encoder auto
uv run --with numpy --with scipy --with pillow scripts/ranking_cli.py generate-doc --timeline project/assets/timeline.json --video project/music_ranking_video.mp4 --output project/制作说明与曲目时间轴.md
```

---

## 📁 目录结构

```text
music-ranking-video/
├── SKILL.md                                  # Agent 技能核心执行手册与门禁规范
├── README.md                                 # 简体中文项目说明（默认首页）
├── README.en.md                              # English README
├── scripts/
│   ├── ranking_cli.py                        # 统一多子命令 CLI（含跨进程限流与 DSP 体检）
│   └── render_video.js                       # Playwright + FFmpeg 多进程 GPU/CPU 并发渲染器
├── templates/
│   ├── config.example.json                   # 全功能 JSON 配置示例
│   └── scene.html                            # 数据驱动 1080p Canvas 2D 开放舞台引擎
└── references/
    ├── audio_sourcing_and_qa.md              # 多源原曲获取、DSP 质检与歌词对齐参考手册
    └── visual_design_and_storyboarding.md    # 广播级视觉美学、剧情预设与 CD 入场设计指南
```

---

## 📄 License

MIT
