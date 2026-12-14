# fast-pushin

Render a smooth push-in (or pull-out) video from a still image quickly,
without FFmpeg's `zoompan`.

`zoompan` is the filter everyone reaches for first, and on a modest machine
a three-second clip can take many minutes and still jitter, because it
rounds the crop window to whole source pixels. This tool uses a simpler
route that short-video editors actually need:

1. scale the image up once, enough to cover the output at full zoom;
2. re-scale it frame by frame with `scale`'s `eval=frame` (FFmpeg evaluates
   crop width/height only once, so an animated crop window silently does
   nothing);
3. crop a fixed output window from each frame.

No per-frame resampling of the whole source, no jitter, and a 3-second
1080×1920 clip renders in well under a minute on a 1.5-CPU VM.

## Requirements

- Python 3.10+
- `ffmpeg` and `ffprobe` on your PATH

## Install

```bash
pip install .
```

Or run it straight from a checkout:

```bash
PYTHONPATH=src python3 -m fast_pushin.cli --help
```

## Usage

A three-second vertical push-in, the common short-video hook:

```bash
fast-pushin photo.jpg hook.mp4
```

That defaults to 1080×1920, 30 fps, 3 seconds and a 1.5× zoom. The zoom
default is deliberate: a 12% push over three seconds looks like a still
frame on a phone. If the camera is supposed to move, let it move.

More options:

```bash
# Horizontal pull-out, slower, linear motion
fast-pushin photo.jpg wide.mp4 --size 1920x1080 --duration 5 --reverse --easing linear

# Push toward a subject in the upper third instead of the centre
fast-pushin product.jpg clip.mp4 --focus-y 0.33 --zoom 1.8
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--duration` | `3` | Clip length in seconds |
| `--fps` | `30` | Frames per second |
| `--size` | `1080x1920` | Output width × height (even numbers) |
| `--zoom` | `1.5` | Total zoom factor, must be above 1 |
| `--easing` | `smooth` | `smooth` (smoothstep) or `linear` |
| `--reverse` | off | Pull out instead of pushing in |
| `--focus-x` / `--focus-y` | `0.5` | Focus point, 0–1, kept in frame |
| `--crf` | `18` | H.264 quality, lower is better |
| `--overwrite` | off | Replace an existing output |

## Notes

- The source is centre-cropped to the output aspect ratio; use the focus
  options when the subject is off-centre.
- Start from the largest image you have. The tool will upscale if it must,
  but upscaling invents no detail.
- Output is H.264, `yuv420p`, with `+faststart`, ready for phones and
  short-video platforms.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

## License

MIT
