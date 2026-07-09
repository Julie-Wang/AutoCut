# AutoCut

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/)
[![Node.js 18+](https://img.shields.io/badge/node-18+-green.svg)](https://nodejs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

> **中文**：面向 AI 内容创作者的**自动化短视频构建 Agent**。AutoCut 将演讲稿、幻灯片、视频片段等原始素材，通过 AI 语音（TTS）、HTML 动画模板、FFmpeg 后期合成，自动输出可直接发布的短视频成品。
>
> **English**: An **automated short-video builder Agent for AI content creators**. AutoCut turns scripts, slides, and raw clips into publish-ready short videos via AI voiceover (TTS), HTML animation templates, and FFmpeg post-processing.

---

## 🎯 AI Agent Positioning / AI Agent 定位

AutoCut 是一个**多模态内容生产 Agent**：

- **输入**：演讲稿 Markdown、HTML 幻灯片、原始视频片段、BGM
- **大脑**：规则引擎 + 配置编排（未来可接入 LLM 自动分镜/剪辑）
- **手脚**：Python 音频生成与合成 + Node.js HyperFrames 动画渲染 + FFmpeg 后期
- **输出**：带字幕、Logo、BGM 的成品短视频

适合用于 AI 课程、技术分享、产品 demo、知识类短视频的批量生产。

---

## ✨ Features / 核心特性

| Feature / 功能 | Description / 说明 |
|---|---|
| 📝 **Script → Video** / 文稿转视频 | Markdown 演讲稿 + HTML 幻灯片 → 完整分期视频。 |
| 🎞️ **Clip → Final** / 片段精修 | 原始视频片段 + 字幕修正 + Logo + BGM → 成品。 |
| 🗣️ **AI TTS Voiceover** / AI 语音配音 | 集成微软 Edge TTS，自动生成自然语音旁白。 |
| 🎨 **HTML Animation Templates** / HTML 动画模板 | HyperFrames Node 线支持 HTML/CSS 动画合成。 |
| ✂️ **Post-Processing Effects** / 后期效果 | 裁剪、延展、字幕修正、Logo 叠加、BGM 混音、音量包络。 |
| ⚙️ **Single Config Source** / 单一配置 | 所有管线共享一份 `config.yaml`。 |

---

## 🏗️ Architecture / 架构

```
Input Assets
├── Markdown script / Markdown 演讲稿
├── HTML slides   / HTML 幻灯片
├── Video clips   / 视频片段
└── BGM / Logo    / 背景音乐、Logo
       │
       ▼
┌──────────────────────────────────────────┐
│  AutoCut Agent Pipeline                  │
│  ├── Python line: TTS + slide capture    │
│  ├── Node line: HyperFrames animation    │
│  └── FFmpeg: assemble + post-process     │
└──────────────────────────────────────────┘
       │
       ▼
   output/final_video.mp4
```

```
AutoCut/
├── run.py                  # Unified CLI entry / 统一 CLI 入口
├── config.yaml             # Single source of config / 单一配置源
├── builder/                # Python build engine
│   ├── main.py             # CLI dispatcher + pipeline logic
│   ├── assemble.py         # Slides + audio → video
│   ├── postprocess.py      # Clip post-processing
│   ├── audio/              # TTS audio providers
│   └── slides/             # Slide screenshot capture
├── hyperframes/            # HyperFrames animation engine (Node line)
│   ├── build.cjs           # Clip assembly + subtitle + logo + BGM
│   ├── generate.cjs        # Template generation
│   ├── render.cjs          # Animation rendering
│   └── compositions/       # HTML animation templates
├── scripts/                # Sample scripts / 演讲稿示例
├── shared/                 # Fonts & logos / 字体与 Logo
├── videos/                 # Raw video assets (not tracked) / 视频素材（不入库）
└── output/                 # Final outputs / 成品输出
```

---

## 🚀 Quick Start / 快速开始

### 1. Environment / 环境要求

- Python 3.10+
- Node.js 18+
- FFmpeg（默认路径 `D:/ffmpeg/bin/`，可在 `config.yaml` 中修改）
- Chrome（仅 Python 线，用于幻灯片截图）

```bash
pip install pyyaml edge-tts
cd hyperframes && npm install
```

### 2. Prepare Assets / 放入素材

```
videos/
  我的视频/
    clips/
      clip1.mp4
      clip2.mp4
    bgm.mp3
```

Directory names support date prefix: `20260601 我的视频/` will automatically match `我的视频` in config.

目录名支持日期前缀：`20260601 我的视频/` 会自动匹配配置中的 `我的视频`。

### 3. Edit Config / 编辑配置

Add your video config under `assembly` (Python line) or `node_assembly` (Node line) in `config.yaml`.

在 `config.yaml` 的 `assembly` 段（Python 线）或 `node_assembly` 段（Node 线）添加视频配置。

### 4. Build / 构建

```bash
# List all buildable videos / 查看所有可构建视频
python run.py list

# Sync assets (first time or after asset changes) / 同步素材
python run.py sync

# Node line build / Node 线构建
python run.py build 我的视频 --backend node

# Python line assemble / Python 线片段合成
python run.py assemble

# Python line full pipeline (script → video) / Python 线全流程
python run.py pipeline
```

`build` automatically syncs assets, so manual `sync` is usually unnecessary.

`build` 命令会自动同步素材，通常无需手动运行 `sync`。

---

## ⚙️ Configuration Example / 配置示例

### Python Line / Python 线

```yaml
assembly:
  - id: 视频名
    clips:
      - source: videos/视频名/clips/clip1.mp4
        trim: [0.5, null]       # Optional trim / 可选裁剪
    corrections:                # Subtitle corrections / 字幕修正
      - time: [6.5, 9.5]
        text: "字幕内容"
        y: 890
    logo:
      source: shared/logo/logo.png
      timing: [28, 30]
    bgm: videos/视频名/bgm.mp3
    output: 视频名.mp4
```

### Node Line / Node 线

```yaml
node_assembly:
  defaults:
    font: "assets/NotoSansSC-Bold.otf"
    fontSize: 36
  videos:
    - id: 视频名
      clips: ["assets/视频名/clips/clip1.mp4"]
      bgm: "assets/视频名/bgm.mp3"
      corrections:
        - { time: [2, 9], text: "字幕", textY: 1030, textOnly: true }
      output: "视频名.mp4"
```

Running `python run.py sync` automatically generates `hyperframes/build-config.json` from `node_assembly`.

运行 `python run.py sync` 时，`node_assembly` 段会自动生成 `hyperframes/build-config.json`，无需手动维护。

---

## 🧰 CLI Reference / CLI 参考

| Command / 命令 | Description / 说明 |
|---|---|
| `python run.py list` | List all buildable videos / 列出所有可构建视频 |
| `python run.py sync` | Sync assets + generate build-config / 同步素材并生成配置 |
| `python run.py build <name> --backend node` | Node line build / Node 线构建 |
| `python run.py build <name>` | Auto-detect backend / 自动判断类型构建 |
| `python run.py assemble` | Python line clip → final / Python 线片段合成 |
| `python run.py pipeline` | Python line full pipeline / Python 线全流程 |
| `python run.py --step N` | Run only step N / 只执行第 N 步 |

---

## 🛠️ Tech Stack / 技术栈

- **Python 3.10+** — audio generation, slide capture, assembly orchestration
- **Node.js 18+** — HyperFrames animation rendering
- **FFmpeg** — video encoding and post-processing
- **Chrome / Puppeteer** — HTML slide screenshot
- **Edge TTS** — AI voiceover

---

## 🤝 Contributing / 贡献

欢迎提交 Issue 和 PR。

Issues and PRs are welcome.

---

## 📄 License / 许可证

This project is licensed under the [MIT License](./LICENSE).

本项目采用 [MIT 许可证](./LICENSE)。
