# -*- coding: utf-8 -*-
"""音频提供者 — 抽象基类。替换AI工具时只需继承此类"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass
class AudioResult:
    path: Path
    duration: float  # 秒


class AudioProvider(ABC):
    """音频生成的抽象接口"""

    @abstractmethod
    def generate(self, text: str, output_path: Path, **kwargs) -> AudioResult:
        """将一段文本转为音频文件"""
        ...

    @abstractmethod
    def get_name(self) -> str:
        """返回提供者名称，用于日志"""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """检查该提供者是否可用（依赖是否安装）"""
        ...
