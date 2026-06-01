# -*- coding: utf-8 -*-
"""配置加载 — 从 config.yaml 读取所有参数"""
import yaml
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Resolution:
    width: int = 1920
    height: int = 1080


@dataclass
class AudioConfig:
    provider: str = "edge_tts"   # edge_tts | external
    voice: str = "zh-CN-XiaoxiaoNeural"
    rate: str = "-10%"
    external_dir: str = "assets/audio"


@dataclass
class SlidesConfig:
    chrome_path: str = "C:/Program Files/Google/Chrome/Application/chrome.exe"
    viewport_width: int = 1280
    viewport_height: int = 720


@dataclass
class FFmpegConfig:
    ffmpeg: str = "D:/ffmpeg/bin/ffmpeg.exe"
    ffprobe: str = "D:/ffmpeg/bin/ffprobe.exe"


@dataclass
class VideoConfig:
    fade_duration: float = 0.5
    codec: str = "libx264"
    audio_bitrate: str = "192k"


@dataclass
class PartConfig:
    name: str = ""
    start_page: int = 1
    end_page: int = 1


@dataclass
class Config:
    resolution: Resolution = field(default_factory=Resolution)
    audio: AudioConfig = field(default_factory=AudioConfig)
    slides: SlidesConfig = field(default_factory=SlidesConfig)
    ffmpeg: FFmpegConfig = field(default_factory=FFmpegConfig)
    video: VideoConfig = field(default_factory=VideoConfig)
    parts: list = field(default_factory=list)
    assembly: list = field(default_factory=list)    # 后期合成配置列表
    speech_script: str = "视频素材/AI视频分享_演讲稿.md"
    presentation: str = "视频素材/AI视频制作分享_演示文稿 (2).html"
    output_dir: str = "hyperframes/output"


def load_config(path: Path = None) -> Config:
    if path is None:
        path = Path(__file__).resolve().parent.parent / "config.yaml"
    if not path.exists():
        return Config()

    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    cfg = Config()

    # resolution
    if "resolution" in raw:
        cfg.resolution = Resolution(**raw["resolution"])

    # audio
    if "audio" in raw:
        cfg.audio = AudioConfig(**raw["audio"])

    # slides
    if "slides" in raw:
        slides_raw = dict(raw["slides"])
        vp = slides_raw.pop("viewport", {})
        if "width" in vp:
            slides_raw["viewport_width"] = vp["width"]
        if "height" in vp:
            slides_raw["viewport_height"] = vp["height"]
        cfg.slides = SlidesConfig(**slides_raw)

    # ffmpeg
    if "ffmpeg" in raw:
        cfg.ffmpeg = FFmpegConfig(**raw["ffmpeg"])

    # video
    if "video" in raw:
        cfg.video = VideoConfig(**raw["video"])

    # parts
    if "parts" in raw:
        cfg.parts = [PartConfig(**p) for p in raw["parts"]]

    # paths
    for key in ("speech_script", "presentation", "output_dir"):
        if key in raw:
            setattr(cfg, key, raw[key])

    # assembly
    if "assembly" in raw:
        cfg.assembly = raw["assembly"]

    return cfg
