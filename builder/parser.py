# -*- coding: utf-8 -*-
"""文稿解析 — 将markdown演讲稿拆分为结构化的口播分段"""
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class SpeechSegment:
    page: int
    title: str
    text: str


def clean_speech_text(raw: str) -> str:
    """去掉舞台指示，保留纯口播文本"""
    lines = []
    for line in raw.split("\n"):
        line = line.strip()
        if line.startswith(">"):
            continue
        if line.startswith("---"):
            continue
        if re.match(r"^[（(].*[）)]$", line):
            continue
        if re.match(r"^##\s+第\d+页", line):
            continue
        line = line.replace("**", "")
        if line:
            lines.append(line)
    return "\n".join(lines)


def parse_speech(script_path: Path) -> list[SpeechSegment]:
    """解析markdown演讲稿，返回分段列表"""
    text = script_path.read_text(encoding="utf-8")
    sections = re.split(r"(?=##\s+第\d+页)", text)
    sections = [s for s in sections if s.strip()]

    segments = []
    for sec in sections:
        m_page = re.search(r"第(\d+)页", sec)
        m_title = re.search(r"第\d+页\s*[·・]\s*(.+?)[（(]", sec)
        if not m_page:
            continue
        page = int(m_page.group(1))
        title = m_title.group(1).strip() if m_title else ""
        speech = clean_speech_text(sec)
        if speech.strip():
            segments.append(SpeechSegment(page=page, title=title, text=speech.strip()))

    return segments


def save_segments(segments: list[SpeechSegment], output_dir: Path):
    """将分段文本保存为txt文件（供调试和外部TTS使用）"""
    output_dir.mkdir(parents=True, exist_ok=True)
    for seg in segments:
        out = output_dir / f"part_{seg.page:02d}.txt"
        out.write_text(seg.text, encoding="utf-8")
