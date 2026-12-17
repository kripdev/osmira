"""Read osmiracam-player.conf, as the OsmiraCam instance writes it
(player_conf.render), with the keys this engine uses."""

import configparser
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from osmiracam.player_conf import TALLY_VALUES


@dataclass
class InputConf:
    url: str = ""
    latency_ms: int = 20
    label: str = ""
    tally: str = "off"


@dataclass
class EngineConf:
    inputs: list[InputConf]
    # Input shown by each output at start (index 0 = output 1), 1-based.
    start: list[int]
    http_port: int = 8081
    http_bind: str = "127.0.0.1"
    # No new picture for this long: the input lost its signal.
    stall_timeout_ms: int = 1000
    # Delay before loading again an input that failed or lost its signal.
    reconnect_ms: int = 2000
    # The mpv program, and options added after ours ([osmiracam.player.general]
    # mpv / mpv_options in agent.toml).
    mpv: list[str] = field(default_factory=lambda: ["mpv"])
    mpv_options: list[str] = field(default_factory=list)


def read(path: Path) -> EngineConf:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(path.read_text(encoding="utf-8"))
    general = parser["general"] if parser.has_section("general") else {}

    def number(section: Mapping[str, str], key: str, default: int) -> int:
        try:
            return int(section.get(key, default))
        except ValueError:
            return default

    cameras = max(1, number(general, "cameras", 4))
    outputs = max(1, number(general, "outputs", 1))
    default_latency = number(general, "srt_latency_ms", 20)
    inputs = []
    for n in range(1, cameras + 1):
        section = parser[f"cam{n}"] if parser.has_section(f"cam{n}") else {}
        tally = section.get("tally", "off")
        inputs.append(
            InputConf(
                url=section.get("url", "").strip(),
                latency_ms=number(section, "latency_ms", default_latency),
                label=section.get("label", ""),
                tally=tally if tally in TALLY_VALUES else "off",
            )
        )
    start = [number(general, "start_camera", 1)]
    for o in range(2, outputs + 1):
        section = parser[f"output{o}"] if parser.has_section(f"output{o}") else {}
        start.append(number(section, "start_camera", 1))
    start = [s if 1 <= s <= cameras else 1 for s in start]
    return EngineConf(
        inputs=inputs,
        start=start,
        http_port=number(general, "http_port", 8081),
        http_bind=general.get("http_bind", "127.0.0.1") or "127.0.0.1",
        stall_timeout_ms=number(general, "stall_timeout_ms", 1000),
        reconnect_ms=number(general, "reconnect_ms", 2000),
        mpv=shlex.split(general.get("mpv", "mpv")) or ["mpv"],
        mpv_options=shlex.split(general.get("mpv_options", "")),
    )
