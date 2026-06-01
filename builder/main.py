# -*- coding: utf-8 -*-
"""主入口 — 串联解析、音频、幻灯片、组装各模块"""
import sys
import io
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

from .config import load_config, Config, PartConfig
from .parser import parse_speech, save_segments, SpeechSegment
from .audio import create_audio_provider
from .audio.base import AudioProvider
from .slides.capture import capture_slides, resize_slides
from .assemble import make_segment, concat_segments
import subprocess
import re


def resolve_paths(cfg: Config, project_root: Path):
    """将配置中的相对路径解析为绝对路径"""
    speech = project_root / cfg.speech_script
    presentation = project_root / cfg.presentation
    out = project_root / cfg.output_dir
    audio_dir = out / "audio"
    slide_dir = out / "slides"
    slide_v_dir = out / "slides_v"
    video_dir = out / "videos"
    seg_dir = out / "segments"

    for d in [audio_dir, slide_dir, slide_v_dir, video_dir, seg_dir]:
        d.mkdir(parents=True, exist_ok=True)

    return {
        "speech": speech,
        "presentation": presentation,
        "audio_dir": audio_dir,
        "slide_dir": slide_dir,
        "slide_v_dir": slide_v_dir,
        "video_dir": video_dir,
        "seg_dir": seg_dir,
    }


def generate_audio_for_segments(
    segments: list[SpeechSegment],
    provider: AudioProvider,
    audio_dir: Path,
):
    """为所有分段生成音频"""
    print(f"\n[Audio] Provider: {provider.get_name()}")

    if not provider.is_available():
        print(f"  ERROR: provider '{provider.get_name()}' not available")
        print("  Install dependencies or switch provider in config.yaml")
        sys.exit(1)

    results = {}
    for seg in segments:
        out = audio_dir / f"part_{seg.page:02d}.mp3"
        if out.exists():
            from .audio.base import AudioResult
            from .assemble import get_duration
            dur = get_duration(out, "")
            results[seg.page] = AudioResult(path=out, duration=dur)
            print(f"  Page {seg.page}: exists ({dur:.1f}s)")
            continue

        print(f"  Page {seg.page}: generating... ", end="", flush=True)
        result = provider.generate(seg.text, out, page=seg.page)
        results[seg.page] = result
        print(f"{result.duration:.1f}s, {len(seg.text)} chars")

    return results


def capture_and_resize_slides(cfg: Config, paths: dict, count: int):
    """截图并适配分辨率"""
    print(f"\n[Slides] Capturing {count} slides...")

    slides = capture_slides(
        html_path=paths["presentation"],
        output_dir=paths["slide_dir"],
        chrome_path=cfg.slides.chrome_path,
        count=count,
        viewport_w=cfg.slides.viewport_width,
        viewport_h=cfg.slides.viewport_height,
    )

    print(f"  Resizing to {cfg.resolution.width}x{cfg.resolution.height}...")
    resized = resize_slides(
        slides, paths["slide_v_dir"],
        cfg.resolution.width, cfg.resolution.height,
    )
    return resized


def assemble_part(
    name: str,
    pages: list[int],
    paths: dict,
    cfg: Config,
):
    """组装一个分期的完整视频"""
    print(f"\n[Video] Assembling: {name} (pages {pages[0]}-{pages[-1]})")

    seg_files = []
    for pg in pages:
        slide = paths["slide_v_dir"] / f"slide_{pg:02d}.png"
        audio = paths["audio_dir"] / f"part_{pg:02d}.mp3"

        if not slide.exists():
            print(f"  SKIP page {pg}: slide missing")
            continue
        if not audio.exists():
            print(f"  SKIP page {pg}: audio missing")
            continue

        seg_out = paths["seg_dir"] / f"seg_{pg:02d}.mp4"
        seg = make_segment(
            slide=slide, audio=audio, output=seg_out,
            resolution=cfg.resolution,
            ffmpeg=cfg.ffmpeg.ffmpeg,
            ffprobe=cfg.ffmpeg.ffprobe,
            fade_duration=cfg.video.fade_duration,
        )
        seg_files.append(seg)

    if not seg_files:
        print(f"  No segments for {name}")
        return None

    output = paths["video_dir"] / f"AI分享_{name}.mp4"
    final = concat_segments(
        segments=seg_files,
        output=output,
        ffmpeg=cfg.ffmpeg.ffmpeg,
        ffprobe=cfg.ffmpeg.ffprobe,
        resolution=cfg.resolution,
    )
    return final


# ── 后期合成（第一代+第二代合并）─────────────────────────
def run_assembly(cfg, project_root):
    """执行片段后期合成流水线"""
    from .postprocess import process_assembly, AssemblyConfig, Correction, BGMEnvelope

    if not cfg.assembly:
        print("  No assembly config found in config.yaml")
        print("  Add an 'assembly:' section to enable clip post-processing")
        return

    assets_root = project_root
    output_dir = project_root / "output" / "assembly"
    work_dir = project_root / "output" / "assembly_work"

    for item in cfg.assembly:
        # 解析 clips
        clips = []
        for c in item.get("clips", []):
            if isinstance(c, str):
                clips.append({"source": c})
            else:
                clips.append(c)

        # 解析 corrections
        corrections = []
        for c in item.get("corrections", []):
            corrections.append(Correction(
                time=c["time"],
                text=c["text"],
                y=c.get("y", 890),
                height=c.get("height", 110),
                font_size=c.get("font_size", 36),
            ))

        # 解析 bgm_envelope
        envelope = []
        for e in item.get("bgm_envelope", []):
            envelope.append(BGMEnvelope(
                time=e["time"],
                volume=e.get("volume", 1.0),
                lowpass=e.get("lowpass", 0),
                fade_out=e.get("fade_out", 0),
            ))

        from .postprocess import AssemblyConfig as AC
        asm = AC(
            id=item["id"],
            clips=clips,
            voiceover=item.get("voiceover", ""),
            bgm=item.get("bgm", ""),
            bgm_volume=item.get("bgm_volume", 1.5),
            bgm_envelope=envelope,
            font=item.get("font", "assets/NotoSansSC-Bold.otf"),
            font_size=item.get("font_size", 36),
            corrections=corrections,
            logo=item.get("logo", {}),
            output=item.get("output", ""),
        )

        process_assembly(
            asm, assets_root, output_dir,
            ffmpeg=cfg.ffmpeg.ffmpeg,
            ffprobe=cfg.ffmpeg.ffprobe,
            work_dir=work_dir,
        )


# ── 素材同步辅助 ──────────────────────────────────────────
def _import_sync():
    """延迟导入 sync_assets 模块"""
    import importlib.util
    sync_path = Path(__file__).resolve().parent.parent / "scripts" / "sync_assets.py"
    spec = importlib.util.spec_from_file_location("sync_assets", sync_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _find_video_dir(videos_root, video_id):
    """在 videos/ 下查找匹配目录（支持日期前缀）"""
    if not videos_root.exists():
        return None
    for entry in videos_root.iterdir():
        if not entry.is_dir():
            continue
        if entry.name == video_id:
            return entry
        stripped = re.sub(r'^\d{8}\s+', '', entry.name)
        if stripped == video_id:
            return entry
    return None


def _find_assembly_entry(cfg, video_name):
    """在 config.yaml 的 assembly 段中查找匹配的视频"""
    for item in cfg.assembly:
        if item.get("id") == video_name:
            return item
    # 模糊匹配
    for item in cfg.assembly:
        if video_name in item.get("id", ""):
            return item
    return None


# ── CLI ─────────────────────────────────────────────────
def main():
    import argparse

    parser = argparse.ArgumentParser(description="Share Talk -> Video Builder")
    sub = parser.add_subparsers(dest="command")

    # 默认命令（pipeline: 文稿→视频）
    parser.add_argument("--config", type=str, default=None, help="config.yaml路径")
    parser.add_argument("--step", type=int, choices=[1, 2, 3, 4], default=None,
                        help="只执行指定步骤: 1=解析 2=音频 3=截图 4=组装")
    parser.add_argument("--provider", type=str, default=None,
                        help="覆盖音频提供者: edge_tts | external")

    # assemble 子命令（片段→成品）
    asm_parser = sub.add_parser("assemble",
        help="片段后期合成（裁剪+拼接+字幕修正+logo+BGM）")
    asm_parser.add_argument("--config", type=str, default=None, help="config.yaml路径")

    # pipeline 子命令（全流程）
    pipe_parser = sub.add_parser("pipeline",
        help="全流程：文稿→片段→成品")
    pipe_parser.add_argument("--config", type=str, default=None, help="config.yaml路径")
    pipe_parser.add_argument("--provider", type=str, default=None,
                             help="覆盖音频提供者: edge_tts | external")

    # build 子命令（统一构建入口）
    build_parser = sub.add_parser("build",
        help="构建视频：自动判断类型（pipeline/assemble/node）")
    build_parser.add_argument("name", type=str, help="视频名称")
    build_parser.add_argument("--config", type=str, default=None, help="config.yaml路径")
    build_parser.add_argument("--backend", type=str, choices=["node", "python"],
                              default=None, help="强制指定后端: node | python")
    build_parser.add_argument("--provider", type=str, default=None,
                              help="覆盖音频提供者（仅 pipeline 模式）")

    # sync 子命令（素材同步）
    sub.add_parser("sync", help="自动同步素材并生成 build-config.json")

    # list 子命令（列出可构建视频）
    sub.add_parser("list", help="列出所有可构建视频")

    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent

    # ── build 子命令 ────────────────────────────────────
    if args.command == "build":
        cfg_path = Path(args.config) if args.config else None
        cfg = load_config(cfg_path)
        video_name = args.name

        # 先同步素材
        sync_mod = _import_sync()
        print("[Sync] 同步素材...")
        yaml_config = sync_mod.load_yaml(project_root / "config.yaml")
        sync_mod.sync_assets(config=yaml_config, project_root=project_root,
                             video_filter=video_name)

        # --backend node：调用 build.cjs
        if args.backend == "node":
            build_cjs = project_root / "hyperframes" / "build.cjs"
            print(f"\n[Node] 构建: {video_name}")
            r = subprocess.run(
                ["node", str(build_cjs), video_name],
                cwd=str(project_root / "hyperframes"),
                encoding="utf-8", errors="replace",
            )
            sys.exit(r.returncode)

        # 自动判断类型
        if cfg.speech_script and Path(project_root / cfg.speech_script).exists():
            # pipeline 模式（文稿→视频）
            if args.provider:
                cfg.audio.provider = args.provider
            paths = resolve_paths(cfg, project_root)
            print("=" * 50)
            print(f"  Pipeline Mode: {video_name}")
            print("=" * 50)
            segments = parse_speech(paths["speech"])
            save_segments(segments, paths["audio_dir"])
            provider = create_audio_provider(cfg)
            generate_audio_for_segments(segments, provider, paths["audio_dir"])
            max_page = max(seg.page for seg in segments)
            capture_and_resize_slides(cfg, paths, max_page)
            parts = cfg.parts
            if not parts:
                mid = max_page // 2
                parts = [
                    PartConfig(name="上期", start_page=1, end_page=mid),
                    PartConfig(name="下期", start_page=mid + 1, end_page=max_page),
                ]
            for part in parts:
                pages = list(range(part.start_page, part.end_page + 1))
                assemble_part(part.name, pages, paths, cfg)
            run_assembly(cfg, project_root)
        else:
            # assemble 模式（片段→成品）
            entry = _find_assembly_entry(cfg, video_name)
            if entry:
                cfg.assembly = [entry]
                print("=" * 50)
                print(f"  Assembly Mode: {video_name}")
                print(f"  FFmpeg: {cfg.ffmpeg.ffmpeg}")
                print("=" * 50)
                run_assembly(cfg, project_root)
            else:
                print(f"未找到视频 '{video_name}' 的配置")
                print("请在 config.yaml 的 assembly 或 node_assembly 段中添加")
                sys.exit(1)

        print("\nDone!")
        return

    # ── sync 子命令 ─────────────────────────────────────
    if args.command == "sync":
        sync_mod = _import_sync()
        sync_mod.sync_assets(project_root=project_root)
        print("\nDone!")
        return

    # ── list 子命令 ─────────────────────────────────────
    if args.command == "list":
        cfg_path = Path(args.config) if getattr(args, "config", None) else None
        cfg = load_config(cfg_path)
        videos_root = project_root / "videos"

        print("=" * 50)
        print("  可构建视频列表")
        print("=" * 50)

        seen = set()

        # assembly 段（Python线）
        if cfg.assembly:
            print("\n[assembly] (Python线)")
            for item in cfg.assembly:
                vid = item.get("id", "?")
                has_dir = _find_video_dir(videos_root, vid) is not None
                status = "✓" if has_dir else "✗ 无素材目录"
                print(f"  {vid:12s}  {status}")
                seen.add(vid)

        # node_assembly 段（Node线）
        import yaml
        raw = {}
        yaml_path = project_root / "config.yaml"
        if yaml_path.exists():
            with open(yaml_path, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
        node_asm = raw.get("node_assembly", {})
        node_videos = node_asm.get("videos", [])
        if node_videos:
            print("\n[node_assembly] (Node线)")
            for v in node_videos:
                vid = v.get("id", "?")
                has_dir = _find_video_dir(videos_root, vid) is not None
                status = "✓" if has_dir else "✗ 无素材目录"
                print(f"  {vid:12s}  {status}")
                seen.add(vid)

        # videos/ 目录中未在配置里的
        if videos_root.exists():
            orphan = []
            for entry in sorted(videos_root.iterdir()):
                if not entry.is_dir():
                    continue
                stripped = re.sub(r'^\d{8}\s+', '', entry.name)
                if stripped not in seen and entry.name not in seen:
                    orphan.append(entry.name)
            if orphan:
                print("\n[未配置]")
                for name in orphan:
                    print(f"  {name}")

        print()
        return

    # ── 原有命令：assemble ──────────────────────────────
    if args.command == "assemble":
        cfg_path = Path(args.config) if getattr(args, "config", None) else None
        cfg = load_config(cfg_path)
        print("=" * 50)
        print(f"  Assembly Mode (Clip -> Final)")
        print(f"  FFmpeg: {cfg.ffmpeg.ffmpeg}")
        print("=" * 50)
        run_assembly(cfg, project_root)
        print("\nDone!")
        return

    # ── 原有命令：pipeline ──────────────────────────────
    if args.command == "pipeline":
        cfg_path = Path(args.config) if getattr(args, "config", None) else None
        cfg = load_config(cfg_path)
        if getattr(args, "provider", None):
            cfg.audio.provider = args.provider
        paths = resolve_paths(cfg, project_root)
        print("=" * 50)
        print(f"  Full Pipeline Mode")
        print(f"  Resolution: {cfg.resolution.width}x{cfg.resolution.height}")
        print("=" * 50)
        args_step = None
    else:
        # 默认模式
        cfg_path = Path(args.config) if getattr(args, "config", None) else None
        cfg = load_config(cfg_path)
        if getattr(args, "provider", None):
            cfg.audio.provider = args.provider
        if hasattr(args, "step"):
            args_step = args.step
        else:
            args_step = None

    paths = resolve_paths(cfg, project_root)

    if args.command != "pipeline":
        print("=" * 50)
        print(f"  Share Talk -> Video Builder")
        print(f"  Resolution: {cfg.resolution.width}x{cfg.resolution.height}")
        print(f"  Audio: {cfg.audio.provider}")
        print(f"  FFmpeg: {cfg.ffmpeg.ffmpeg}")
        print("=" * 50)

    # Step 1: Parse speech
    segments = []
    if args_step is None or args_step == 1:
        print(f"\n[Step 1] Parsing: {paths['speech'].name}")
        segments = parse_speech(paths["speech"])
        save_segments(segments, paths["audio_dir"])
        print(f"  Parsed {len(segments)} segments")
        for seg in segments:
            print(f"    p{seg.page:02d} [{seg.title}] {len(seg.text)} chars")

    # Step 2: Generate audio
    if args_step is None or args_step == 2:
        if not segments:
            segments = parse_speech(paths["speech"])
        provider = create_audio_provider(cfg)
        generate_audio_for_segments(segments, provider, paths["audio_dir"])

    # Step 3: Capture & resize slides
    if args_step is None or args_step == 3:
        if not segments:
            segments = parse_speech(paths["speech"])
        max_page = max(seg.page for seg in segments)
        capture_and_resize_slides(cfg, paths, max_page)

    # Step 4: Assemble videos
    if args_step is None or args_step == 4:
        if not segments:
            segments = parse_speech(paths["speech"])

        parts = cfg.parts
        if not parts:
            max_page = max(seg.page for seg in segments)
            mid = max_page // 2
            parts = [
                PartConfig(name="上期", start_page=1, end_page=mid),
                PartConfig(name="下期", start_page=mid + 1, end_page=max_page),
            ]

        for part in parts:
            pages = list(range(part.start_page, part.end_page + 1))
            assemble_part(part.name, pages, paths, cfg)

    # Pipeline mode: also run assembly
    if args.command == "pipeline":
        run_assembly(cfg, project_root)

    print("\nDone!")


if __name__ == "__main__":
    main()
