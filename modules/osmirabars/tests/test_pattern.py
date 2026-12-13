"""A pattern read from the Core's configuration (ADR 0029)."""

import pytest

from osmirabars.pattern import Output, Pattern, PatternError

LISTENER = {"mode": "listener", "port": 9101}


def test_defaults_are_1080p50_hevc_8_mbps():
    pattern = Pattern.from_config({"id": "src-a", "label": "BARS 1", "output": LISTENER})

    assert (pattern.width, pattern.height, pattern.fps) == (1920, 1080, 50)
    assert (pattern.codec, pattern.encoder, pattern.bitrate_kbps) == ("hevc", "auto", 8000)
    assert (pattern.background, pattern.text, pattern.flash, pattern.beep) == (
        "moving",
        True,
        False,
        False,
    )
    assert pattern.output == Output(mode="listener", port=9101, latency_ms=20)


def test_publish_needs_the_server_and_the_path():
    with pytest.raises(PatternError, match="publish needs host and stream_id"):
        Pattern.from_config({"id": "src-a", "output": {"mode": "publish", "port": 8890}})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"codec": "vp9"}, "codec"),
        ({"background": "snow"}, "background"),
        ({"fps": 0}, "fps"),
        ({"width": 1921}, "even"),
        ({"bitrate_kbps": "8M"}, "bitrate_kbps"),
        ({"output": {"mode": "listener", "port": 70000}}, "output.port"),
        ({"output": None}, "incomplete"),
    ],
)
def test_a_bad_value_is_named(change, message):
    with pytest.raises(PatternError, match=message):
        Pattern.from_config({"id": "src-a", "output": LISTENER, **change})
