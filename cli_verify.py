"""Phase 2 CLI verification script.

Verifies:
1. Unified path resolution (app_dir, output_dir, manifest_path, bundled ffmpeg).
2. Full official website scraping (all operators + skins + images + 3D videos).
3. Local manifest.json persistence and diff detection (including simulated new operator & new skin).
4. Actual downloading of 1 operator with skins (perlica / 佩丽卡) into ./output/.
5. Deduplication skip on second run.
6. Transparent video synthesis via bundled FFmpeg on a downloaded 3D video.
"""

from __future__ import annotations

import argparse
import copy
import subprocess
import sys
from pathlib import Path

from core.downloader import DownloadOptions
from core.manifest import ManifestManager
from core.models import AssetType
from core.paths import get_app_dir, get_manifest_path, get_output_dir, resolve_ffmpeg_exe
from core.service import EndfieldService
from core.video_processor import synthesize_transparent_video


def print_tree(root: Path, prefix: str = "") -> None:
    entries = sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name))
    for i, entry in enumerate(entries):
        connector = "└── " if i == len(entries) - 1 else "├── "
        if entry.is_file():
            size_mb = entry.stat().st_size / 1024 / 1024
            print(f"{prefix}{connector}{entry.name} ({size_mb:.2f} MB)")
        else:
            print(f"{prefix}{connector}{entry.name}/")
            extension = "    " if i == len(entries) - 1 else "│   "
            print_tree(entry, prefix + extension)


def main() -> int:
    parser = argparse.ArgumentParser(description="Endfield Operator Asset Downloader CLI Verifier")
    parser.add_argument("--operator", default="perlica", help="Target operator key (default: perlica)")
    parser.add_argument("--appearance", default="all", help="Appearance mode: default | all | <skin_key>")
    parser.add_argument("--with-transparent", action="store_true", help="Synthesize transparent WebM for skin idle video")
    parser.add_argument("--all-transparent", action="store_true", help="Synthesize transparent WebM for ALL downloaded 3D videos")
    args = parser.parse_args()

    print("=== 1. 路径解析与环境检查 ===")
    print(f"app_dir      : {get_app_dir()}")
    print(f"output_dir   : {get_output_dir()}")
    print(f"manifest_path: {get_manifest_path()}")
    ffmpeg_exe = resolve_ffmpeg_exe()
    print(f"ffmpeg_exe   : {ffmpeg_exe}")

    service = EndfieldService()

    print("\n=== 2. 官网全量抓取与缓存比对 ===")
    sync = service.sync_catalog(on_status=lambda msg: print(f"  [Scraper] {msg}"))
    ops = sync.operators
    print(f"总干员数: {len(ops)}")
    missing_enter = [o.key for o in ops if not o.video_enter_url]
    missing_idle = [o.key for o in ops if not o.video_idle_url]
    missing_illust = [o.key for o in ops if not o.illust_url]
    missing_portrait = [o.key for o in ops if not o.portrait_url]
    missing_avatar = [o.key for o in ops if not o.avatar_url]
    print(
        f"缺失检查: illust={missing_illust}, portrait={missing_portrait}, "
        f"avatar={missing_avatar}, video_enter={missing_enter}, video_idle={missing_idle}"
    )
    print(f"本次比对结果: {sync.diff.summary_text()}")

    # Simulated diff test: remove 1 operator and 1 skin from a copy of current catalog
    sim_prev = copy.deepcopy(ops)
    sim_prev = [o for o in sim_prev if o.key != "warfarin"]
    for o in sim_prev:
        if o.key == "perlica":
            o.skins = []
    sim_diff = ManifestManager.diff(sim_prev, ops)
    print(f"模拟增量比对测试: {sim_diff.summary_text()}")
    assert len(sim_diff.new_operators) == 1 and sim_diff.new_operators[0].key == "warfarin"
    assert any(op.key == "perlica" and sk.skin_id == "anniversary" for op, sk in sim_diff.new_skins)

    target_op = next((o for o in ops if o.key == args.operator), None)
    if target_op is None:
        print(f"未找到干员 key={args.operator}", file=sys.stderr)
        return 1

    print(f"\n=== 3. 实测下载干员：{target_op.display_label} (appearance={args.appearance}) ===")
    options = DownloadOptions(
        include_illust=True,
        include_video_3d=True,
        include_portrait=True,
        include_avatar=True,
        synthesize_transparent_video=args.all_transparent,
    )

    last_pct = -1

    def on_progress(idx: int, total: int, task, done: int, total_bytes: int) -> None:
        nonlocal last_pct
        if total_bytes > 0:
            pct = int(done * 100 / total_bytes)
            if pct == 100 or pct - last_pct >= 25:
                last_pct = pct
                print(f"    进度 [{idx}/{total}] {Path(task.relative_path).name}: {pct}%")

    results = service.download_operator(
        target_op,
        appearance_mode=args.appearance,
        options=options,
        on_progress=on_progress,
        on_log=lambda msg: print(f"  [Downloader] {msg}"),
    )

    failed = [r for r in results if r.status == "failed"]
    print(f"下载汇总: 成功/跳过 {len(results) - len(failed)}/{len(results)}，失败 {len(failed)}")
    if failed:
        for f in failed:
            print(f"  失败项: {f.task.relative_path} -> {f.error}")
        return 1

    print("\n=== 4. 二次运行去重跳过验证 ===")
    results_2 = service.download_operator(
        target_op,
        appearance_mode=args.appearance,
        options=DownloadOptions(include_illust=True, include_video_3d=True, include_portrait=True, include_avatar=True),
        on_log=lambda msg: print(f"  [Downloader] {msg}"),
    )
    assert all(r.status == "skipped" for r in results_2), "二次运行应全部命中去重跳过！"

    if args.with_transparent and not args.all_transparent:
        # Test transparent synthesis on the smallest downloaded 3D video (skin idle)
        vid_results = [
            r for r in results
            if r.task.asset_type in (AssetType.VIDEO_IDLE, AssetType.VIDEO_ENTER)
        ]
        vid_results.sort(key=lambda r: r.bytes_size)
        if vid_results:
            sample_mp4 = vid_results[0].target_path
            print(f"\n=== 5. FFmpeg 透明视频合成验证 ({sample_mp4.name}) ===")
            webm_path = synthesize_transparent_video(
                sample_mp4,
                on_log=lambda msg: print(f"  [VideoProc] {msg}"),
            )
            if ffmpeg_exe:
                probe = subprocess.run(
                    [ffmpeg_exe, "-i", str(webm_path)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                for line in probe.stderr.splitlines():
                    if "Video:" in line or "alpha_mode" in line or "Duration:" in line:
                        print(f"  [FFmpeg Probe] {line.strip()}")

    print("\n=== 6. 生成的 output/ 目录树 ===")
    print("output/")
    print_tree(get_output_dir())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
