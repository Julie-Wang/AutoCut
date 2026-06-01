# 小拇指视频构建工具

汽车短视频自动化生产工具。支持两条构建管线：

| 管线 | 输入 | 输出 | 适用场景 |
|------|------|------|----------|
| **Python 线** | 演讲稿 + 幻灯片 | 分期视频（文稿→视频） | AI 视频分享类 |
| **Node 线** | 视频片段 + 字幕配置 | 精修成品（片段→成品） | 短视频发布类 |

两条管线共享一份 `config.yaml` 配置，素材自动同步，统一 CLI 入口。

## 目录结构

```
Video_editing/
├── run.py                  # 统一 CLI 入口
├── config.yaml             # 单一配置源
├── builder/                # Python 构建引擎
│   ├── main.py             #   CLI 分发 + pipeline 逻辑
│   ├── config.py           #   YAML 配置加载
│   ├── assemble.py         #   幻灯片+音频 → 视频
│   ├── postprocess.py      #   片段后期处理（裁剪/字幕/logo/BGM）
│   ├── audio/              #   TTS 音频生成
│   └── slides/             #   幻灯片截图
├── hyperframes/            # HyperFrames 合成引擎（Node 线）
│   ├── build.cjs           #   片段拼接 + 字幕修正 + logo + BGM
│   ├── package.json
│   └── compositions/       #   HTML 动画模板
├── scripts/
│   ├── sync_assets.py      #   素材同步脚本（junction/hardlink）
│   └── *.md                #   演讲稿示例
├── shared/
│   ├── font/               #   字体文件
│   └── logo/               #   品牌 logo
├── videos/                 #   视频素材（不入库，自行放置）
│   ├── 视频名/
│   │   ├── clips/          #     源片段 .mp4
│   │   └── bgm.mp3         #     背景音乐
│   └── ...
└── legacy/                 #   旧版本代码（参考用）
```

## 环境要求

- Python 3.10+
- Node.js 18+
- FFmpeg（`D:/ffmpeg/bin/` 或自行修改 `config.yaml` 中的路径）
- Chrome（仅 Python 线，用于幻灯片截图）

```bash
pip install pyyaml edge-tts
cd hyperframes && npm install
```

## 快速开始

### 1. 放入素材

```
videos/
  我的视频/
    clips/
      clip1.mp4
      clip2.mp4
    bgm.mp3
```

目录名支持日期前缀：`20260601 我的视频/` 会自动匹配配置中的 `我的视频`。

### 2. 编辑配置

在 `config.yaml` 的 `node_assembly` 段中添加视频配置（Node 线），或在 `assembly` 段中添加（Python 线）。

### 3. 构建

```bash
# 查看所有可构建视频
python run.py list

# 手动同步素材（首次或素材变更后）
python run.py sync

# Node 线构建
python run.py build 我的视频 --backend node

# Python 线 assemble
python run.py assemble

# Python 线全流程（文稿→视频）
python run.py pipeline
```

`build` 命令会自动同步素材，无需手动运行 `sync`。

## 配置说明

`config.yaml` 是唯一的配置文件，分为两大部分：

### `assembly` — Python 线后期合成

```yaml
assembly:
  - id: 视频名
    clips:
      - source: videos/视频名/clips/clip1.mp4
        trim: [0.5, null]       # 可选：裁剪
    corrections:                # 字幕修正
      - time: [6.5, 9.5]
        text: "字幕内容"
        y: 890
    logo:
      source: shared/logo/logo.png
      timing: [28, 30]
    bgm: videos/视频名/bgm.mp3
    output: 视频名.mp4
```

### `node_assembly` — Node 线后期合成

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

运行 `python run.py sync` 时，`node_assembly` 段会自动生成 `hyperframes/build-config.json`，无需手动维护。

## CLI 参考

| 命令 | 说明 |
|------|------|
| `run.py build <name> --backend node` | Node 线构建（自动同步素材） |
| `run.py build <name>` | 自动判断类型构建 |
| `run.py sync` | 同步素材 + 生成 build-config.json |
| `run.py list` | 列出所有可构建视频 |
| `run.py assemble` | Python 线片段→成品 |
| `run.py pipeline` | Python 线文稿→视频全流程 |
| `run.py --step N` | 只执行第 N 步（1=解析 2=音频 3=截图 4=组装） |
