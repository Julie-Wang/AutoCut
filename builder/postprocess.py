# -*- coding: utf-8 -*-
"""后期处理 — 从legacy/build.py迁移并增强

功能：
  - 片段裁剪（trim）：截取片段的指定时间段
  - 片段延展（extend）：循环填充片段到目标时长
  - 字幕修正（corrections）：drawbox黑底 + drawtext白字
  - Logo叠加（logo overlay）：指定时间段显示品牌logo
  - BGM混音（bgm mix）：多段音量包络 + 低通滤波 + 淡出
"""
import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


# ── 数据结构 ──────────────────────────────────────────────

@dataclass
class Correction:
    """字幕修正"""
    time: list[float]     # [start, end] 秒
    text: str
    y: int = 890
    height: int = 110
    font_size: int = 36


@dataclass
class LogoConfig:
    """Logo叠加"""
    source: str = ""
    timing: list[float] = field(default_factory=lambda: [0, 0])
    y: int = 820
    width: int = 280


@dataclass
class BGMEnvelope:
    """BGM音量包络段"""
    time: list[float]     # [start, end] 秒
    volume: float = 1.0
    lowpass: int = 0
    fade_out: float = 0.0


@dataclass
class ClipConfig:
    """单个片段配置"""
    source: str
    trim: list = None     # [start, end] 秒，None表示不裁剪
    extend: float = 0.0   # 延展到的总时长（秒），0表示不延展


@dataclass
class AssemblyConfig:
    """一个成品视频的完整后期配置"""
    id: str
    clips: list = field(default_factory=list)        # ClipConfig列表
    voiceover: str = ""                               # 旁白音频路径
    bgm: str = ""
    bgm_volume: float = 1.0
    bgm_envelope: list = field(default_factory=list) # BGMEnvelope列表
    font: str = "assets/NotoSansSC-Bold.otf"
    font_size: int = 36
    corrections: list = field(default_factory=list)  # Correction列表
    logo: dict = field(default_factory=dict)         # LogoConfig dict
    output: str = ""


# ── 工具函数 ──────────────────────────────────────────────

def escape_filter_text(text: str) -> str:
    """转义drawtext中的特殊字符"""
    return (text.replace("\\", "\\\\")
                .replace("'", "'\\''")
                .replace(":", "\\:")
                .replace("%", "%%"))


def to_ffmpeg_path(p: str) -> str:
    """Windows路径转ffmpeg兼容格式"""
    return p.replace("\\", "/")


def get_duration(path, ffprobe):
    """获取媒体文件时长"""
    cmd = [ffprobe, "-v", "error", "-show_entries", "format=duration",
           "-of", "csv=p=0", str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    return float(r.stdout.strip()) if r.stdout.strip() else 0.0


def run_ffmpeg(args, label="ffmpeg"):
    """执行ffmpeg命令，失败时打印错误"""
    r = subprocess.run(args, capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(f"  FAIL [{label}]:")
        for line in r.stderr.strip().split("\n")[-5:]:
            print(f"    {line}")
        raise subprocess.CalledProcessError(r.returncode, args)
    return r


# ── 片段裁剪 ──────────────────────────────────────────────

def trim_clip(input_path: Path, output_path: Path,
              start: float = None, end: float = None,
              ffmpeg: str = "ffmpeg") -> Path:
    """裁剪片段头尾

    Args:
        input_path: 输入片段
        output_path: 输出路径
        start: 起始秒（None=不裁开头）
        end: 结束秒（None=不裁结尾）
        ffmpeg: ffmpeg路径
    """
    if output_path.exists():
        return output_path

    cmd = [ffmpeg, "-y", "-i", str(input_path)]

    # 用 -ss 在 -i 之前 = 快速 seek（关键帧级别）
    if start is not None and start > 0:
        cmd = [ffmpeg, "-y", "-ss", str(start)] + cmd[2:]

    if end is not None:
        if start is not None and start > 0:
            cmd += ["-t", str(end - start)]
        else:
            cmd += ["-t", str(end)]

    # 无裁剪参数则直接复制
    if (start is None or start <= 0) and end is None:
        cmd += ["-c", "copy"]

    cmd += [str(output_path)]
    run_ffmpeg(cmd, f"trim {input_path.name}")
    return output_path


# ── 片段延展 ──────────────────────────────────────────────

def extend_clip(input_path: Path, output_path: Path,
                target_duration: float,
                ffmpeg: str = "ffmpeg") -> Path:
    """循环填充片段到目标时长

    例：片段15s，target=20s → 末尾5s用stream_loop循环填充
    实际上用 ffmpeg 的 -stream_loop 实现完整循环重放
    """
    if output_path.exists():
        return output_path

    src_dur = get_duration(input_path, ffmpeg.replace("ffmpeg", "ffprobe"))
    if src_dur >= target_duration:
        # 已经够长，直接裁剪
        return trim_clip(input_path, output_path, end=target_duration, ffmpeg=ffmpeg)

    # 计算需要循环的次数
    import math
    loop_count = math.ceil(target_duration / src_dur)

    cmd = [
        ffmpeg, "-y",
        "-stream_loop", str(loop_count - 1),
        "-i", str(input_path),
        "-t", str(target_duration),
        "-c:v", "libx264", "-c:a", "aac",
        str(output_path)
    ]
    run_ffmpeg(cmd, f"extend {input_path.name}")
    return output_path


# ── 后期处理链 ────────────────────────────────────────────

def build_filter_complex(
    font: str,
    font_size: int,
    corrections: list[Correction],
    logo_config: dict,
    has_voiceover: bool,
    bgm: bool,
    bgm_envelope: list[BGMEnvelope],
    bgm_volume: float,
    input_map: dict,
) -> str:
    """构建完整的 ffmpeg filter_complex 字符串

    音频混音链（支持三层）：
      有旁白: 旁白(主音轨) + BGM → amix → [aout]
      无旁白: 视频原声 + BGM → amix → [aout]
    """
    filters = []

    # ── 音频链 ──
    # 确定主音轨来源
    if has_voiceover and "voiceover" in input_map:
        # 旁白模式：静音视频原声，用旁白作为主音轨
        vo_idx = input_map["voiceover"]
        main_audio = f"[{vo_idx}:a]"
    else:
        # 无旁白：用视频原声
        main_audio = "[0:a]"

    if bgm and "bgm" in input_map:
        bgm_idx = input_map["bgm"]

        if bgm_envelope:
            last_audio = f"[{bgm_idx}:a]"
            step = 0
            for seg in bgm_envelope:
                t0, t1 = seg.time
                label = f"env{step}"
                filters.append(
                    f"{last_audio}volume={seg.volume}:enable='between(t,{t0},{t1})'[{label}]"
                )
                last_audio = f"[{label}]"
                step += 1

            for seg in bgm_envelope:
                if seg.lowpass > 0:
                    t0, t1 = seg.time
                    lp_label = f"env{step}"
                    filters.append(
                        f"{last_audio}lowpass=f={seg.lowpass}:enable='between(t,{t0},{t1})'[{lp_label}]"
                    )
                    last_audio = f"[{lp_label}]"
                    step += 1

            for seg in bgm_envelope:
                if seg.fade_out > 0:
                    t0, t1 = seg.time
                    fade_start = t1 - seg.fade_out
                    fade_label = f"env{step}"
                    filters.append(
                        f"{last_audio}afade=t=out:st={fade_start}:d={seg.fade_out}[{fade_label}]"
                    )
                    last_audio = f"[{fade_label}]"
                    step += 1

            filters.append(f"{last_audio}acopy[bgm]")
        else:
            filters.append(f"[{bgm_idx}:a]volume={bgm_volume}[bgm]")

        # 二路混音：主音轨 + BGM
        filters.append(f"{main_audio}[bgm]amix=inputs=2:duration=first:dropout_transition=0[aout]")
    else:
        # 无BGM：直接用主音轨
        if main_audio == "[0:a]":
            filters.append("[0:a]acopy[aout]")
        else:
            filters.append(f"{main_audio}acopy[aout]")

    # ── 视频修正链（纯文字，无黑底）──
    last_vid = "0:v"

    for i, c in enumerate(corrections):
        text_label = f"v{i}"
        escaped = escape_filter_text(c.text)
        t0, t1 = c.time

        # 纯drawtext，描边代替黑底
        filters.append(
            f"[{last_vid}]drawtext=text='{escaped}':"
            f"fontfile='{font}':fontsize={c.font_size}:"
            f"fontcolor=white:x=(w-text_w)/2:y={c.y}:"
            f"shadowcolor=black:shadowx=3:shadowy=3:"
            f"enable='between(t,{t0},{t1})'"
            f"[{text_label}]"
        )
        last_vid = text_label

    # ── Logo叠加 ──
    logo_source = logo_config.get("source", "")
    if logo_source and "logo" in input_map:
        logo_w = logo_config.get("width", 280)
        logo_y = logo_config.get("y", 820)
        timing = logo_config.get("timing", [0, 0])
        t0, t1 = timing

        if t1 > t0:
            filters.append(f"[{input_map['logo']}:v]scale={logo_w}:-1[logo]")
            filters.append(
                f"[{last_vid}][logo]overlay=x=(W-{logo_w})/2:y={logo_y}:"
                f"enable='between(t,{t0},{t1})'[vout]"
            )
        else:
            filters.append(f"[{last_vid}]copy[vout]")
    else:
        if last_vid == "0:v":
            filters.append("[0:v]copy[vout]")
        else:
            filters.append(f"[{last_vid}]copy[vout]")

    return ";\n".join(filters)


# ── 完整后期流水线 ────────────────────────────────────────

def process_assembly(
    config: AssemblyConfig,
    assets_root: Path,
    output_dir: Path,
    ffmpeg: str = "ffmpeg",
    ffprobe: str = "ffprobe",
    work_dir: Path = None,
) -> Path:
    """执行完整的后期处理流水线

    流程：裁剪片段 → 延展片段 → 拼接 → 字幕修正 → logo → BGM混音
    """
    if work_dir is None:
        work_dir = output_dir
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n[Assembly] {config.id}")

    # Step 1: 裁剪 & 延展每个片段
    processed_clips = []
    for i, clip_raw in enumerate(config.clips):
        if isinstance(clip_raw, str):
            clip = ClipConfig(source=clip_raw)
        elif isinstance(clip_raw, dict):
            clip = ClipConfig(**clip_raw)
        else:
            clip = clip_raw

        src = assets_root / clip.source
        if not src.exists():
            print(f"  SKIP clip {i+1}: {src.name} not found")
            continue

        work_file = work_dir / f"clip_{i+1:02d}_proc.mp4"

        # 裁剪
        if clip.trim:
            start, end = clip.trim[0], clip.trim[1] if len(clip.trim) > 1 else None
            trimmed = work_dir / f"clip_{i+1:02d}_trimmed.mp4"
            trim_clip(src, trimmed, start=start, end=end, ffmpeg=ffmpeg)
            src = trimmed

        # 延展
        if clip.extend > 0:
            extend_clip(src, work_file, clip.extend, ffmpeg=ffmpeg)
            src = work_file
        else:
            # 没有延展但有裁剪，需要把结果复制到 work_file
            import shutil
            if not work_file.exists():
                shutil.copy2(src, work_file)

        # 如果既没裁剪也没延展，也复制一份
        if not clip.trim and not clip.extend:
            import shutil
            if not work_file.exists():
                shutil.copy2(src, work_file)

        processed_clips.append(work_file)
        dur = get_duration(work_file, ffprobe)
        print(f"  clip {i+1}: {clip.source} -> {dur:.1f}s")

    if not processed_clips:
        print("  No clips to process")
        return None

    # Step 2: 拼接片段
    concat_file = work_dir / f"{config.id}_concat.txt"
    with open(concat_file, "w", encoding="utf-8") as f:
        for clip in processed_clips:
            f.write(f"file '{clip.as_posix()}'\n")

    concat_raw = work_dir / f"{config.id}_concat_raw.mp4"
    cmd = [ffmpeg, "-y", "-f", "concat", "-safe", "0",
           "-i", str(concat_file), "-c", "copy", str(concat_raw)]
    r = subprocess.run(cmd, capture_output=True, text=True,
                        encoding="utf-8", errors="replace")

    if r.returncode != 0:
        # 重编码拼接
        cmd = [ffmpeg, "-y"]
        for clip in processed_clips:
            cmd += ["-i", str(clip)]
        inputs = "".join(f"[{i}:v:0][{i}:a:0]" for i in range(len(processed_clips)))
        cmd += [
            "-filter_complex",
            f"{inputs}concat=n={len(processed_clips)}:v=1:a=1[outv][outa]",
            "-map", "[outv]", "-map", "[outa]",
            str(concat_raw)
        ]
        run_ffmpeg(cmd, "concat re-encode")

    concat_file.unlink(missing_ok=True)
    total_dur = get_duration(concat_raw, ffprobe)
    print(f"  Concatenated: {total_dur:.1f}s")

    # Step 3: 后期处理（字幕修正 + logo + BGM）
    # 解析字体路径
    font = config.font
    font_abs = (assets_root / font).resolve()
    if font_abs.exists():
        try:
            font = to_ffmpeg_path(str(font_abs.relative_to(Path.cwd().resolve())))
        except ValueError:
            font = to_ffmpeg_path(str(font_abs))

    # 构建输入
    inputs = [str(concat_raw)]
    input_map = {}

    # 旁白音频
    has_voiceover = False
    if config.voiceover:
        vo_path = str((assets_root / config.voiceover).resolve())
        if Path(vo_path).exists():
            input_map["voiceover"] = len(inputs)
            inputs.append(vo_path)
            has_voiceover = True
            print(f"  Voiceover: {config.voiceover}")

    # BGM
    if config.bgm:
        bgm_path = str((assets_root / config.bgm).resolve())
        if Path(bgm_path).exists():
            input_map["bgm"] = len(inputs)
            inputs.append(bgm_path)

    # Logo
    logo_source = config.logo.get("source", "")
    if logo_source:
        logo_path = str((assets_root / logo_source).resolve())
        if Path(logo_path).exists():
            input_map["logo"] = len(inputs)
            inputs.append(logo_path)

    filter_complex = build_filter_complex(
        font=font,
        font_size=config.font_size,
        corrections=config.corrections,
        logo_config=config.logo,
        has_voiceover=has_voiceover,
        bgm=bool(config.bgm),
        bgm_envelope=config.bgm_envelope,
        bgm_volume=config.bgm_volume,
        input_map=input_map,
    )

    # 渲染
    output_name = config.output or f"{config.id}.mp4"
    output_path = output_dir / output_name

    cmd = [ffmpeg, "-y"]
    for f in inputs:
        cmd += ["-i", f]
    cmd += [
        "-filter_complex", filter_complex.replace("\n", ""),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        str(output_path)
    ]

    run_ffmpeg(cmd, "final render")

    final_dur = get_duration(output_path, ffprobe)
    size = output_path.stat().st_size
    print(f"  DONE: {output_path}")
    print(f"    Duration: {final_dur:.1f}s ({final_dur/60:.1f}min)")
    print(f"    Size: {size/(1024*1024):.1f}MB")

    # 清理中间文件
    concat_raw.unlink(missing_ok=True)
    for clip in processed_clips:
        clip.unlink(missing_ok=True)

    return output_path
