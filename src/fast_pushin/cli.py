"""Fast push-in / pull-out videos from a still image.

FFmpeg's ``zoompan`` filter is the usual way to animate a still image, but
it can be extremely slow and often jitters because it rounds the crop
window to whole source pixels.  ``fast-pushin`` takes a different route:
scale the image once to cover the output at full zoom, re-scale it frame
by frame with ``scale``'s ``eval=frame``, and crop a fixed output window.  A three-second 1080x1920 clip renders in well under a minute on a small VM.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path


def _even(value: float) -> int:
    """Round up to the nearest even integer (H.264 needs even sizes)."""
    n = int(math.ceil(value))
    return n + (n % 2)


def cover_size(src_w: int, src_h: int, out_w: int, out_h: int, zoom: float) -> tuple[int, int]:
    """Smallest even size with the source aspect that covers out * zoom."""
    if min(src_w, src_h, out_w, out_h) <= 0:
        raise ValueError("dimensions must be positive")
    if zoom <= 1.0:
        raise ValueError("zoom must be greater than 1.0")
    scale = max(out_w * zoom / src_w, out_h * zoom / src_h)
    return _even(src_w * scale), _even(src_h * scale)


def progress_expr(frames: int, easing: str, reverse: bool) -> str:
    """FFmpeg expression for animation progress in [0, 1] from frame ``n``."""
    if frames < 2:
        raise ValueError("need at least 2 frames")
    t = f"(n/{frames - 1})"
    if easing == "smooth":
        t = f"({t}*{t}*(3-2*{t}))"
    elif easing != "linear":
        raise ValueError(f"unknown easing: {easing}")
    return f"(1-{t})" if reverse else t


def build_filter(
    src_w: int,
    src_h: int,
    out_w: int = 1080,
    out_h: int = 1920,
    zoom: float = 1.5,
    frames: int = 90,
    easing: str = "smooth",
    reverse: bool = False,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
) -> str:
    """Build the FFmpeg video filter chain for one push-in/pull-out clip."""
    if not (0.0 <= focus_x <= 1.0 and 0.0 <= focus_y <= 1.0):
        raise ValueError("focus values must be between 0 and 1")
    scaled_w, scaled_h = cover_size(src_w, src_h, out_w, out_h, zoom)
    base_w, base_h = _even(out_w * zoom), _even(out_h * zoom)
    p = progress_expr(frames, easing, reverse)
    # FFmpeg evaluates crop width/height only once, so animating the crop
    # window does not work.  ``scale`` with eval=frame does re-evaluate:
    # start with the whole base frame scaled down to the output, end at
    # 1:1 and crop the output window out of it.  No detail is invented
    # and none is thrown away before the final frame.
    factor = f"((1+({zoom}-1)*{p})/{zoom})"
    scale_w = f"trunc({base_w}*{factor}/2)*2"
    scale_h = f"trunc({base_h}*{factor}/2)*2"
    crop_x = f"max(0\\,min(iw-ow\\,iw*{focus_x}-ow/2))"
    crop_y = f"max(0\\,min(ih-oh\\,ih*{focus_y}-oh/2))"
    return (
        f"scale={scaled_w}:{scaled_h}:flags=lanczos,"
        f"crop=w={base_w}:h={base_h}:x='{crop_x}':y='{crop_y}',"
        f"scale=w='{scale_w}':h='{scale_h}':eval=frame:flags=lanczos,"
        f"crop=w={out_w}:h={out_h}:x='{crop_x}':y='{crop_y}',setsar=1"
    )

def probe_size(path: Path) -> tuple[int, int]:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(path),
        ],
        check=True, capture_output=True, text=True,
    ).stdout
    stream = json.loads(out)["streams"][0]
    return int(stream["width"]), int(stream["height"])


def parse_size(text: str) -> tuple[int, int]:
    try:
        w, h = text.lower().split("x", 1)
        size = int(w), int(h)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"size must look like 1080x1920, got {text!r}") from exc
    if min(size) <= 0 or size[0] % 2 or size[1] % 2:
        raise argparse.ArgumentTypeError("width and height must be positive even numbers")
    return size


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fast-pushin",
        description="Render a smooth push-in or pull-out video from a still image, without zoompan.",
    )
    parser.add_argument("image", type=Path, help="input image")
    parser.add_argument("output", type=Path, help="output video, e.g. clip.mp4")
    parser.add_argument("--duration", type=float, default=3.0, help="seconds (default 3)")
    parser.add_argument("--fps", type=int, default=30, help="frames per second (default 30)")
    parser.add_argument("--size", type=parse_size, default=(1080, 1920),
                        help="output size WIDTHxHEIGHT (default 1080x1920)")
    parser.add_argument("--zoom", type=float, default=1.5,
                        help="total zoom factor; 1.5 is a clearly visible push (default 1.5)")
    parser.add_argument("--easing", choices=("smooth", "linear"), default="smooth")
    parser.add_argument("--reverse", action="store_true", help="pull out instead of pushing in")
    parser.add_argument("--focus-x", type=float, default=0.5, help="horizontal focus, 0..1")
    parser.add_argument("--focus-y", type=float, default=0.5, help="vertical focus, 0..1")
    parser.add_argument("--crf", type=int, default=18, help="H.264 quality, lower is better")
    parser.add_argument("--overwrite", action="store_true", help="replace the output if it exists")
    args = parser.parse_args(argv)

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            parser.error(f"{tool} not found on PATH")
    if not args.image.is_file():
        parser.error(f"input image not found: {args.image}")
    if args.duration <= 0 or args.fps <= 0:
        parser.error("duration and fps must be positive")
    if args.output.exists() and not args.overwrite:
        parser.error(f"output exists (use --overwrite): {args.output}")

    frames = max(2, round(args.duration * args.fps))
    src_w, src_h = probe_size(args.image)
    try:
        video_filter = build_filter(
            src_w, src_h, *args.size, zoom=args.zoom, frames=frames,
            easing=args.easing, reverse=args.reverse,
            focus_x=args.focus_x, focus_y=args.focus_y,
        )
    except ValueError as exc:
        parser.error(str(exc))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-y" if args.overwrite else "-n",
        "-loop", "1", "-i", str(args.image),
        "-frames:v", str(frames), "-r", str(args.fps),
        "-vf", video_filter,
        "-c:v", "libx264", "-preset", "medium", "-crf", str(args.crf),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(args.output),
    ]
    result = subprocess.run(cmd)
    if result.returncode:
        print("fast-pushin: ffmpeg failed", file=sys.stderr)
        return result.returncode
    print(f"{args.output}: {args.size[0]}x{args.size[1]}, {frames} frames at {args.fps} fps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
