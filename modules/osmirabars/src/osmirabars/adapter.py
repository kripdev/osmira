"""Adapter of the osmirabars module for the Osmira agent (ADR 0029).

An osmirabars instance makes test patterns: one FFmpeg per pattern, each
one published to a media server or listening in SRT. The Core describes the
patterns in the instance configuration; each one is a source for the other
nodes (a generated source). Changing a pattern restarts only that pattern.

Settings (`[osmirabars]` in agent.toml), both optional:
  ffmpeg = "C:/ffmpeg/bin/ffmpeg.exe"   # else found in PATH
  font = "C:/Windows/Fonts/consola.ttf" # else a monospace font of the system
"""

import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any, ClassVar

from osmira_agent.adapter import Event, InstanceContext

from osmirabars import __version__, ffmpeg
from osmirabars.pattern import Pattern, PatternError
from osmirabars.runner import PatternRunner

log = logging.getLogger(__name__)


class OsmirabarsAdapter:
    module: ClassVar[str] = "osmirabars"
    version: ClassVar[str] = __version__
    # No process to report by name: other FFmpeg may run on the node.
    processes: ClassVar[dict[str, str]] = {}

    def __init__(
        self,
        context: InstanceContext,
        module_settings: dict[str, Any],
        *,
        ffmpeg_command: Sequence[str] | None = None,
        runner_options: dict[str, float] | None = None,
    ) -> None:
        """`ffmpeg_command`, `runner_options`: a fake FFmpeg and short delays in tests."""
        self._context = context
        self._ffmpeg = (
            list(ffmpeg_command)
            if ffmpeg_command is not None
            else ffmpeg.find_ffmpeg(module_settings, context.settings_dir)
        )
        self._font = ffmpeg.find_font(module_settings, context.settings_dir)
        self._runner_options = runner_options or {}
        self._version: str | None = None
        self._patterns: dict[str, Pattern] = {}
        self._runners: dict[str, PatternRunner] = {}
        self._errors: dict[str, str] = {}  # patterns refused before any start
        self._started = False
        self._ffmpeg_version: str | None = None  # known once a pattern has started

    @staticmethod
    def catalog(settings: dict[str, Any], settings_dir: Path) -> dict[str, Any]:
        """FFmpeg's version and the encoders that work on this node, per codec."""
        found = ffmpeg.probe(ffmpeg.find_ffmpeg(settings, settings_dir))
        return {"osmirabars": found}

    async def apply_config(self, config: dict[str, Any]) -> None:
        self._version = config.get("version")
        wanted: dict[str, Pattern] = {}
        self._errors = {}
        for item in config.get("patterns") or []:
            try:
                pattern = Pattern.from_config(item)
            except PatternError as exc:
                pattern_id = str(item.get("id", "?")) if isinstance(item, dict) else "?"
                self._errors[pattern_id] = str(exc)
                log.error("pattern %s refused: %s", pattern_id, exc)
                continue
            wanted[pattern.id] = pattern
        for pattern_id in list(self._runners):
            if self._patterns.get(pattern_id) != wanted.get(pattern_id):
                await self._runners.pop(pattern_id).stop()  # removed or changed
        self._patterns = wanted
        for pattern_id, pattern in wanted.items():
            if pattern_id not in self._runners:
                self._runners[pattern_id] = self._runner(pattern)
                if self._started:
                    self._runners[pattern_id].start()

    def _runner(self, pattern: Pattern) -> PatternRunner:
        label_file = self._context.state_dir / f"{pattern.id}.label.txt"

        def make_argv() -> list[str]:
            if self._ffmpeg is None:
                raise PatternError(f"FFmpeg not found: {ffmpeg.default_ffmpeg_hint()}")
            found = ffmpeg.probe(self._ffmpeg)  # in a thread: may take a few seconds once
            self._ffmpeg_version = found["ffmpeg"]
            encoder = ffmpeg.choose_encoder(pattern.codec, pattern.encoder, found["encoders"])
            # The label goes through a file: no escaping of what the user typed.
            label_file.parent.mkdir(parents=True, exist_ok=True)
            label_file.write_text(pattern.label, encoding="utf-8")
            return ffmpeg.build_command(
                self._ffmpeg, pattern, encoder, font=self._font, label_file=label_file
            )

        return PatternRunner(
            pattern.id,
            make_argv,
            listener=pattern.output.mode == "listener",
            **self._runner_options,
        )

    async def start(self) -> None:
        self._started = True
        for runner in self._runners.values():
            runner.start()

    async def handle_event(self, event: Event) -> None:
        pass  # tally, UMD, selections: not for a pattern generator

    async def status(self) -> dict[str, Any]:
        patterns: dict[str, Any] = {
            pattern_id: runner.status() for pattern_id, runner in self._runners.items()
        }
        for pattern_id, error in self._errors.items():
            patterns[pattern_id] = {"state": "failed", "last_error": error}
        return {
            "config_version": self._version,
            "ffmpeg": self._ffmpeg_version,
            "patterns": patterns,
        }

    async def stop(self) -> None:
        self._started = False
        for runner in self._runners.values():
            await runner.stop()
