# -*- coding: utf-8 -*-
"""外部音频提供者 — 直接使用用户放入目录的音频文件（由其他AI生成）"""
import subprocess
from pathlib import Path

from .base import AudioProvider, AudioResult


class ExternalAudioProvider(AudioProvider):
    """读取预生成的音频文件，不调用任何TTS服务

    音频文件命名规范：part_01.mp3, part_02.mp3, ...
    文件需手动放入 audio_dir 目录
    """

    def __init__(self, audio_dir: Path, ffprobe: str = "ffprobe"):
        self.audio_dir = Path(audio_dir)
        self.ffprobe = ffprobe

    def get_name(self) -> str:
        return f"external ({self.audio_dir})"

    def is_available(self) -> bool:
        return self.audio_dir.exists() and self.audio_dir.is_dir()

    def generate(self, text: str, output_path: Path, **kwargs) -> AudioResult:
        page = kwargs.get("page", 0)
        src = self.audio_dir / f"part_{page:02d}.mp3"

        # 尝试常见音频格式
        if not src.exists():
            for ext in (".mp3", ".wav", ".m4a", ".ogg"):
                candidate = self.audio_dir / f"part_{page:02d}{ext}"
                if candidate.exists():
                    src = candidate
                    break

        if not src.exists():
            raise FileNotFoundError(
                f"外部音频文件不存在: {src}\n"
                f"请将音频文件放入: {self.audio_dir}\n"
                f"命名格式: part_01.mp3, part_02.mp3, ..."
            )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(src.read_bytes())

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
