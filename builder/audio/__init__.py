# -*- coding: utf-8 -*-
"""音频模块 — 根据配置自动选择音频提供者"""
from pathlib import Path

from .base import AudioProvider
from .edge_tts_provider import EdgeTTSProvider
from .external_provider import ExternalAudioProvider


def create_audio_provider(config) -> AudioProvider:
    """工厂函数：根据配置创建对应的音频提供者"""
    from ..config import Config
    cfg: Config = config

    if cfg.audio.provider == "external":
        external_dir = Path(cfg.output_dir).parent / cfg.audio.external_dir
        return ExternalAudioProvider(
            audio_dir=external_dir,
            ffprobe=cfg.ffmpeg.ffprobe
        )

    # 默认：edge_tts
    return EdgeTTSProvider(
        voice=cfg.audio.voice,
        rate=cfg.audio.rate,
        ffprobe=cfg.ffmpeg.ffprobe
    )
