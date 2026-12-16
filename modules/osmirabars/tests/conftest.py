import sys
from pathlib import Path

import pytest
from osmira_agent.adapter import InstanceContext

from osmirabars import ffmpeg

FAKE = [sys.executable, str(Path(__file__).with_name("fake_ffmpeg.py"))]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def fresh_probe(monkeypatch, tmp_path):
    """Each test probes its own fake FFmpeg; its calls are logged."""
    ffmpeg._probe.cache_clear()
    monkeypatch.setenv("FAKE_FFMPEG_ENCODERS", "hevc_qsv,libx265,libx264")
    log = tmp_path / "ffmpeg-calls"
    log.mkdir()
    monkeypatch.setenv("FAKE_FFMPEG_LOG", str(log))
    yield
    ffmpeg._probe.cache_clear()


@pytest.fixture
def fake_ffmpeg() -> list[str]:
    return list(FAKE)


@pytest.fixture
def context(tmp_path: Path) -> InstanceContext:
    async def send_selection(output: int, source_id: str) -> None:
        pass

    return InstanceContext(
        instance_id="ins-bars22",
        state_dir=tmp_path / "state" / "ins-bars22",
        settings_dir=tmp_path,
        report_now=lambda: None,
        send_selection=send_selection,
    )
