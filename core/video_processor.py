"""FFmpeg-based side-by-side (RGB + Alpha mask) transparent video synthesizer.

Endfield 3D operator videos are 3840x1080 side-by-side MP4:
- Left half  (1920x1080): RGB color frames
- Right half (1920x1080): Grayscale alpha matte

This module merges them into a standard alpha-channel WebM (VP9, yuva420p) video
using a bundled FFmpeg binary resolved via core.paths.resolve_ffmpeg_exe().
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Callable

from core.paths import resolve_ffmpeg_exe

LogCallback = Callable[[str], None]


class VideoProcessError(RuntimeError):
    """Raised when FFmpeg is missing or transcoding fails."""


def is_ffmpeg_available() -> bool:
    return resolve_ffmpeg_exe() is not None


def synthesize_transparent_video(
    input_mp4: Path,
    output_path: Path | None = None,
    overwrite: bool = False,
    on_log: LogCallback | None = None,
) -> Path:
    """Convert a 3840x1080 side-by-side RGB+Alpha MP4 into a transparent WebM (VP9 yuva420p).

    If output_path already exists and overwrite=False, returns it directly without re-encoding.
    """
    ffmpeg_exe = resolve_ffmpeg_exe()
    if not ffmpeg_exe:
        raise VideoProcessError(
            "未找到可用的 FFmpeg 可执行文件。请安装 imageio-ffmpeg 或将 ffmpeg.exe 放置于程序同级目录。"
        )

    if not input_mp4.is_file():
        raise VideoProcessError(f"输入视频不存在：{input_mp4}")

    target = output_path or input_mp4.with_name(f"{input_mp4.stem}_transparent.webm")
    if target.is_file() and target.stat().st_size > 0 and not overwrite:
        if on_log:
            on_log(f"透明视频已存在，跳过合成：{target.name}")
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_name(f"{target.stem}.tmp{target.suffix}")

    filter_complex = (
        "[0:v]crop=iw/2:ih:0:0[rgb];"
        "[0:v]crop=iw/2:ih:iw/2:0,format=gray[alpha];"
        "[rgb][alpha]alphamerge[out]"
    )

    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(input_mp4),
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-c:v",
        "libvpx-vp9",
        "-pix_fmt",
        "yuva420p",
        "-crf",
        "24",
        "-b:v",
        "0",
        "-auto-alt-ref",
        "0",
        "-deadline",
        "good",
        "-cpu-used",
        "4",
        "-row-mt",
        "1",
        "-an",
        str(tmp_target),
    ]

    if on_log:
        on_log(f"正在合成透明视频（VP9 Alpha）：{target.name} ...")

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )

    if proc.returncode != 0 or not tmp_target.is_file() or tmp_target.stat().st_size == 0:
        tmp_target.unlink(missing_ok=True)
        tail = "\n".join(proc.stderr.splitlines()[-10:])
        raise VideoProcessError(f"FFmpeg 合成失败 (exit={proc.returncode}):\n{tail}")

    tmp_target.replace(target)
    if on_log:
        size_mb = target.stat().st_size / 1024 / 1024
        on_log(f"透明视频合成完成：{target.name} ({size_mb:.2f} MB)")
    return target


def synthesize_background_video(
    input_mp4: Path,
    background_image: Path,
    output_path: Path | None = None,
    overwrite: bool = False,
    on_log: LogCallback | None = None,
) -> Path:
    """Composite a 3840x1080 side-by-side RGB+Alpha MP4 onto a static 1920x1080 background image.

    Outputs a high-quality H.264 MP4 (yuv420p) playable on all standard players and editors.
    """
    ffmpeg_exe = resolve_ffmpeg_exe()
    if not ffmpeg_exe:
        raise VideoProcessError(
            "未找到可用的 FFmpeg 可执行文件。请安装 imageio-ffmpeg 或将 ffmpeg.exe 放置于程序同级目录。"
        )

    if not input_mp4.is_file():
        raise VideoProcessError(f"输入视频不存在：{input_mp4}")
    if not background_image.is_file():
        raise VideoProcessError(f"背景图片不存在：{background_image}")

    target = output_path or input_mp4.with_name(f"{input_mp4.stem}_contour.mp4")
    if target.is_file() and target.stat().st_size > 0 and not overwrite:
        if on_log:
            on_log(f"等高线背景视频已存在，跳过合成：{target.name}")
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_name(f"{target.stem}.tmp{target.suffix}")

    filter_complex = (
        "[0:v]crop=iw/2:ih:0:0[rgb];"
        "[0:v]crop=iw/2:ih:iw/2:0,format=gray[alpha];"
        "[rgb][alpha]alphamerge[fg];"
        "[1:v]scale=1920:1080[bg];"
        "[bg][fg]overlay=0:0:shortest=1,format=yuv420p[out]"
    )

    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(input_mp4),
        "-loop",
        "1",
        "-i",
        str(background_image),
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-an",
        str(tmp_target),
    ]

    if on_log:
        on_log(f"正在合成等高线背景视频（H.264 MP4）：{target.name} ...")

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )

    if proc.returncode != 0 or not tmp_target.is_file() or tmp_target.stat().st_size == 0:
        tmp_target.unlink(missing_ok=True)
        tail = "\n".join(proc.stderr.splitlines()[-10:])
        raise VideoProcessError(f"FFmpeg 合成背景视频失败 (exit={proc.returncode}):\n{tail}")

    tmp_target.replace(target)
    if on_log:
        size_mb = target.stat().st_size / 1024 / 1024
        on_log(f"等高线背景视频合成完成：{target.name} ({size_mb:.2f} MB)")
    return target
