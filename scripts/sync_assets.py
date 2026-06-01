# -*- coding: utf-8 -*-
"""素材自动同步脚本

功能：
  1. 从 videos/ 创建 junction/hardlink 到 hyperframes/assets/
  2. 从 config.yaml 的 node_assembly 段生成 hyperframes/build-config.json

用法:
  python scripts/sync_assets.py          # 同步所有视频
  python scripts/sync_assets.py 视频名    # 同步指定视频
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def load_yaml(path):
    """读取 config.yaml（依赖 PyYAML）"""
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def find_video_dir(videos_root, video_id):
    """在 videos/ 下查找匹配的目录，支持日期前缀模糊匹配

    匹配规则：
      - 精确匹配：目录名 == video_id
      - 去前缀匹配：re.sub(r'^\d{8}\s+', '', dirname) == video_id
    """
    if not videos_root.exists():
        return None

    for entry in videos_root.iterdir():
        if not entry.is_dir():
            continue
        name = entry.name
        if name == video_id:
            return entry
        stripped = re.sub(r'^\d{8}\s+', '', name)
        if stripped == video_id:
            return entry
    return None


def create_junction(target, link):
    """创建目录 junction（Windows mklink /J）"""
    # os.lstat 不跟踪链接，可用于检测已存在的 junction（即使目标失效）
    try:
        os.lstat(str(link))
        link_exists = True
    except OSError:
        link_exists = False

    if link_exists:
        if _is_junction(link):
            # 已存在 junction，检查目标是否一致
            try:
                raw_target = os.readlink(str(link))
                # 去除 Windows \\?\ 前缀再比较
                if raw_target.startswith("\\\\?\\"):
                    raw_target = raw_target[4:]
                existing = Path(raw_target).resolve()
                if existing == target.resolve():
                    return False  # 已存在且一致
            except OSError:
                pass
            # 不一致则删除重建
            subprocess.run(["cmd", "/c", "rmdir", str(link)],
                           capture_output=True)
        else:
            print(f"  WARN: {link} 已存在且非链接，跳过")
            return False

    # 使用 mklink /J 创建 junction
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        print(f"  FAIL: junction {link} -> {target}: {result.stderr.strip()}")
        return False
    return True


def create_hardlink(source, link):
    """创建硬链接"""
    if link.exists():
        # 已存在，检查是否为同一文件
        try:
            if link.stat().st_ino == source.stat().st_ino:
                return False
        except (OSError, AttributeError):
            pass
        # 不一致则删除重建
        link.unlink()

    try:
        os.link(str(source), str(link))
        return True
    except OSError as e:
        print(f"  FAIL: hardlink {link} -> {source}: {e}")
        return False


def _is_junction(path):
    """检查路径是否为 junction（通过 os.readlink 检测）"""
    try:
        target = os.readlink(str(path))
        return target != str(path)
    except OSError:
        return False


def sync_video_assets(video_id, video_dir, assets_root):
    """同步单个视频的素材到 hyperframes/assets/"""
    asset_dir = assets_root / video_id
    asset_dir.mkdir(parents=True, exist_ok=True)
    synced = []

    # 同步 clips/ 目录
    clips_src = video_dir / "clips"
    if clips_src.is_dir():
        clips_link = asset_dir / "clips"
        if create_junction(clips_src, clips_link):
            synced.append(f"clips/ -> {clips_src}")
            print(f"  [Junction] {clips_link} -> {clips_src}")
        else:
            print(f"  [Skip] clips/ 已存在")

    # 同步 bgm.mp3
    bgm_src = video_dir / "bgm.mp3"
    if bgm_src.is_file():
        bgm_link = asset_dir / "bgm.mp3"
        if create_hardlink(bgm_src, bgm_link):
            synced.append(f"bgm.mp3 -> {bgm_src}")
            print(f"  [Hardlink] {bgm_link} -> {bgm_src}")
        else:
            print(f"  [Skip] bgm.mp3 已存在")

    return synced


# ── 共享资源同步（font/logo）───────────────────────────────

SHARED_RESOURCES = [
    ("shared/font/NotoSansSC-Bold.otf", "NotoSansSC-Bold.otf"),
    ("shared/logo/logo.png", "logo.png"),
]


def sync_shared_resources(project_root, assets_root):
    """将共享资源（字体、logo）硬链接到 hyperframes/assets/"""
    synced = []
    for src_rel, dst_name in SHARED_RESOURCES:
        src = project_root / src_rel
        dst = assets_root / dst_name
        if not src.exists():
            continue
        if create_hardlink(src, dst):
            synced.append(dst_name)
            print(f"  [Hardlink] {dst} -> {src}")
    return synced


def generate_build_config(config, project_root):
    """从 config.yaml 的 node_assembly 段生成 hyperframes/build-config.json"""
    node_assembly = config.get("node_assembly")
    if not node_assembly:
        print("  [Config] config.yaml 中无 node_assembly 段，跳过生成 build-config.json")
        return False

    build_config_path = project_root / "hyperframes" / "build-config.json"

    # 直接输出 node_assembly 段的 JSON（字段名已是 camelCase，兼容 build.cjs）
    output = {
        "defaults": node_assembly.get("defaults", {}),
        "videos": node_assembly.get("videos", []),
    }

    # 注入 ffmpeg 配置（build.cjs 可从此读取）
    ffmpeg_cfg = config.get("ffmpeg", {})
    if ffmpeg_cfg:
        output["ffmpeg"] = {
            "ffmpeg": ffmpeg_cfg.get("ffmpeg", "D:/ffmpeg/bin/ffmpeg.exe"),
            "ffprobe": ffmpeg_cfg.get("ffprobe", "D:/ffmpeg/bin/ffprobe.exe"),
        }

    with open(build_config_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"  [Config] 已生成 {build_config_path}")
    return True


def sync_assets(config=None, project_root=None, video_filter=None):
    """主入口：同步所有视频素材

    Args:
        config: config.yaml 解析结果（dict），None 时自动加载
        project_root: 项目根目录，None 时自动检测
        video_filter: 只同步指定视频名，None 时同步全部
    """
    if project_root is None:
        project_root = Path(__file__).resolve().parent.parent
    project_root = Path(project_root)

    if config is None:
        config = load_yaml(project_root / "config.yaml")

    videos_root = project_root / "videos"
    assets_root = project_root / "hyperframes" / "assets"
    assets_root.mkdir(parents=True, exist_ok=True)

    # 收集需要同步的视频 ID（从 assembly + node_assembly）
    video_ids = set()
    for section in ("assembly", "node_assembly"):
        section_data = config.get(section)
        if not section_data:
            continue
        if section == "node_assembly":
            # node_assembly.videos 是列表
            for v in section_data.get("videos", []):
                if "id" in v:
                    video_ids.add(v["id"])
        else:
            # assembly 直接是列表
            for item in section_data:
                if "id" in item:
                    video_ids.add(item["id"])

    if video_filter:
        video_ids = {vid for vid in video_ids if video_filter in vid}
        if not video_ids:
            print(f"  未找到匹配 '{video_filter}' 的视频配置")
            return

    print(f"=" * 50)
    print(f"  素材同步")
    print(f"  视频数: {len(video_ids)}")
    print(f"  源目录: {videos_root}")
    print(f"  目标:   {assets_root}")
    print(f"=" * 50)

    # 同步共享资源（字体、logo）
    print(f"\n[共享资源]")
    shared_synced = sync_shared_resources(project_root, assets_root)
    total_synced = len(shared_synced)

    for vid in sorted(video_ids):
        print(f"\n[{vid}]")
        video_dir = find_video_dir(videos_root, vid)
        if video_dir is None:
            print(f"  WARN: videos/ 下未找到匹配 '{vid}' 的目录，跳过")
            continue

        synced = sync_video_assets(vid, video_dir, assets_root)
        total_synced += len(synced)
        if not synced:
            print(f"  所有素材已同步")

    # 生成 build-config.json
    print(f"\n[build-config.json]")
    generate_build_config(config, project_root)

    print(f"\n完成: 同步了 {total_synced} 项素材")
    return total_synced


if __name__ == "__main__":
    video_arg = sys.argv[1] if len(sys.argv) > 1 else None
    sync_assets(video_filter=video_arg)
