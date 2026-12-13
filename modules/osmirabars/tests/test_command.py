"""FFmpeg's command line for a pattern (ADR 0029)."""

import shutil
import subprocess
import time
from pathlib import Path

import pytest

from osmirabars import ffmpeg
from osmirabars.pattern import Pattern

PUBLISH = {"mode": "publish", "host": "10.7.1.20", "port": 8890, "stream_id": "bars1"}


def pattern(**change) -> Pattern:
    data = {"id": "src-a", "label": "BARS 1", "output": {"mode": "listener", "port": 9101}}
    return Pattern.from_config({**data, **change})


def command(p: Pattern, encoder: str = "hevc_qsv", **kwargs) -> list[str]:
    options = {"font": None, "label_file": Path("/state/src-a.label.txt"), "now": 1000.25}
    return ffmpeg.build_command(["ffmpeg"], p, encoder, **{**options, **kwargs})


def value(argv: list[str], option: str) -> str:
    return argv[argv.index(option) + 1]


def test_moving_or_bars_at_the_asked_format():
    assert value(command(pattern()), "-i") == "testsrc2=size=1920x1080:rate=50"
    bars = pattern(background="bars", width=1280, height=720, fps=25)
    assert value(command(bars), "-i") == "smptehdbars=size=1280x720:rate=25"


def test_listener_and_publish_urls_carry_the_srt_latency_in_microseconds():
    assert command(pattern())[-1] == (
        "srt://0.0.0.0:9101?mode=listener&latency=20000&pkt_size=1316"
    )
    published = pattern(output={**PUBLISH, "latency_ms": 40})
    assert command(published)[-1] == (
        "srt://10.7.1.20:8890?streamid=publish:bars1&latency=40000&pkt_size=1316"
    )


def test_one_key_frame_per_second_no_b_frames_and_the_bit_rate():
    argv = command(pattern(fps=25, bitrate_kbps=6000))
    assert value(argv, "-c:v") == "hevc_qsv"
    assert (value(argv, "-g"), value(argv, "-bf")) == ("25", "0")
    assert value(argv, "-b:v") == value(argv, "-maxrate") == "6000k"
    x265 = command(pattern(fps=25), "libx265")
    assert "keyint=25:min-keyint=25:scenecut=0:bframes=0" in value(x265, "-x265-params")


def test_text_flash_and_beep_are_options():
    plain = value(command(pattern(text=False)), "-vf")
    assert plain == "format=nv12"
    full = command(pattern(flash=True, beep=True))
    vf = value(full, "-vf")
    assert "textfile='/state/src-a.label.txt':expansion=none" in vf
    assert "%{pts\\:hms\\:" in vf and "#%{n}" in vf
    assert "drawbox" in vf and "mod(t+0.250000" in vf  # started 0.25 s into a second
    assert "sine=frequency=1000:sample_rate=48000" in full
    assert value(full, "-af").startswith("volume=volume='lt(mod(t+0.250000")
    assert value(full, "-c:a") == "aac"
    assert "-af" not in command(pattern(flash=True))


def test_the_flash_lasts_two_frames_and_at_least_40_ms():
    assert "\\,0.040000)" in value(command(pattern(fps=50, flash=True)), "-vf")
    assert "\\,0.080000)" in value(command(pattern(fps=25, flash=True)), "-vf")
    assert "\\,0.040000)" in value(command(pattern(fps=100, flash=True)), "-vf")


def test_vaapi_uploads_to_its_device():
    argv = command(pattern(), "hevc_vaapi")
    assert value(argv, "-vaapi_device") == "/dev/dri/renderD128"
    assert value(argv, "-vf").endswith("format=nv12,hwupload")


def test_windows_paths_are_escaped_for_the_filter():
    assert ffmpeg.filter_path("C:\\Windows\\Fonts\\consola.ttf") == "C\\:/Windows/Fonts/consola.ttf"
    vf = value(command(pattern(), font="C:\\Windows\\Fonts\\consola.ttf"), "-vf")
    assert "fontfile='C\\:/Windows/Fonts/consola.ttf'" in vf


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not installed")
@pytest.mark.parametrize(
    ("background", "codec", "encoder"), [("moving", "hevc", "libx265"), ("bars", "h264", "libx264")]
)
def test_real_ffmpeg_accepts_the_command(tmp_path, background, codec, encoder):
    """The filters as FFmpeg parses them: one second written to a file."""
    found = ffmpeg.probe([shutil.which("ffmpeg")])
    if encoder not in found["encoders"][codec]:
        pytest.skip(f"{encoder} not in this FFmpeg")
    label = tmp_path / "label.txt"
    label.write_text("BARS 1 l'été: 100% {x}", encoding="utf-8")
    p = pattern(
        background=background, codec=codec, width=320, height=180, fps=25, flash=True, beep=True
    )
    font = ffmpeg.find_font({}, tmp_path)
    argv = ffmpeg.build_command(
        [shutil.which("ffmpeg")], p, encoder, font=font, label_file=label, now=time.time()
    )
    argv = [a for a in argv if a != "-re"]
    argv[-1:] = ["-t", "1", "-y", str(tmp_path / "out.ts")]
    result = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "out.ts").stat().st_size > 0
