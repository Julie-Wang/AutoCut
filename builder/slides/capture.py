# -*- coding: utf-8 -*-
"""幻灯片截图 — 从HTML演示文稿截取幻灯片并适配目标分辨率"""
import subprocess
from pathlib import Path

from PIL import Image

# screenshot.cjs 所在目录（与capture.py同级）
_SCRIPT_DIR = Path(__file__).parent
_CJS = _SCRIPT_DIR / "screenshot.cjs"


def capture_slides(html_path: Path, output_dir: Path,
                   chrome_path: str, count: int = 12,
                   viewport_w: int = 1280, viewport_h: int = 720,
                   work_dir: Path = None) -> list[Path]:
    """截图HTML演示文稿的每一页

    Args:
        html_path: HTML演示文稿路径
        output_dir: 截图输出目录
        chrome_path: Chrome可执行文件路径
        count: 截图数量
        viewport_w/viewport_h: 浏览器视口尺寸
        work_dir: Node.js工作目录（需包含node_modules/puppeteer-core）
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    # 检查是否已有足够截图
    existing = sorted(output_dir.glob("slide_[0-9][0-9].png"))
    if len(existing) >= count:
        print(f"  {count} slides already exist, skip")
        return existing[:count]

    # 工作目录默认为项目根（screenshot.cjs 的上级两级）
    if work_dir is None:
        # 尝试在 xiaomuzhi-video 目录下运行（有 node_modules）
        candidate = _SCRIPT_DIR.parent.parent / "hyperframes"
        if (candidate / "node_modules").exists():
            work_dir = candidate
        else:
            work_dir = _SCRIPT_DIR.parent  # 项目根

    args = [
        "node", str(_CJS),
        "--chrome", chrome_path,
        "--html", str(html_path.resolve()),
        "--out", str(output_dir.resolve()),
        "--count", str(count),
        "--width", str(viewport_w),
        "--height", str(viewport_h),
    ]

    print(f"  Capturing {count} slides...")
    r = subprocess.run(args, capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                        cwd=str(work_dir))
    if r.returncode != 0:
        raise RuntimeError(f"Slide capture failed:\n{r.stderr}")

    slides = sorted(output_dir.glob("slide_*.png"))
    if len(slides) < count:
        raise RuntimeError(f"Expected {count} slides, got {len(slides)}")
    return slides[:count]


def resize_slides(slides: list[Path], output_dir: Path,
                  width: int, height: int) -> list[Path]:
    """将截图缩放到目标分辨率"""
    output_dir.mkdir(parents=True, exist_ok=True)
    result = []

    for slide in slides:
        out = output_dir / slide.name
        if out.exists():
            result.append(out)
            continue

        img = Image.open(slide)
        resized = img.resize((width, height), Image.LANCZOS)
        resized.save(str(out), quality=95)
        result.append(out)
        print(f"    {slide.name}: {img.size[0]}x{img.size[1]} -> {width}x{height}")

    return result
