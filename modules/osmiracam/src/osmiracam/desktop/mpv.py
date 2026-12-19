"""One mpv window, driven through its JSON IPC (a Unix socket).

https://mpv.io/manual/stable/#json-ipc: one JSON object per line; commands
carry a request_id, answered by a line with the same id; events come in
between.
"""

import contextlib
import json
import logging
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Options found on the bench of 2026-12-17 (ADR 0034): lowest latency, no
# audio, hardware decoding when the GPU has it (VA-API first: auto-safe tries
# CUDA before and logs a libcuda error on a machine without it), the window
# stays open without a stream.
BASE_OPTIONS = [
    "--profile=low-latency",
    "--untimed",
    "--hwdec=vaapi,auto-safe",
    "--no-audio",
    "--cache=no",
    "--demuxer-lavf-analyzeduration=0.1",
    "--demuxer-lavf-probesize=32768",
    "--idle=yes",
    "--force-window=yes",
    "--keep-open=always",
    "--autofit-larger=80%x80%",
    "--no-osc",
    "--osd-level=0",
    "--no-terminal",
]
CONNECT_TIMEOUT_S = 10.0
COMMAND_TIMEOUT_S = 2.0


class MpvError(Exception):
    """mpv did not answer, or refused a command."""


EventHandler = Callable[[dict[str, Any]], None]


class Mpv:
    def __init__(
        self, command: list[str], options: list[str], socket_path: Path, on_event: EventHandler
    ) -> None:
        self._argv = [*command, *BASE_OPTIONS, *options, f"--input-ipc-server={socket_path}"]
        self._socket_path = socket_path
        self._on_event = on_event
        self._process: subprocess.Popen[bytes] | None = None
        self._sock: socket.socket | None = None
        self._send_lock = threading.Lock()
        self._pending: dict[int, tuple[threading.Event, list[dict[str, Any]]]] = {}
        self._next_id = 0
        self.stopping = False

    def start(self) -> None:
        self._socket_path.unlink(missing_ok=True)
        self._process = subprocess.Popen(self._argv, stdin=subprocess.DEVNULL)
        deadline = time.monotonic() + CONNECT_TIMEOUT_S
        while True:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.connect(str(self._socket_path))
                break
            except OSError:
                sock.close()
                if self._process.poll() is not None:
                    raise MpvError(
                        f"mpv exited at start (code {self._process.returncode})"
                    ) from None
                if time.monotonic() > deadline:
                    raise MpvError("mpv IPC socket not ready") from None
                time.sleep(0.05)
        self._sock = sock
        threading.Thread(target=self._read, name="mpv-ipc", daemon=True).start()

    @property
    def exit_code(self) -> int | None:
        """None while mpv runs."""
        return None if self._process is None else self._process.poll()

    def command(self, *args: object) -> object:
        if self._sock is None:
            raise MpvError("mpv not started")
        with self._send_lock:
            self._next_id += 1
            request_id = self._next_id
            done: tuple[threading.Event, list[dict[str, Any]]] = (threading.Event(), [])
            self._pending[request_id] = done
            line = json.dumps({"command": list(args), "request_id": request_id}) + "\n"
            try:
                self._sock.sendall(line.encode())
            except OSError as exc:
                self._pending.pop(request_id, None)
                raise MpvError(repr(exc)) from exc
        if not done[0].wait(COMMAND_TIMEOUT_S):
            self._pending.pop(request_id, None)
            raise MpvError(f"no answer to {args[0]}")
        answer = done[1][0]
        if answer.get("error") != "success":
            raise MpvError(f"{args[0]}: {answer.get('error')}")
        return answer.get("data")

    def _read(self) -> None:
        assert self._sock is not None
        with contextlib.suppress(OSError), self._sock.makefile("rb") as stream:
            for raw in stream:
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                if "event" in message:
                    try:
                        self._on_event(message)
                    except Exception:
                        log.exception("mpv event %s", message.get("event"))
                    continue
                waiting = self._pending.pop(message.get("request_id"), None)
                if waiting is not None:
                    waiting[1].append(message)
                    waiting[0].set()

    def stop(self, timeout_s: float = 2.0) -> None:
        """Close the window: quit, then terminate, then kill."""
        self.stopping = True
        if self._process is None:
            return
        if self._process.poll() is None:
            with contextlib.suppress(MpvError):
                self.command("quit")
            try:
                self._process.wait(timeout_s)
            except subprocess.TimeoutExpired:
                self._process.terminate()
                try:
                    self._process.wait(timeout_s)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait()
        if self._sock is not None:
            self._sock.close()
        self._socket_path.unlink(missing_ok=True)
