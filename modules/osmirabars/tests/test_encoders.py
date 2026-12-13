"""Which encoders work on the node, and which one a pattern uses (ADR 0029)."""

from pathlib import Path

import pytest

from osmirabars import ffmpeg
from osmirabars.adapter import OsmirabarsAdapter
from osmirabars.pattern import PatternError


def test_probe_lists_the_working_encoders_hardware_first(fake_ffmpeg):
    found = ffmpeg.probe(fake_ffmpeg)

    assert found["ffmpeg"] == "9.9-fake"
    assert found["error"] is None
    assert found["encoders"] == {"hevc": ["hevc_qsv", "libx265"], "h264": ["libx264"]}


def test_probe_without_ffmpeg_says_so():
    assert ffmpeg.probe(None) == {
        "ffmpeg": None,
        "error": "FFmpeg not found",
        "encoders": {"hevc": [], "h264": []},
    }


def test_catalog_of_a_node_without_ffmpeg(tmp_path):
    catalog = OsmirabarsAdapter.catalog({"ffmpeg": "missing/ffmpeg.exe"}, tmp_path)
    assert catalog["osmirabars"]["error"] == "FFmpeg not found"


def test_ffmpeg_setting_is_relative_to_agent_toml(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "ffmpeg.exe").write_bytes(b"")
    assert ffmpeg.find_ffmpeg({"ffmpeg": "bin/ffmpeg.exe"}, tmp_path) == [
        str(tmp_path / "bin" / "ffmpeg.exe")
    ]
    assert ffmpeg.find_ffmpeg({"ffmpeg": "nothing.exe"}, tmp_path) is None


def test_font_setting_or_none(tmp_path):
    (tmp_path / "mono.ttf").write_bytes(b"")
    assert ffmpeg.find_font({"font": "mono.ttf"}, tmp_path) == str(tmp_path / "mono.ttf")
    assert ffmpeg.find_font({"font": "nothing.ttf"}, Path(".")) is None


AVAILABLE = {"hevc": ["hevc_qsv", "libx265"], "h264": []}


def test_auto_takes_the_first_working_encoder():
    assert ffmpeg.choose_encoder("hevc", "auto", AVAILABLE) == "hevc_qsv"


def test_an_encoder_asked_by_name_must_work_here():
    assert ffmpeg.choose_encoder("hevc", "libx265", AVAILABLE) == "libx265"
    with pytest.raises(PatternError, match="does not work on this node"):
        ffmpeg.choose_encoder("hevc", "hevc_nvenc", AVAILABLE)
    with pytest.raises(PatternError, match="not a known hevc encoder"):
        ffmpeg.choose_encoder("hevc", "libx264", AVAILABLE)
    with pytest.raises(PatternError, match="no h264 encoder works"):
        ffmpeg.choose_encoder("h264", "auto", AVAILABLE)
