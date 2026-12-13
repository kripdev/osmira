"""A test pattern as the Core describes it in the instance configuration (ADR 0029).

The Core checks the values; this module checks them again so that a wrong
pattern fails alone, with a clear message in the status, instead of
stopping the others.
"""

from dataclasses import dataclass
from typing import Any, Literal

BACKGROUNDS = ("moving", "bars")
CODECS = ("hevc", "h264")
OUTPUT_MODES = ("publish", "listener")


class PatternError(ValueError):
    """A pattern that cannot be made (bad value, no encoder, no FFmpeg)."""


@dataclass(frozen=True)
class Output:
    """Where the pattern goes: published to a media server, or an SRT listener."""

    mode: Literal["publish", "listener"]
    port: int
    # publish: address of the media server's SRT listener and its path.
    host: str | None = None
    stream_id: str | None = None
    latency_ms: int = 20


@dataclass(frozen=True)
class Pattern:
    id: str
    label: str
    background: Literal["moving", "bars"] = "moving"
    text: bool = True
    flash: bool = False
    beep: bool = False
    codec: Literal["hevc", "h264"] = "hevc"
    encoder: str = "auto"
    width: int = 1920
    height: int = 1080
    fps: int = 50
    bitrate_kbps: int = 8000
    output: Output = Output(mode="listener", port=9100)

    @classmethod
    def from_config(cls, data: dict[str, Any]) -> "Pattern":
        """Raises PatternError with a readable message."""
        try:
            pattern_id = str(data["id"])
            out = data["output"]
            output = Output(
                mode=_choice(out.get("mode"), OUTPUT_MODES, "output.mode"),
                port=_int(out.get("port"), "output.port", 1, 65535),
                host=out.get("host") or None,
                stream_id=out.get("stream_id") or None,
                latency_ms=_int(out.get("latency_ms", 20), "output.latency_ms", 0, 10000),
            )
            if output.mode == "publish" and not (output.host and output.stream_id):
                raise PatternError("output: publish needs host and stream_id")
            return cls(
                id=pattern_id,
                label=str(data.get("label") or pattern_id),
                background=_choice(data.get("background", "moving"), BACKGROUNDS, "background"),
                text=bool(data.get("text", True)),
                flash=bool(data.get("flash", False)),
                beep=bool(data.get("beep", False)),
                codec=_choice(data.get("codec", "hevc"), CODECS, "codec"),
                encoder=str(data.get("encoder") or "auto"),
                width=_even(_int(data.get("width", 1920), "width", 64, 7680), "width"),
                height=_even(_int(data.get("height", 1080), "height", 64, 4320), "height"),
                fps=_int(data.get("fps", 50), "fps", 1, 120),
                bitrate_kbps=_int(data.get("bitrate_kbps", 8000), "bitrate_kbps", 100, 200000),
                output=output,
            )
        except (KeyError, TypeError, AttributeError) as exc:
            raise PatternError(f"incomplete pattern: {exc!r}") from exc


def _choice(value: object, allowed: tuple[str, ...], name: str) -> Any:  # noqa: ANN401
    if value not in allowed:
        raise PatternError(f"{name}: {value!r} is not one of {', '.join(allowed)}")
    return value  # one of the Literal values of the field


def _int(value: object, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise PatternError(f"{name}: {value!r} is not an integer from {low} to {high}")
    return value


def _even(value: int, name: str) -> int:
    if value % 2:
        raise PatternError(f"{name}: {value} must be even (4:2:0 video)")
    return value
