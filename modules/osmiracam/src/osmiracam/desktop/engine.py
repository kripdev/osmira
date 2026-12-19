"""State of the engine: the inputs (sources set by the instance) and one mpv
window per output.

Only the inputs on screen are decoded: an output loads its input's stream
when it switches to it (about one key frame interval). The others report
"standby", which the instance shows at once (ADR 0034). The overlays (tally,
UMD, NO SIGNAL) are sent to mpv only when they change.

Threads: the HTTP server calls the public methods; mpv events go through a
queue to `run()`, which also handles the timers (lost signal, reconnection).
Every state change holds `_lock`. mpv answers commands on its own reader
thread, which never takes the lock: commands may be sent while holding it.
"""

import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from osmiracam.desktop import overlay
from osmiracam.desktop.conf import EngineConf, InputConf
from osmiracam.desktop.mpv import Mpv, MpvError
from osmiracam.player_conf import TALLY_VALUES

log = logging.getLogger(__name__)

TICK_S = 0.05
# A load that neither plays nor fails for this long is tried again.
LOAD_TIMEOUT_S = 15.0
FPS_WINDOW_S = 1.0
# Properties followed in each window (observe_property ids).
OBSERVED = (
    "time-pos",
    "width",
    "height",
    "current-tracks/video/codec",
    "video-bitrate",
    "hwdec-current",  # "vaapi"…, "no" when decoded by the CPU
)
OVERLAY_ID = 1
# Best first: the state of an input shown on several outputs.
STATE_ORDER = ("streaming", "connecting", "waiting")


class Window(Protocol):
    stopping: bool

    def start(self) -> None: ...
    def command(self, *args: object) -> object: ...
    def stop(self, timeout_s: float = 2.0) -> None: ...
    @property
    def exit_code(self) -> int | None: ...


WindowFactory = Callable[[int, Callable[[dict[str, Any]], None]], Window]


@dataclass
class Input:
    conf: InputConf
    connects: int = 0
    last_error: str = ""
    codec: str = ""
    width: int = 0
    height: int = 0
    mbps: float = 0.0
    decoder: str = ""


@dataclass
class Output:
    number: int
    selected: int  # input shown, 1-based
    window: Window | None = None
    state: str = "disabled"  # disabled, connecting, streaming, waiting
    load_t: float = 0.0
    last_frame_t: float = 0.0
    frames: deque[float] = field(default_factory=lambda: deque(maxlen=200))
    retry_at: float | None = None
    stalled: bool = False
    last_switch_ms: float = 0.0
    title: str = ""
    overlay: str | None = None  # ASS events sent to mpv, None before the first


def stream_url(url: str, latency_ms: int) -> str:
    """The SRT latency of the input, in FFmpeg's unit (microseconds), unless
    the URL already sets one."""
    if not url.startswith("srt://"):
        return url
    base, sep, query = url.partition("?")
    if any(part.startswith("latency=") for part in query.split("&")):
        return url
    latency = f"latency={latency_ms * 1000}"
    return f"{base}?{query}&{latency}" if sep and query else f"{base}?{latency}"


class Engine:
    def __init__(
        self,
        conf: EngineConf,
        runtime_dir: Path,
        window_factory: WindowFactory | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.conf = conf
        self._runtime_dir = runtime_dir
        self._clock = clock
        self._factory = window_factory or self._mpv_window
        self._lock = threading.RLock()
        self._events: queue.Queue[tuple[int, dict[str, Any]]] = queue.Queue()
        self.inputs = [Input(conf=c) for c in conf.inputs]
        self.outputs = [Output(number=n, selected=s) for n, s in enumerate(conf.start, start=1)]
        self.start_t = clock()
        # (output, mpv exit code) of a window that went away by itself.
        self.window_gone: tuple[int, int] | None = None

    def _mpv_window(self, number: int, on_event: Callable[[dict[str, Any]], None]) -> Window:
        return Mpv(
            self.conf.mpv,
            self.conf.mpv_options,
            self._runtime_dir / f"output{number}.sock",
            on_event,
        )

    # --- life ---------------------------------------------------------------------

    def start(self) -> None:
        for out in self.outputs:
            window = self._factory(
                out.number, lambda message, n=out.number: self._events.put((n, message))
            )
            window.start()
            out.window = window
            for index, name in enumerate(OBSERVED, start=1):
                window.command("observe_property", index, name)
            with self._lock:
                self._load(out)

    def run(self, stop: threading.Event) -> None:
        """Handle the mpv events and the timers until `stop` or a window goes."""
        while not stop.is_set() and self.window_gone is None:
            try:
                number, message = self._events.get(timeout=TICK_S)
            except queue.Empty:
                pass
            else:
                with self._lock:
                    self._on_event(self.outputs[number - 1], message)
            with self._lock:
                self._tick()

    def close(self) -> None:
        for out in self.outputs:
            if out.window is not None:
                out.window.stop()

    # --- API (HTTP) ---------------------------------------------------------------

    def select(self, output: int, slot: int) -> None:
        self._check_output(output)
        self._check_slot(slot)
        with self._lock:
            out = self.outputs[output - 1]
            if out.selected != slot:
                out.selected = slot
                log.info("output %d: input %d", output, slot)
                self._load(out)

    def set_input(self, slot: int, url: str | None, latency_ms: int | None) -> None:
        self._check_slot(slot)
        with self._lock:
            conf = self.inputs[slot - 1].conf
            changed = False
            if url is not None and url != conf.url:
                conf.url = url
                changed = True
                # Another source: nothing said about the previous one holds.
                self.inputs[slot - 1] = Input(conf=conf, connects=self.inputs[slot - 1].connects)
                log.info("input %d: URL changed (%s)", slot, url or "input disabled")
            if latency_ms is not None and latency_ms != conf.latency_ms:
                conf.latency_ms = latency_ms
                changed = True
            if changed:
                for out in self.outputs:
                    if out.selected == slot:
                        self._load(out)

    def set_label(self, slot: int, text: str) -> None:
        self._check_slot(slot)
        with self._lock:
            self.inputs[slot - 1].conf.label = " ".join(text.splitlines()).strip()
            for out in self.outputs:
                if out.selected == slot:
                    self._show_title(out)
                    self._draw(out)

    def set_tally(self, slot: int, tally: str) -> None:
        self._check_slot(slot)
        if tally not in TALLY_VALUES:
            raise ValueError("tally: off, pvw or pgm")
        with self._lock:
            self.inputs[slot - 1].conf.tally = tally
            for out in self.outputs:
                if out.selected == slot:
                    self._draw(out)

    def status(self) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            first = self.outputs[0]
            return {
                "ok": True,
                "engine": "osmiracam-window",
                "inputs": len(self.inputs),
                "active": first.selected,
                "output": "window",
                "uptime_s": int(now - self.start_t),
                "last_switch_ms": first.last_switch_ms,
                "outputs": [
                    {
                        "output": out.number,
                        "connected": True,
                        "screen": "window",
                        "reason": None,
                        "active": out.selected,
                        "last_switch_ms": out.last_switch_ms,
                    }
                    for out in self.outputs
                ],
                "cameras": [self._input_status(n, now) for n in range(1, len(self.inputs) + 1)],
            }

    def _input_status(self, slot: int, now: float) -> dict[str, Any]:
        item = self.inputs[slot - 1]
        shown = [out for out in self.outputs if out.selected == slot]
        best = min(
            (out for out in shown if out.state in STATE_ORDER),
            key=lambda out: STATE_ORDER.index(out.state),
            default=None,
        )
        if not item.conf.url:
            state = "disabled"
        elif not shown:
            state = "standby"
        else:
            state = best.state if best is not None else "connecting"
        signal = (
            best is not None
            and state == "streaming"
            and now - best.last_frame_t < self.conf.stall_timeout_ms / 1000
        )
        fps = (
            sum(1 for t in best.frames if now - t <= FPS_WINDOW_S) / FPS_WINDOW_S
            if signal and best is not None
            else 0.0
        )
        return {
            "cam": slot,
            "url": item.conf.url,
            "latency_ms": item.conf.latency_ms,
            "label": item.conf.label,
            "tally": item.conf.tally,
            "state": state,
            "connected": state == "streaming",
            "signal": signal,
            "fps": round(fps, 1),
            "mbps": round(item.mbps, 2) if signal else 0.0,
            "width": item.width,
            "height": item.height,
            "connects": item.connects,
            "decode_errors": 0,
            "codec": item.codec,
            "decoder": item.decoder,
            "last_error": item.last_error,
            "srt": None,
        }

    def _check_output(self, output: int) -> None:
        if not 1 <= output <= len(self.outputs):
            raise ValueError(f"output 1 to {len(self.outputs)}")

    def _check_slot(self, slot: int) -> None:
        if not 1 <= slot <= len(self.inputs):
            raise ValueError(f"input 1 to {len(self.inputs)}")

    # --- windows (lock held) ------------------------------------------------------

    def _load(self, out: Output) -> None:
        """Show the output's input: load its stream, or nothing without a URL."""
        item = self.inputs[out.selected - 1]
        out.frames.clear()
        out.stalled = False
        out.retry_at = None
        out.load_t = self._clock()
        self._show_title(out)
        if out.window is None:
            return
        try:
            if not item.conf.url:
                out.state = "disabled"
                out.window.command("stop")
            else:
                out.state = "connecting"
                url = stream_url(item.conf.url, item.conf.latency_ms)
                out.window.command("loadfile", url, "replace")
        except MpvError as exc:
            log.warning("output %d: %s", out.number, exc)
            self._lost(out, str(exc))

    def _lost(self, out: Output, error: str) -> None:
        out.state = "waiting"
        out.retry_at = self._clock() + self.conf.reconnect_ms / 1000
        self.inputs[out.selected - 1].last_error = error

    def _show_title(self, out: Output) -> None:
        label = self.inputs[out.selected - 1].conf.label
        title = f"{label} - output {out.number}" if label else f"Osmira - output {out.number}"
        if title == out.title or out.window is None:
            return
        try:
            out.window.command("set_property", "title", title)
            out.title = title
        except MpvError as exc:
            log.warning("output %d: title: %s", out.number, exc)

    def _no_signal(self, out: Output) -> bool:
        """NO SIGNAL: no URL, picture lost, or nothing yet a while after a switch."""
        if out.state in ("disabled", "waiting"):
            return True
        stall = self.conf.stall_timeout_ms / 1000
        return out.state == "connecting" and self._clock() - out.load_t > stall

    def _draw(self, out: Output) -> None:
        """Send the output's overlays to mpv when they changed."""
        if out.window is None:
            return
        conf = self.inputs[out.selected - 1].conf
        events = overlay.render(
            conf.tally, conf.label, self._no_signal(out), self.conf.umd_off_alpha, self.conf.font
        )
        if events == out.overlay:
            return
        try:
            out.window.command(
                "osd-overlay",
                OVERLAY_ID,
                "ass-events",
                events,
                overlay.RES_X,
                overlay.RES_Y,
            )
            out.overlay = events
        except MpvError as exc:
            log.warning("output %d: overlay: %s", out.number, exc)

    def _on_event(self, out: Output, message: dict[str, Any]) -> None:
        event = message.get("event")
        item = self.inputs[out.selected - 1]
        now = self._clock()
        if event == "playback-restart" and out.state == "connecting":
            out.state = "streaming"
            out.last_frame_t = now
            out.last_switch_ms = round((now - out.load_t) * 1000, 1)
            item.connects += 1
            item.last_error = ""
            log.info("output %d: input %d streaming", out.number, out.selected)
        elif event == "end-file" and message.get("reason") in ("eof", "error"):
            if out.state in ("connecting", "streaming"):
                error = message.get("file_error") or "end of stream"
                log.info("output %d: input %d lost (%s)", out.number, out.selected, error)
                self._lost(out, str(error))
        elif event == "property-change" and out.state != "disabled":
            name, data = message.get("name"), message.get("data")
            if data is None:
                return
            if name == "time-pos":
                out.last_frame_t = now
                out.frames.append(now)
                if out.stalled:  # the picture came back before the reload
                    out.stalled = False
                    out.retry_at = None
                    out.state = "streaming"
                    item.last_error = ""
            elif name == "width":
                item.width = int(data)
            elif name == "height":
                item.height = int(data)
            elif name == "current-tracks/video/codec":
                item.codec = str(data)
            elif name == "video-bitrate":
                item.mbps = float(data) / 1e6
            elif name == "hwdec-current":
                item.decoder = f"mpv {data}"

    def _tick(self) -> None:
        now = self._clock()
        for out in self.outputs:
            window = out.window
            if window is not None and not window.stopping and window.exit_code is not None:
                log.info("output %d: window closed (mpv code %s)", out.number, window.exit_code)
                self.window_gone = (out.number, window.exit_code)
                return
            stall = self.conf.stall_timeout_ms / 1000
            if out.state == "streaming" and now - out.last_frame_t > stall:
                log.info("output %d: input %d, no picture", out.number, out.selected)
                self._lost(out, "no picture")
                out.stalled = True
            elif out.state == "connecting" and now - out.load_t > LOAD_TIMEOUT_S:
                self._lost(out, "no stream")
            elif out.state == "waiting" and out.retry_at is not None and now >= out.retry_at:
                self._load(out)
            self._draw(out)
