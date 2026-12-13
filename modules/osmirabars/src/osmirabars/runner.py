"""Keeps one FFmpeg running for one pattern (ADR 0029).

FFmpeg writes its progress on stdout (`-progress pipe:1`: frame=, fps=...)
and its errors on stderr; the runner keeps the frame rate and the last
error line for the status. When FFmpeg stops, it is started again: soon
after a run that lasted (a listener whose reader left), later and later
after quick failures (bad encoder, unreachable media server).
"""

import asyncio
import logging
import subprocess
import time
from collections.abc import Callable
from typing import Any

from osmirabars.pattern import PatternError

log = logging.getLogger(__name__)

# Restart delays: after a run of at least LONG_RUN_S, RETRY_MIN_S; after
# quick failures, doubled each time up to RETRY_MAX_S.
RETRY_MIN_S = 2.0
RETRY_MAX_S = 30.0
LONG_RUN_S = 10.0
STOP_TIMEOUT_S = 5.0

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class PatternRunner:
    def __init__(
        self,
        pattern_id: str,
        make_argv: Callable[[], list[str]],
        *,
        listener: bool,
        retry_min_s: float = RETRY_MIN_S,
        retry_max_s: float = RETRY_MAX_S,
        long_run_s: float = LONG_RUN_S,
    ) -> None:
        """`make_argv` builds the command at each start (the clock shifts change);
        it may raise PatternError (no encoder...)."""
        self.pattern_id = pattern_id
        self._make_argv = make_argv
        self._listener = listener
        self._retry_min_s = retry_min_s
        self._retry_max_s = retry_max_s
        self._long_run_s = long_run_s
        self._task: asyncio.Task[None] | None = None
        self._process: asyncio.subprocess.Process | None = None
        self._stopping = False
        self.state = "stopped"
        self.encoder: str | None = None
        self.fps: float | None = None
        self.frames = 0
        self.starts = 0
        self.last_error: str | None = None
        self._stderr_tail: str | None = None  # last error line of the current run

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stopping = False
            self._task = asyncio.create_task(self._run(), name=f"pattern-{self.pattern_id}")

    async def stop(self) -> None:
        self._stopping = True
        await self._terminate()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.state = "stopped"
        self.fps = None

    def status(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "encoder": self.encoder,
            "fps": self.fps,
            "frames": self.frames,
            "starts": self.starts,
            "last_error": self.last_error,
        }

    async def _run(self) -> None:
        delay = self._retry_min_s
        while not self._stopping:
            self.state = "starting"
            self.fps = None
            self.frames = 0
            started = time.monotonic()
            try:
                argv = await asyncio.to_thread(self._make_argv)
                self.encoder = argv[argv.index("-c:v") + 1] if "-c:v" in argv else None
                self._process = await asyncio.create_subprocess_exec(
                    *argv,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    creationflags=_NO_WINDOW,
                )
            except (PatternError, OSError) as exc:
                self._fail(str(exc))
            else:
                self.starts += 1
                if self._listener:
                    self.state = "listening"  # FFmpeg waits for a reader before its first frame
                code = await self._watch(self._process)
                if self._stopping:
                    return
                if self._listener and self.frames > 0:
                    # Its reader left: a listener's normal end, listen again soon.
                    log.info("pattern %s: reader left, listening again", self.pattern_id)
                    self.state = "listening"
                    self.fps = None
                    await asyncio.sleep(self._retry_min_s)
                    delay = self._retry_min_s
                    continue
                self._fail(self._stderr_tail or f"FFmpeg exited (code {code})")
            ran = time.monotonic() - started
            delay = self._retry_min_s if ran >= self._long_run_s else delay
            log.warning(
                "pattern %s: %s; starting again in %.1f s", self.pattern_id, self.last_error, delay
            )
            await asyncio.sleep(delay)
            if ran < self._long_run_s:
                delay = min(delay * 2, self._retry_max_s)

    def _fail(self, message: str) -> None:
        self.state = "failed"
        self.fps = None
        self.last_error = message

    async def _watch(self, process: asyncio.subprocess.Process) -> int:
        """Reads FFmpeg's progress and errors until it exits."""
        self._stderr_tail: str | None = None
        assert process.stdout is not None and process.stderr is not None
        await asyncio.gather(self._progress(process.stdout), self._errors(process.stderr))
        return await process.wait()

    async def _progress(self, stream: asyncio.StreamReader) -> None:
        async for raw in stream:
            key, _, value = raw.decode(errors="replace").strip().partition("=")
            if key == "frame" and value.isdigit():
                self.frames = int(value)
                if self.frames > 0 and self.state != "running":
                    self.state = "running"
                    self.last_error = None  # kept until the pattern runs again
            elif key == "fps":
                try:
                    self.fps = round(float(value), 1)
                except ValueError:
                    pass

    async def _errors(self, stream: asyncio.StreamReader) -> None:
        async for raw in stream:
            line = raw.decode(errors="replace").strip()
            if line:
                self._stderr_tail = line[-300:]  # becomes last_error if FFmpeg fails
                log.debug("pattern %s: %s", self.pattern_id, line)

    async def _terminate(self) -> None:
        process = self._process
        if process is None or process.returncode is not None:
            return
        # SIGTERM: FFmpeg ends its stream; on Windows TerminateProcess (no
        # signal to a child without a console), harmless for a live stream.
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), STOP_TIMEOUT_S)
        except TimeoutError:
            process.kill()
            await process.wait()
