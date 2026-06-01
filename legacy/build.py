#!/usr/bin/env python3
"""
视频构建流水线 — 源片段拼接 + 字幕修正 + 品牌logo + BGM混音

用法：
  python build.py                    # 构建全部视频
  python build.py 清洗之坑             # 按ID过滤
  python build.py 清洗之坑 --keep      # 保留中间文件
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "build-config.json"
OUTPUT = ROOT / "output"
ASSETS_ROOT = None  # 由 load_config() 设置

# 脚本所在目录为工作目录，确保相对路径一致
os.chdir(ROOT)

# ── 平台检测 ──────────────────────────────────────────────
def detect_ffmpeg():
    """自动检测 ffmpeg/ffprobe 路径"""
    release = os.release().lower() if hasattr(os, "release") else ""
    is_wsl = "microsoft" in release or "wsl" in release

    if is_wsl:
        ffmpeg = "/d/ffmpeg/bin/ffmpeg"
        ffprobe = "/d/ffmpeg/bin/ffprobe"
    else:
        ffmpeg = str(Path("D:/ffmpeg/bin/ffmpeg.exe"))
        ffprobe = str(Path("D:/ffmpeg/bin/ffprobe.exe"))

    # 验证可用
    try:
        subprocess.run([ffmpeg, "-version"], capture_output=True, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        print(f"❌ 找不到 ffmpeg: {ffmpeg}")
        sys.exit(1)

    return ffmpeg, ffprobe


FFMPEG, FFPROBE = detect_ffmpeg()

# ── 工具函数 ──────────────────────────────────────────────
def human_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def escape_filter_text(text: str) -> str:
    """转义 drawtext 中的特殊字符"""
    return text.replace("\\", "\\\\").replace("'", "'\\''").replace(":", "\\:").replace("%", "%%")


def to_ffmpeg_path(p: str) -> str:
    """Windows 路径转 ffmpeg 兼容格式（正斜杠）"""
    return p.replace("\\", "/")


def probe_video(filepath: str) -> dict:
    """用 ffprobe 获取视频信息"""
    cmd = [
        FFPROBE, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,duration",
        "-of", "json",
        filepath,
    ]
    out = subprocess.run(cmd, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", check=True)
    info = json.loads(out.stdout)["streams"][0]
    return {
        "width": int(info["width"]),
        "height": int(info["height"]),
        "duration": float(info.get("duration", 0) or 0),
    }


def run_ffmpeg(args: list, label: str = "ffmpeg"):
    """执行 ffmpeg 命令，失败时打印错误"""
    try:
        subprocess.run(args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", check=True)
    except subprocess.CalledProcessError as e:
        print(f"  ❌ {label} 失败:")
        if e.stderr:
            lines = e.stderr.strip().splitlines()
            for line in lines[-5:]:
                print(f"     {line}")
        raise


# ── 加载配置 ──────────────────────────────────────────────
def load_config() -> list:
    global ASSETS_ROOT
    if not CONFIG_PATH.exists():
        print(f"❌ 找不到配置文件: {CONFIG_PATH}")
        sys.exit(1)

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    # 设置素材根目录
    ASSETS_ROOT = ROOT
    if raw.get("assetsRoot"):
        ASSETS_ROOT = (ROOT / raw["assetsRoot"]).resolve()

    defaults = raw.get("defaults", {})
    videos = []
    for v in raw.get("videos", []):
        merged = {**defaults, **v}
        merged["corrections"] = v.get("corrections", defaults.get("corrections", []))
        videos.append(merged)
    return videos


# ── 构建 filter_complex ───────────────────────────────────
def build_filter_complex(video: dict, input_map: dict) -> str:
    """从配置动态生成 ffmpeg filter_complex 字符串"""
    filters = []
    # font 用相对路径，避免绝对路径冒号 (D:) 被 ffmpeg 过滤器解析器误判
    font = video["font"]
    font_abs = (ASSETS_ROOT / font).resolve()
    if font_abs.exists():
        try:
            # 尝试计算相对于 ROOT 的路径
            font = to_ffmpeg_path(str(font_abs.relative_to(ROOT.resolve())))
        except ValueError:
            # 无法相对化，用 os.path.relpath 手动计算
            font = to_ffmpeg_path(os.path.relpath(font_abs, ROOT))

    # ── 音频链 ──
    if video.get("bgm"):
        bgm_idx = input_map["bgm"]
        envelope = video.get("bgmEnvelope")

        if envelope:
            # 三段音量包络 + 低通 + 淡出
            last_audio = f"[{bgm_idx}:a]"
            step = 0
            for seg in envelope:
                t0, t1 = seg["time"]
                vol = seg.get("volume", 1.0)
                label = f"env{step}"

                filters.append(
                    f"{last_audio}volume={vol}:enable='between(t,{t0},{t1})'[{label}]"
                )
                last_audio = f"[{label}]"
                step += 1

            # 低通滤波（通常只在第一段）
            for seg in envelope:
                if "lowpass" in seg:
                    t0, t1 = seg["time"]
                    lp_label = f"env{step}"
                    filters.append(
                        f"{last_audio}lowpass=f={seg['lowpass']}:enable='between(t,{t0},{t1})'[{lp_label}]"
                    )
                    last_audio = f"[{lp_label}]"
                    step += 1

            # 淡出
            for seg in envelope:
                if "fadeOut" in seg:
                    t0, t1 = seg["time"]
                    fade_start = t1 - seg["fadeOut"]
                    fade_label = f"env{step}"
                    filters.append(
                        f"{last_audio}afade=t=out:st={fade_start}:d={seg['fadeOut']}[{fade_label}]"
                    )
                    last_audio = f"[{fade_label}]"
                    step += 1

            filters.append(f"{last_audio}acopy[bgm]")
        else:
            # 无包络，简单音量
            filters.append(f"[{bgm_idx}:a]volume={video['bgmVolume']}[bgm]")

        filters.append("[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=0[aout]")
    else:
        filters.append("[0:a]acopy[aout]")

    # ── 视频修正链 ──
    last_vid = "0:v"

    for i, c in enumerate(video.get("corrections", [])):
        box_label = f"vbox{i}"
        text_label = f"v{i}"
        escaped = escape_filter_text(c["text"])
        font_size = c.get("fontSize", video.get("fontSize", 36))
        t0, t1 = c["time"]

        filters.append(
            f"[{last_vid}]drawbox=x=0:y={c['boxY']}:w=iw:h={c['boxH']}:"
            f"color=black:t=fill:enable='between(t,{t0},{t1})'"
            f"[{box_label}]"
        )
        filters.append(
            f"[{box_label}]drawtext=text='{escaped}':"
            f"fontfile='{font}':fontsize={font_size}:"
            f"fontcolor=white:x=(w-text_w)/2:y={c['textY']}:"
            f"shadowcolor=black:shadowx=2:shadowy=2:"
            f"enable='between(t,{t0},{t1})'"
            f"[{text_label}]"
        )
        last_vid = text_label

    # ── Logo 叠加 ──
    logo = video.get("logo")
    if logo and "logo" in input_map:
        logo_w = video.get("logoScaleW", 120)
        logo_y = video.get("logoY", 1700)
        t0, t1 = video.get("logoTiming", [0, 0])

        if t1 > t0:
            filters.append(f"[{input_map['logo']}:v]scale={logo_w}:-1[logo]")
            filters.append(
                f"[{last_vid}][logo]overlay=x=(W-{logo_w})/2:y={logo_y}:"
                f"enable='between(t,{t0},{t1})'[vout]"
            )
        else:
            filters.append(f"[{last_vid}]copy[vout]")
    else:
        # 无 logo
        if last_vid == "0:v":
            filters.append("[0:v]copy[vout]")
        else:
            filters.append(f"[{last_vid}]copy[vout]")

    return ";\n".join(filters)


# ── 构建单个视频 ──────────────────────────────────────────
def build_video(video: dict, keep_intermediates: bool) -> bool:
    name = video["id"]
    print(f"\n🎬 构建: {name}")

    concat_list = str(OUTPUT / f"{name}_concat.txt")
    concat_out = str(OUTPUT / f"{name}_concat_raw.mp4")

    # ── Step 1: 拼接源片段 ──
    missing = [c for c in video["clips"] if not (ASSETS_ROOT / c).exists()]
    if missing:
        print(f"  ❌ 缺少源文件: {', '.join(missing)}")
        return False

    # 写入 concat 列表
    clip_lines = "\n".join(
        f"file '{to_ffmpeg_path(str((ASSETS_ROOT / c).resolve()))}'"
        for c in video["clips"]
    )
    Path(concat_list).write_text(clip_lines, encoding="utf-8")

    print(f"  拼接 {len(video['clips'])} 个片段...")
    concat_args = [
        FFMPEG, "-y", "-f", "concat", "-safe", "0",
        "-i", to_ffmpeg_path(concat_list),
        "-c", "copy",
        to_ffmpeg_path(concat_out),
    ]

    try:
        run_ffmpeg(concat_args, "快速拼接")
    except subprocess.CalledProcessError:
        # 自动降级：filter_complex concat 重编码
        print("  快速拼接失败，使用重编码拼接...")
        fallback_args = [FFMPEG, "-y"]
        for c in video["clips"]:
            fallback_args += ["-i", to_ffmpeg_path(str((ASSETS_ROOT / c).resolve()))]
        filter_parts = "".join(f"[{i}:v:0][{i}:a:0]" for i in range(len(video["clips"])))
        filter_parts += f"concat=n={len(video['clips'])}:v=1:a=1[outv][outa]"
        fallback_args += [
            "-filter_complex", filter_parts,
            "-map", "[outv]", "-map", "[outa]",
            to_ffmpeg_path(concat_out),
        ]
        try:
            run_ffmpeg(fallback_args, "重编码拼接")
        except subprocess.CalledProcessError:
            Path(concat_list).unlink(missing_ok=True)
            return False

    # 探测拼接结果
    probe = probe_video(concat_out)
    print(f"  拼接完成: {probe['width']}x{probe['height']}, {probe['duration']:.1f}s")

    # ── Step 2: 校验修正坐标 ──
    for c in video.get("corrections", []):
        if c["boxY"] + c["boxH"] > probe["height"]:
            print(f"  ⚠️  修正坐标越界: boxY={c['boxY']}+boxH={c['boxH']} > {probe['height']}")

    # ── Step 3: 构建 filter_complex ──
    inputs = [concat_out]
    input_map = {}

    if video.get("bgm"):
        bgm_path = str((ASSETS_ROOT / video["bgm"]).resolve())
        if not Path(bgm_path).exists():
            print(f"  ⚠️  BGM 文件不存在: {video['bgm']}，跳过配乐")
            video.pop("bgm", None)
        else:
            input_map["bgm"] = len(inputs)
            inputs.append(bgm_path)

    if video.get("logo"):
        logo_path = str((ASSETS_ROOT / video["logo"]).resolve())
        if not Path(logo_path).exists():
            print(f"  ⚠️  Logo 文件不存在: {video['logo']}，跳过 logo")
            video.pop("logo", None)
        else:
            input_map["logo"] = len(inputs)
            inputs.append(logo_path)

    filter_complex = build_filter_complex(video, input_map)

    # ── Step 4: 渲染 ──
    output_name = video.get("output", f"{name}.mp4")
    output_path = str(OUTPUT / output_name)
    output_path_ff = to_ffmpeg_path(output_path)

    render_args = [FFMPEG, "-y"]
    for f in inputs:
        render_args += ["-i", to_ffmpeg_path(f)]
    render_args += [
        "-filter_complex", filter_complex.replace("\n", ""),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        output_path_ff,
    ]

    print("  渲染中...")
    try:
        run_ffmpeg(render_args, "渲染")
    except subprocess.CalledProcessError:
        print(f"  过滤器:\n{filter_complex}")
        cleanup(concat_list, concat_out, keep_intermediates)
        return False

    # ── Step 5: 输出信息 ──
    out_size = Path(output_path).stat().st_size
    print(f"  ✅ 输出: {output_path}")
    print(f"     大小: {human_size(out_size)}")
    print(f"     分辨率: {probe['width']}x{probe['height']}")
    print(f"     时长: {probe['duration']:.1f}s")
    if video.get("corrections"):
        print(f"     修正: {len(video['corrections'])} 处字幕")
    if video.get("logo"):
        t0, t1 = video.get("logoTiming", [0, 0])
        print(f"     Logo: {t0}-{t1}s")

    # ── Step 6: 清理 ──
    cleanup(concat_list, concat_out, keep_intermediates)
    return True


def cleanup(concat_list: str, concat_out: str, keep: bool):
    if keep:
        print("  📦 保留中间文件")
        return
    for f in [concat_list, concat_out]:
        try:
            Path(f).unlink()
        except FileNotFoundError:
            pass


# ── 主流程 ────────────────────────────────────────────────
def main():
    # 解析参数
    video_filter = None
    keep_intermediates = False
    for arg in sys.argv[1:]:
        if arg == "--keep":
            keep_intermediates = True
        elif not arg.startswith("-"):
            video_filter = arg

    videos = load_config()
    targets = videos
    if video_filter:
        targets = [v for v in videos if video_filter in v["id"]]
        if not targets:
            print(f'❌ 未匹配到视频: "{video_filter}"')
            sys.exit(1)

    OUTPUT.mkdir(parents=True, exist_ok=True)

    print("📦 AutoCut 视频构建流水线")
    print(f"   ffmpeg: {FFMPEG}")
    print(f"   目标: {len(targets)} 个视频")

    ok, fail = 0, 0
    for video in targets:
        if build_video(video, keep_intermediates):
            ok += 1
        else:
            fail += 1

    print(f"\n🎉 完成: {ok} 成功, {fail} 失败")
    if fail > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
