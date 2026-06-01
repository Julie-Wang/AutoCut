# -*- coding: utf-8 -*-
"""视频组装 — 幻灯片+音频 → 静帧视频 → 拼接完整视频"""
import json
import subprocess
from pathlib import Path

from .config import Config, Resolution


def get_duration(path: Path, ffprobe: str) -> float:
    cmd = [ffprobe, "-v", "error", "-show_entries", "format=duration",
           "-of", "csv=p=0", str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    return float(r.stdout.strip()) if r.stdout.strip() else 0.0


def make_segment(
    slide: Path,
    audio: Path,
    output: Path,
    resolution: Resolution,
    ffmpeg: str,
    ffprobe: str = None,
    fade_duration: float = 0.5,
) -> Path:
    """单页幻灯片 + 音频 → 带淡入淡出的静帧视频"""
    if output.exists():
        return output

    if ffprobe is None:
        ffprobe = ffmpeg.replace("ffmpeg", "ffprobe").replace(".exe", ".exe")
    duration = get_duration(audio, ffprobe)
    if duration <= 0:
        raise RuntimeError(f"Cannot get audio duration: {audio}")

    w, h = resolution.width, resolution.height
    fade_out_start = max(duration - fade_duration, 0)
    vf = (
        f"scale={w}:{h},"
        f"fade=t=in:st=0:d={fade_duration},"
        f"fade=t=out:st={fade_out_start}:d={fade_duration}"
    )

    cmd = [
        ffmpeg, "-y",
        "-loop", "1", "-i", str(slide),
        "-i", str(audio),
        "-c:v", "libx264", "-tune", "stillimage",
        "-c:a", "aac", "-b:a", "192k",
        "-pix_fmt", "yuv420p",
        "-vf", vf,
        "-shortest", "-t", str(duration),
        str(output)
    ]

    r = subprocess.run(cmd, capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    if r.returncode != 0:
        lines = r.stderr.strip().split("\n")[-5:]
        raise RuntimeError(f"Segment failed ({output.name}):\n" + "\n".join(lines))

    print(f"    {output.name}: {duration:.1f}s")
    return output


def concat_segments(
    segments: list[Path],
    output: Path,
    ffmpeg: str,
    ffprobe: str = None,
    resolution: Resolution = None,
) -> Path:
    """拼接多个分段视频为完整视频"""
    # 先尝试 copy concat（快）
    concat_file = output.parent / f"{output.stem}_concat.txt"
    with open(concat_file, "w", encoding="utf-8") as f:
        for seg in segments:
            f.write(f"file '{seg.as_posix()}'\n")

    cmd = [ffmpeg, "-y", "-f", "concat", "-safe", "0",
           "-i", str(concat_file), "-c", "copy", str(output)]
    r = subprocess.run(cmd, capture_output=True, text=True,
                        encoding="utf-8", errors="replace")

    if r.returncode != 0:
        # 重编码拼接
        cmd = [ffmpeg, "-y"]
        for seg in segments:
            cmd += ["-i", str(seg)]
        inputs = "".join(f"[{i}:v:0][{i}:a:0]" for i in range(len(segments)))
        cmd += [
            "-filter_complex",
            f"{inputs}concat=n={len(segments)}:v=1:a=1[outv][outa]",
            "-map", "[outv]", "-map", "[outa]",
            str(output)
        ]
        r = subprocess.run(cmd, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")

    concat_file.unlink(missing_ok=True)

    if r.returncode != 0:
        raise RuntimeError(f"Concat failed: {r.stderr[-300:]}")

    # 输出信息
    if ffprobe is None:
        ffprobe = ffmpeg.replace("ffmpeg", "ffprobe")
    probe_cmd = [ffprobe, "-v", "error",
                 "-show_entries", "format=duration,size",
                 "-of", "json", str(output)]
    probe = subprocess.run(probe_cmd, capture_output=True, text=True)
    info = json.loads(probe.stdout)
    dur = float(info["format"]["duration"])
    size = int(info["format"]["size"])
    print(f"    -> {output.name}: {dur:.1f}s ({dur/60:.1f}min), {size/(1024*1024):.1f}MB")

    return output
