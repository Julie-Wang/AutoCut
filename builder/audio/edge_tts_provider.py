# -*- coding: utf-8 -*-
"""Edge TTS 音频提供者 — 使用微软 Edge TTS 生成中文语音"""
import asyncio
import subprocess
from pathlib import Path

from .base import AudioProvider, AudioResult


class EdgeTTSProvider(AudioProvider):
    """基于 edge-tts 的音频生成"""

    def __init__(self, voice: str = "zh-CN-XiaoxiaoNeural",
                 rate: str = "-10%", ffprobe: str = "ffprobe"):
        self.voice = voice
        self.rate = rate
        self.ffprobe = ffprobe

    def get_name(self) -> str:
        return f"edge-tts ({self.voice})"

    def is_available(self) -> bool:
        try:
            import edge_tts  # noqa
            return True
        except ImportError:
            return False

    def generate(self, text: str, output_path: Path, **kwargs) -> AudioResult:
        import edge_tts

        output_path.parent.mkdir(parents=True, exist_ok=True)

        async def _gen():
            comm = edge_tts.Communicate(text, self.voice, rate=self.rate)
            await comm.save(str(output_path))

        asyncio.run(_gen())

        duration = self._get_duration(output_path)
        return AudioResult(path=output_path, duration=duration)

    def _get_duration(self, path: Path) -> float:
        cmd = [
            self.ffprobe, "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path)
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return float(r.stdout.strip()) if r.stdout.strip() else 0.0
