"""The osmirabars adapter keeps one FFmpeg per pattern (ADR 0029)."""

import asyncio
import json
import time

import pytest
from osmira_agent.discovery import discover

from osmirabars.adapter import OsmirabarsAdapter

pytestmark = pytest.mark.anyio

FAST = {"retry_min_s": 0.1, "retry_max_s": 0.4, "long_run_s": 5.0}


def bars(pattern_id: str, port: int, **change) -> dict:
    return {
        "id": pattern_id,
        "label": pattern_id.upper(),
        "output": {"mode": "listener", "port": port},
        **change,
    }


def config(*patterns: dict, version: str = "v1") -> dict:
    return {"instance": {"id": "ins-bars22"}, "version": version, "patterns": list(patterns)}


def adapter(context, fake_ffmpeg) -> OsmirabarsAdapter:
    return OsmirabarsAdapter(context, {}, ffmpeg_command=fake_ffmpeg, runner_options=FAST)


async def wait_for(check, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.05)


async def states(bars_adapter) -> dict[str, str]:
    return {k: v["state"] for k, v in (await bars_adapter.status())["patterns"].items()}


def launches(tmp_path) -> list[list[str]]:
    """Patterns started by the fake FFmpeg (not the encoder checks)."""
    calls = sorted((tmp_path / "ffmpeg-calls").glob("*.json"))
    entries = [json.loads(call.read_text(encoding="utf-8")) for call in calls]
    return [entry["argv"] for entry in entries if "pipe:1" in entry["argv"]]


def test_the_agent_finds_the_module():
    assert discover()["osmirabars"] is OsmirabarsAdapter


async def test_each_pattern_runs_and_reports_its_frame_rate(context, fake_ffmpeg, tmp_path):
    a = adapter(context, fake_ffmpeg)
    await a.apply_config(config(bars("src-a", 9101), bars("src-b", 9102, codec="h264")))
    await a.start()
    try:
        await wait_for(lambda: a._runners["src-a"].state == a._runners["src-b"].state == "running")
        status = await a.status()
    finally:
        await a.stop()

    assert status["config_version"] == "v1"
    assert status["ffmpeg"] == "9.9-fake"
    first = status["patterns"]["src-a"]
    assert first["fps"] == 50.0 and first["frames"] > 0 and first["starts"] == 1
    assert first["encoder"] == "hevc_qsv"  # auto: hardware first
    assert status["patterns"]["src-b"]["encoder"] == "libx264"
    assert (context.state_dir / "src-a.label.txt").read_text(encoding="utf-8") == "SRC-A"
    assert await states(a) == {"src-a": "stopped", "src-b": "stopped"}


async def test_a_changed_pattern_restarts_alone(context, fake_ffmpeg, tmp_path):
    a = adapter(context, fake_ffmpeg)
    await a.apply_config(config(bars("src-a", 9101), bars("src-b", 9102)))
    await a.start()
    try:
        await wait_for(lambda: len(launches(tmp_path)) == 2)
        kept = a._runners["src-a"]
        await a.apply_config(config(bars("src-a", 9101), bars("src-b", 9102, fps=25), version="v2"))
        await wait_for(lambda: len(launches(tmp_path)) == 3)
        assert a._runners["src-a"] is kept  # untouched
        assert "testsrc2=size=1920x1080:rate=25" in launches(tmp_path)[-1]

        await a.apply_config(config(bars("src-b", 9102, fps=25), version="v3"))
        assert list(a._runners) == ["src-b"]
        assert kept.state == "stopped"
    finally:
        await a.stop()


async def test_a_failing_pattern_is_retried_and_says_why(context, fake_ffmpeg, monkeypatch):
    monkeypatch.setenv("FAKE_FFMPEG_FAIL", ":9666")
    a = adapter(context, fake_ffmpeg)
    await a.apply_config(config(bars("src-a", 9101), bars("src-x", 9666)))
    await a.start()
    try:
        await wait_for(lambda: a._runners["src-x"].starts >= 3)
        await wait_for(lambda: a._runners["src-a"].state == "running")
        failing = (await a.status())["patterns"]["src-x"]
    finally:
        await a.stop()

    assert failing["state"] in ("failed", "starting", "listening")
    assert "Connection refused" in failing["last_error"]


async def test_a_listener_whose_reader_left_listens_again(context, fake_ffmpeg, monkeypatch):
    monkeypatch.setenv("FAKE_FFMPEG_READER_LEAVES", ":9104")
    a = adapter(context, fake_ffmpeg)
    await a.apply_config(config(bars("src-a", 9104)))
    await a.start()
    seen: set[str] = set()
    try:

        def two_runs() -> bool:
            seen.add(a._runners["src-a"].state)
            return a._runners["src-a"].starts >= 2

        await wait_for(two_runs)
        status = (await a.status())["patterns"]["src-a"]
    finally:
        await a.stop()

    assert "failed" not in seen
    assert status["last_error"] is None


async def test_no_working_encoder_fails_that_pattern_only(context, fake_ffmpeg, monkeypatch):
    monkeypatch.setenv("FAKE_FFMPEG_ENCODERS", "libx264")
    a = adapter(context, fake_ffmpeg)
    await a.apply_config(config(bars("src-a", 9101), bars("src-b", 9102, codec="h264")))
    await a.start()
    try:
        await wait_for(lambda: a._runners["src-b"].state == "running")
        await wait_for(lambda: a._runners["src-a"].state == "failed")
        status = (await a.status())["patterns"]
    finally:
        await a.stop()

    assert status["src-a"]["last_error"] == "no hevc encoder works on this node"


async def test_a_bad_pattern_is_reported_not_run(context, fake_ffmpeg):
    a = adapter(context, fake_ffmpeg)
    await a.apply_config(config(bars("src-a", 9101), bars("src-z", 9103, fps=0)))
    status = (await a.status())["patterns"]
    await a.stop()

    assert status["src-z"]["state"] == "failed"
    assert "fps" in status["src-z"]["last_error"]
    assert list(a._runners) == ["src-a"]


async def test_without_ffmpeg_every_pattern_fails_with_a_hint(context, tmp_path):
    a = OsmirabarsAdapter(context, {"ffmpeg": "missing.exe"}, runner_options=FAST)
    await a.apply_config(config(bars("src-a", 9101)))
    await a.start()
    try:
        await wait_for(lambda: a._runners["src-a"].state == "failed")
        error = (await a.status())["patterns"]["src-a"]["last_error"]
    finally:
        await a.stop()

    assert error.startswith("FFmpeg not found")


async def test_stop_ends_every_ffmpeg(context, fake_ffmpeg):
    a = adapter(context, fake_ffmpeg)
    await a.apply_config(config(bars("src-a", 9101), bars("src-b", 9102)))
    await a.start()
    await wait_for(lambda: all(r.state == "running" for r in a._runners.values()))
    processes = [r._process for r in a._runners.values()]

    await a.stop()

    assert all(p is not None and p.returncode is not None for p in processes)
