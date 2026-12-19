"""osmiracam-window (ADR 0034): the desktop engine answers the player API,
driving a fake mpv (tests/fake_mpv.py) instead of real windows."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest
from conftest import core_config, until

from osmiracam import player_conf
from osmiracam.config import InstanceConfig
from osmiracam.desktop import conf as engine_conf
from osmiracam.desktop import overlay
from osmiracam.desktop.engine import Engine, stream_url
from osmiracam.desktop.http import EngineServer
from osmiracam.player_client import PlayerClient
from osmiracam.settings import PlayerSettings

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(sys.platform == "win32", reason="mpv IPC through a Unix socket"),
]

FAKE_MPV = Path(__file__).with_name("fake_mpv.py")
URL = "srt://192.168.104.253:8890?mode=caller&streamid=read:{}"


class Running:
    """An engine on a written conf, its HTTP API on a free port, its fake mpv log."""

    def __init__(self, tmp_path: Path, conf_text: str) -> None:
        self.log = tmp_path / "mpv.log"
        os.environ["FAKE_MPV_LOG"] = str(self.log)
        path = tmp_path / "osmiracam-player.conf"
        path.write_text(conf_text, encoding="utf-8")
        runtime = tmp_path / "run"
        runtime.mkdir()
        self.engine = Engine(engine_conf.read(path), runtime)
        self.server = EngineServer(self.engine, "127.0.0.1", 0)
        port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.http = httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=2.0)
        self.player = PlayerClient(self.http)
        self.stop = threading.Event()
        self.engine.start()
        self.thread = threading.Thread(target=self.engine.run, args=(self.stop,), daemon=True)
        self.thread.start()

    def lines(self) -> list[dict]:
        """The commands the fake mpv logged; the last line may be still half
        written (a long osd-overlay one): left for the next read."""
        if not self.log.exists():
            return []
        text = self.log.read_text()
        return [json.loads(line) for line in text[: text.rfind("\n") + 1].splitlines()]

    def commands(self, socket_name: str = "output1.sock") -> list[list]:
        return [line["command"] for line in self.lines() if line["socket"] == socket_name]

    def loads(self, socket_name: str = "output1.sock") -> list[str]:
        return [c[1] for c in self.commands(socket_name) if c[0] == "loadfile"]

    def pids(self) -> set[int]:
        return {line["pid"] for line in self.lines()}

    def close(self) -> None:
        self.stop.set()
        self.thread.join(2)
        self.server.shutdown()
        self.server.server_close()
        self.engine.close()


def conf_text(
    inputs: list[tuple[str, str]], outputs: int = 1, start: tuple[int, ...] = (1,), **general: str
) -> str:
    """osmiracam-player.conf with inputs [(url, label)], the fake mpv as mpv."""
    lines = [
        "[general]",
        f"cameras = {len(inputs)}",
        f"outputs = {outputs}",
        "srt_latency_ms = 20",
        "http_port = 0",
        f"start_camera = {start[0]}",
        f"mpv = {sys.executable} {FAKE_MPV}",
        "stall_timeout_ms = 200",
        "reconnect_ms = 100",
        *(f"{key} = {value}" for key, value in general.items()),
    ]
    for output in range(2, outputs + 1):
        lines += [f"[output{output}]", f"start_camera = {start[output - 1]}"]
    for n, (url, label) in enumerate(inputs, start=1):
        lines += [f"[cam{n}]", f"url = {url}", "latency_ms = 80", f"label = {label}", "tally = off"]
    return "\n".join(lines) + "\n"


@pytest.fixture
def make(tmp_path: Path) -> Iterator:
    running: list[Running] = []

    def start(text: str) -> Running:
        engine = Running(tmp_path, text)
        running.append(engine)
        return engine

    yield start
    for engine in running:
        engine.close()


def cams(status: dict) -> dict[int, dict]:
    return {c["cam"]: c for c in status["cameras"]}


async def streaming(run: Running, slot: int, timeout: float = 3.0) -> dict:
    """The input's status once it plays with a picture."""
    async with asyncio.timeout(timeout):
        while True:
            entry = cams(await run.player.status())[slot]
            if entry["state"] == "streaming" and entry["signal"]:
                return entry
            await asyncio.sleep(0.01)


# --- conf and URLs -------------------------------------------------------------------


def test_reads_the_conf_the_instance_writes(tmp_path: Path):
    data = core_config([("cam1", 1, True), ("cam2", 2, True)])
    data["instance"]["outputs"] = 2
    config = InstanceConfig.from_json(data)
    settings = PlayerSettings(
        binary=Path("osmiracam-window"),
        conf_path=tmp_path / "c.conf",
        slots=3,
        general={"mpv_options": "--fullscreen --screen=1"},
    )
    text = player_conf.render(config, settings, {1: "cam2", 2: "cam1"}, tally={"cam2": "pgm"})
    path = tmp_path / "c.conf"
    path.write_text(text)

    conf = engine_conf.read(path)

    assert [i.label for i in conf.inputs] == ["CAM1", "CAM2", ""]
    assert conf.inputs[0].url.startswith(URL.format("cam1"))  # tagged with the instance
    assert conf.inputs[2].url == ""
    assert [i.tally for i in conf.inputs] == ["off", "pgm", "off"]
    assert conf.start == [2, 1]
    assert conf.http_port == 8081 and conf.http_bind == "127.0.0.1"
    assert conf.mpv == ["mpv"]
    assert conf.mpv_options == ["--fullscreen", "--screen=1"]


def test_the_input_latency_goes_into_the_srt_url():
    assert stream_url("srt://h:1?mode=caller", 80) == "srt://h:1?mode=caller&latency=80000"
    assert stream_url("srt://h:1", 20) == "srt://h:1?latency=20000"
    assert stream_url("srt://h:1?latency=5000", 80) == "srt://h:1?latency=5000"
    assert stream_url("rtsp://h/x", 80) == "rtsp://h/x"


# --- the API ---------------------------------------------------------------------------


async def test_shows_the_start_input_and_keeps_the_others_in_standby(make):
    run = make(conf_text([(URL.format("a"), "A"), (URL.format("b"), "B"), ("", "")]))

    shown = await streaming(run, 1)

    assert shown["codec"] == "hevc" and shown["width"] == 1920 and shown["connects"] == 1
    assert shown["decoder"] == "mpv vaapi" and shown["mbps"] == 16.0
    assert shown["fps"] > 0
    status = await run.player.status()
    assert status["active"] == 1
    assert cams(status)[2]["state"] == "standby"  # not decoded off screen
    assert cams(status)[3]["state"] == "disabled"  # no URL
    assert run.loads() == [URL.format("a") + "&latency=80000"]
    assert ["set_property", "title", "A - output 1"] in run.commands()


async def test_a_switch_loads_the_new_input(make):
    run = make(conf_text([(URL.format("a"), "A"), (URL.format("b"), "B")]))
    await streaming(run, 1)

    await run.player.select(2)

    entry = await streaming(run, 2)
    assert entry["connects"] == 1
    status = await run.player.status()
    assert status["active"] == 2 and status["outputs"][0]["active"] == 2
    assert cams(status)[1]["state"] == "standby"
    assert run.loads()[-1].startswith(URL.format("b"))


async def test_an_input_set_live_reloads_only_where_it_is_shown(make):
    run = make(conf_text([(URL.format("a"), "A"), (URL.format("b"), "B")]))
    await streaming(run, 1)

    await run.player.set_input(2, URL.format("c"), 40)  # off screen: nothing loaded
    await run.player.set_input(1, URL.format("d"), 40)

    entry = await streaming(run, 1)
    assert entry["url"] == URL.format("d") and entry["latency_ms"] == 40
    assert entry["connects"] == 2  # one more: the instance sees the new source decoded
    assert run.loads() == [URL.format("a") + "&latency=80000", URL.format("d") + "&latency=40000"]
    assert cams(await run.player.status())[2]["url"] == URL.format("c")


async def test_an_input_without_url_shows_nothing(make):
    run = make(conf_text([(URL.format("a"), "A")]))
    await streaming(run, 1)

    await run.player.set_input(1, "", 20)

    entry = cams(await run.player.status())[1]
    assert entry["state"] == "disabled" and not entry["signal"]
    assert [c for c in run.commands() if c[0] != "osd-overlay"][-1] == ["stop"]


async def test_an_input_that_fails_is_tried_again(make):
    run = make(conf_text([(URL.format("fail"), "A")]))

    await until(lambda: len(run.loads()) >= 3, timeout=3.0)  # every reconnect_ms

    entry = cams(await run.player.status())[1]
    assert entry["state"] in ("waiting", "connecting")
    assert entry["last_error"] == "loading failed"


async def test_a_lost_picture_is_loaded_again(make):
    run = make(conf_text([(URL.format("freeze"), "A")]))

    await until(lambda: len(run.loads()) >= 2, timeout=3.0)  # stall 200 ms, then reload

    assert cams(await run.player.status())[1]["connects"] >= 1


async def test_one_window_per_output(make):
    run = make(conf_text([(URL.format("a"), "A"), (URL.format("b"), "B")], outputs=2, start=(1, 2)))
    await streaming(run, 1)
    await streaming(run, 2)

    await run.player.select(1, output=2)

    await until(lambda: len(run.loads("output2.sock")) == 2)
    status = await run.player.status()
    assert [o["active"] for o in status["outputs"]] == [1, 1]
    assert cams(status)[2]["state"] == "standby"
    assert len(run.pids()) == 2


async def test_label_tally_and_errors(make):
    run = make(conf_text([(URL.format("a"), "A"), (URL.format("b"), "B")]))
    await streaming(run, 1)

    await run.player.set_label(1, "PLATEAU")
    await run.player.set_tally(2, "pgm")

    status = await run.player.status()
    assert cams(status)[1]["label"] == "PLATEAU" and cams(status)[2]["tally"] == "pgm"
    assert ["set_property", "title", "PLATEAU - output 1"] in run.commands()
    raw = await run.http.post("/label/2", content=b"RAW BODY")
    assert cams(raw.json())[2]["label"] == "RAW BODY"
    assert (await run.http.post("/select/3")).status_code == 400
    assert (await run.http.post("/output/2/select/1")).status_code == 400
    assert (await run.http.post("/tally/1/red")).status_code == 400
    assert (await run.http.post("/input/1")).status_code == 400
    assert (await run.http.get("/nothing")).status_code == 404


async def test_a_window_that_goes_ends_the_engine(make):
    run = make(conf_text([(URL.format("a"), "A")]))
    await streaming(run, 1)

    os.kill(run.pids().pop(), signal.SIGTERM)  # as if the window were closed

    await until(lambda: not run.thread.is_alive(), timeout=3.0)
    assert run.engine.window_gone is not None and run.engine.window_gone[0] == 1


# --- overlays ------------------------------------------------------------------------


def test_overlay_tally_umd_and_no_signal():
    off = overlay.render("off", "CAM 1", False, 0.30, "DejaVu Sans")
    pgm = overlay.render("pgm", "CAM 1", False, 0.30, "DejaVu Sans")
    pvw = overlay.render("pvw", "", True, 0.30, "DejaVu Sans")

    assert "&H0000E0&" not in off and "&H00B000&" not in off
    assert "&HB2&" in off  # UMD strip at 30 % opacity
    assert "CAM 1" in off and "NO SIGNAL" not in off
    assert pgm.count("&H0000E0&") == 5  # four border sides and the UMD strip
    assert pvw.count("&H00B000&") == 5 and "NO SIGNAL" in pvw
    assert "CAM" not in pvw


def test_overlay_text_is_shown_as_typed():
    events = overlay.render("off", "A{\\b0}B\nC", False, 0.3, "DejaVu Sans")
    assert "A\\{\\\u2060b0\\}B C" in events
    assert "\n" not in events.splitlines()[-1]


def overlays(run: Running, socket_name: str = "output1.sock") -> list[str]:
    return [c[3] for c in run.commands(socket_name) if c[0] == "osd-overlay"]


async def test_overlays_follow_tally_label_and_signal(make):
    run = make(conf_text([(URL.format("a"), "A"), (URL.format("freeze"), "B")]))
    await streaming(run, 1)
    await until(lambda: overlays(run) and "NO SIGNAL" not in overlays(run)[-1])

    await run.player.set_tally(1, "pgm")
    await run.player.set_label(1, "PLATEAU")
    await run.player.set_tally(2, "pvw")  # not on screen: nothing redrawn

    last = overlays(run)[-1]
    assert "&H0000E0&" in last and "PLATEAU" in last and "&H00B000&" not in last
    count = len(overlays(run))
    await asyncio.sleep(0.2)
    assert len(overlays(run)) == count  # unchanged: not sent again

    await run.player.select(2)  # its picture freezes: NO SIGNAL, in its tally
    await until(lambda: "NO SIGNAL" in overlays(run)[-1])
    assert "&H00B000&" in overlays(run)[-1] and "B" in overlays(run)[-1]


async def test_an_input_without_url_shows_no_signal(make):
    run = make(conf_text([("", "EMPTY")]))
    await until(lambda: overlays(run) and "NO SIGNAL" in overlays(run)[-1])
    assert "EMPTY" in overlays(run)[-1]


def test_reads_the_overlay_settings(tmp_path: Path):
    path = tmp_path / "c.conf"
    path.write_text(
        conf_text([("", "A")], umd_off_alpha="0.5", font="Cantarell", quit_parent_on_close="1")
    )
    conf = engine_conf.read(path)
    assert (conf.umd_off_alpha, conf.font, conf.quit_parent_on_close) == (0.5, "Cantarell", True)
    path.write_text(conf_text([("", "A")], quit_parent_on_close="True"))
    assert engine_conf.read(path).quit_parent_on_close
    path.write_text(conf_text([("", "A")]))
    conf = engine_conf.read(path)
    assert (conf.umd_off_alpha, conf.font, conf.quit_parent_on_close) == (
        0.3,
        "DejaVu Sans",
        False,
    )


# --- a closed window, engine started as a program --------------------------------------

PARENT = """
import signal, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-m", "osmiracam.desktop.main", sys.argv[1]])
def stop(*_):
    open(sys.argv[2], "w").write("SIGINT")
    child.send_signal(signal.SIGINT)
signal.signal(signal.SIGINT, stop)
code = child.wait()
open(sys.argv[3], "w").write(str(code))
"""


def closed_window(tmp_path: Path, **general: str) -> tuple[str, str]:
    """Start the engine under a parent process, close its window: what the
    parent received, and the engine's exit code."""
    log = tmp_path / "mpv.log"
    os.environ["FAKE_MPV_LOG"] = str(log)
    conf = tmp_path / "c.conf"
    conf.write_text(conf_text([(URL.format("a"), "A")], **general))
    parent = tmp_path / "parent.py"
    parent.write_text(PARENT)
    got, code = tmp_path / "got", tmp_path / "code"
    process = subprocess.Popen([sys.executable, str(parent), str(conf), str(got), str(code)])
    try:
        deadline = time.monotonic() + 5
        while not (log.exists() and "loadfile" in log.read_text()):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        os.kill(json.loads(log.read_text().splitlines()[0])["pid"], signal.SIGTERM)
        process.wait(10)
    finally:
        process.kill()
    return (got.read_text() if got.exists() else ""), code.read_text()


def test_a_closed_window_stops_the_parent_when_asked(tmp_path: Path):
    assert closed_window(tmp_path, quit_parent_on_close="1") == ("SIGINT", "0")


def test_a_closed_window_only_ends_the_engine_by_default(tmp_path: Path):
    assert closed_window(tmp_path) == ("", "3")
