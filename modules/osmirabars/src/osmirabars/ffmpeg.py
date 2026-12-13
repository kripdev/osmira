"""FFmpeg, the engine of osmirabars (ADR 0029): where it is, which encoders
work on this node, and the command line of each pattern.

FFmpeg is installed separately (not shipped by Osmira). Its path is the
`ffmpeg` setting of the module (`[osmirabars]` in agent.toml), else it is
looked for in PATH.
"""

import functools
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from osmirabars.pattern import Pattern, PatternError

log = logging.getLogger(__name__)

# Known encoders per codec, in the order "auto" prefers them: hardware first.
ENCODERS: dict[str, tuple[str, ...]] = {
    "hevc": ("hevc_nvenc", "hevc_qsv", "hevc_amf", "hevc_vaapi", "libx265"),
    "h264": ("h264_nvenc", "h264_qsv", "h264_amf", "h264_vaapi", "libx264"),
}
SOFTWARE = ("libx265", "libx264")
# VAAPI needs a device; the first render node is the usual one.
VAAPI_DEVICE = "/dev/dri/renderD128"
# A short encode tells whether an encoder really works here.
PROBE_TIMEOUT_S = 20.0
PROBE_SIZE = "1280x720"

# Monospace fonts of the system, tried in this order.
SYSTEM_FONTS = (
    "C:/Windows/Fonts/consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
)

# The flash (and the beep) last two frames, at least 40 ms.
FLASH_FRAMES = 2
FLASH_MIN_S = 0.04


def find_ffmpeg(settings: dict[str, Any], settings_dir: Path) -> list[str] | None:
    """The command that runs FFmpeg, or None when it is not found."""
    given = settings.get("ffmpeg")
    if given:
        path = Path(str(given))
        if not path.is_absolute():
            path = settings_dir / path
        return [str(path)] if path.is_file() else None
    found = shutil.which("ffmpeg")
    return [found] if found else None


def find_font(settings: dict[str, Any], settings_dir: Path) -> str | None:
    """A font file for the text; None: FFmpeg's default font (fontconfig)."""
    given = settings.get("font")
    if given:
        path = Path(str(given))
        if not path.is_absolute():
            path = settings_dir / path
        return str(path) if path.is_file() else None
    return next((font for font in SYSTEM_FONTS if Path(font).is_file()), None)


# --- encoders ------------------------------------------------------------------


def _run(argv: Sequence[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(argv),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        creationflags=_NO_WINDOW,
    )


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows: no console window


def ffmpeg_version(ffmpeg: Sequence[str]) -> str | None:
    """ "9.0.2-essentials_build-www.gyan.dev", or None when FFmpeg does not answer."""
    try:
        result = _run([*ffmpeg, "-hide_banner", "-version"], 10.0)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"ffmpeg version (\S+)", result.stdout)
    return match.group(1) if result.returncode == 0 and match else None


def encoder_works(ffmpeg: Sequence[str], encoder: str) -> bool:
    """One second of a small pattern through this encoder, from this process."""
    argv = [
        *ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        *_device_args(encoder),
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size={PROBE_SIZE}:rate=25",
        "-frames:v",
        "25",
        "-vf",
        _format_filter(encoder),
        "-c:v",
        encoder,
        "-f",
        "null",
        "-",
    ]
    try:
        return _run(argv, PROBE_TIMEOUT_S).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@functools.cache
def _probe(ffmpeg: tuple[str, ...]) -> dict[str, Any]:
    version = ffmpeg_version(ffmpeg)
    if version is None:
        return {"ffmpeg": None, "error": "FFmpeg does not answer", "encoders": _no_encoders()}
    known = [encoder for names in ENCODERS.values() for encoder in names]
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(known)) as pool:
        works = dict(zip(known, pool.map(lambda e: encoder_works(ffmpeg, e), known), strict=True))
    log.info(
        "FFmpeg %s: encoders %s (checked in %.1f s)",
        version,
        ", ".join(e for e in known if works[e]) or "none",
        time.monotonic() - started,
    )
    return {
        "ffmpeg": version,
        "error": None,
        "encoders": {codec: [e for e in names if works[e]] for codec, names in ENCODERS.items()},
    }


def probe(ffmpeg: Sequence[str] | None) -> dict[str, Any]:
    """FFmpeg's version and the encoders that work, per codec (kept once found)."""
    if ffmpeg is None:
        return {"ffmpeg": None, "error": "FFmpeg not found", "encoders": _no_encoders()}
    return _probe(tuple(ffmpeg))


def _no_encoders() -> dict[str, list[str]]:
    return {codec: [] for codec in ENCODERS}


def choose_encoder(codec: str, wanted: str, available: dict[str, list[str]]) -> str:
    """The encoder to use: the one asked if it works here, the first that works for auto."""
    working = available.get(codec, [])
    if wanted == "auto":
        if not working:
            raise PatternError(f"no {codec} encoder works on this node")
        return working[0]
    if wanted not in ENCODERS.get(codec, ()):
        raise PatternError(f"encoder {wanted} is not a known {codec} encoder")
    if wanted not in working:
        raise PatternError(f"encoder {wanted} does not work on this node")
    return wanted


# --- command line ----------------------------------------------------------------


def _device_args(encoder: str) -> list[str]:
    return ["-vaapi_device", VAAPI_DEVICE] if encoder.endswith("_vaapi") else []


def _format_filter(encoder: str) -> str:
    if encoder.endswith("_vaapi"):
        return "format=nv12,hwupload"
    if encoder in SOFTWARE:
        return "format=yuv420p"
    return "format=nv12"


def _encoder_args(encoder: str, fps: int) -> list[str]:
    """Low latency, one key frame per second, no B-frames (as the cameras, ADR 0002)."""
    gop = str(fps)
    if encoder == "libx265":
        params = f"keyint={gop}:min-keyint={gop}:scenecut=0:bframes=0:log-level=error"
        return ["-preset", "ultrafast", "-tune", "zerolatency", "-x265-params", params]
    if encoder == "libx264":
        return ["-preset", "ultrafast", "-tune", "zerolatency", "-g", gop, "-keyint_min", gop,
                "-sc_threshold", "0", "-bf", "0"]  # fmt: skip
    if encoder.endswith("_nvenc"):
        return ["-preset", "p2", "-tune", "ll", "-g", gop, "-bf", "0"]
    if encoder.endswith("_qsv"):
        return ["-preset", "veryfast", "-g", gop, "-bf", "0"]
    if encoder.endswith("_amf"):
        return ["-usage", "ultralowlatency", "-g", gop]
    return ["-g", gop, "-bf", "0"]  # VAAPI


def filter_path(path: str) -> str:
    """A file path as a filter option value (drawtext fontfile, textfile)."""
    return path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def output_url(pattern: Pattern) -> str:
    """SRT URL for FFmpeg (its latency is in microseconds)."""
    out = pattern.output
    options = f"latency={out.latency_ms * 1000}&pkt_size=1316"
    if out.mode == "publish":
        return f"srt://{out.host}:{out.port}?streamid=publish:{out.stream_id}&{options}"
    return f"srt://0.0.0.0:{out.port}?mode=listener&{options}"


def build_command(
    ffmpeg: Sequence[str],
    pattern: Pattern,
    encoder: str,
    *,
    font: str | None,
    label_file: Path,
    now: float | None = None,
) -> list[str]:
    """FFmpeg's command line for this pattern, started at `now` (epoch seconds).

    The clock shown and the flash come from FFmpeg's own timing (t = 0 at its
    start), shifted by the system clock read here, just before FFmpeg starts.
    """
    now = time.time() if now is None else now
    local = time.localtime(now)
    since_midnight = local.tm_hour * 3600 + local.tm_min * 60 + local.tm_sec + now % 1
    second_phase = now % 1  # where in the current second FFmpeg's t = 0 falls
    flash_s = max(FLASH_FRAMES / pattern.fps, FLASH_MIN_S)
    in_flash = f"lt(mod(t+{second_phase:.6f}\\,1)\\,{flash_s:.6f})"

    source = "testsrc2" if pattern.background == "moving" else "smptehdbars"
    size = f"{pattern.width}x{pattern.height}"
    filters: list[str] = []
    if pattern.text:
        fontfile = f"fontfile='{filter_path(font)}':" if font else ""
        box = "fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=12"
        filters.append(
            f"drawtext={fontfile}textfile='{filter_path(str(label_file))}':expansion=none:"
            f"fontsize=h/12:{box}:x=w/20:y=h/20"
        )
        filters.append(
            f"drawtext={fontfile}text='%{{pts\\:hms\\:{since_midnight:.3f}}}   #%{{n}}':"
            f"fontsize=h/14:{box}:x=w/20:y=h-th-h/20"
        )
    if pattern.flash:
        filters.append(
            "drawbox=x=(iw-ih/4)/2:y=(ih-ih/4)/2:w=ih/4:h=ih/4:color=white:t=fill:"
            f"enable='{in_flash}'"
        )
    filters.append(_format_filter(encoder))

    kbps = f"{pattern.bitrate_kbps}k"
    argv = [
        *ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-nostats",
        "-progress",
        "pipe:1",
        *_device_args(encoder),
        "-re",
        "-f",
        "lavfi",
        "-i",
        f"{source}=size={size}:rate={pattern.fps}",
    ]
    if pattern.beep:
        argv += ["-re", "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000"]
    argv += ["-map", "0:v", "-vf", ",".join(filters), "-c:v", encoder]
    argv += _encoder_args(encoder, pattern.fps)
    argv += ["-b:v", kbps, "-maxrate", kbps, "-bufsize", kbps]
    if pattern.beep:
        argv += ["-map", "1:a", "-af", f"volume=volume='{in_flash}':eval=frame",
                 "-c:a", "aac", "-b:a", "96k"]  # fmt: skip
    argv += ["-f", "mpegts", "-flush_packets", "1", output_url(pattern)]
    return argv


def default_ffmpeg_hint() -> str:
    """Where to put FFmpeg, for the error message."""
    if sys.platform == "win32" or os.name == "nt":
        return "install FFmpeg and add it to the system PATH, or set ffmpeg in [osmirabars]"
    return "install FFmpeg (apt install ffmpeg), or set ffmpeg in [osmirabars]"
