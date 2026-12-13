# osmirabars — test patterns

Decision: [ADR 0029](../../docs/decisions/0029-osmirabars-test-patterns.md).
A module of the Osmira agent: an `osmirabars` instance makes test patterns
with FFmpeg, one process per pattern. Each pattern is a source of the Core
(a generated source), shown by any node. Windows first (the MediaMTX PC),
the same code on Linux.

## What a pattern is

The Core sends the patterns in the instance configuration:

```json
{
  "version": "sha256:…",
  "patterns": [
    {
      "id": "src-k7m2q9", "label": "BARS 1",
      "background": "moving", "text": true, "flash": true, "beep": false,
      "codec": "hevc", "encoder": "auto",
      "width": 1920, "height": 1080, "fps": 50, "bitrate_kbps": 8000,
      "output": {"mode": "publish", "host": "10.7.1.20", "port": 8890,
                 "stream_id": "bars1", "latency_ms": 20}
    }
  ]
}
```

| Field | Values | Default |
|---|---|---|
| `background` | `moving` (FFmpeg `testsrc2`) \| `bars` (`smptehdbars`) | `moving` |
| `text` | label (top), time of day to the ms and frame number (bottom) | `true` |
| `flash` | white square in the middle, the first 2 frames (≥ 40 ms) of each second | `false` |
| `beep` | 1 kHz on the same frames (AAC track) | `false` |
| `codec`, `encoder` | `hevc` \| `h264`; `auto` or an encoder of the catalog | `hevc`, `auto` |
| `width`, `height`, `fps`, `bitrate_kbps` | | 1920, 1080, 50, 8000 |
| `output.mode` | `publish` (to MediaMTX: `host`, `port`, `stream_id`) \| `listener` (`port`, one reader) | |
| `output.latency_ms` | SRT latency | 20 |

One key frame per second, no B-frames, constant bit rate. The time and the
flash follow the system clock read when FFmpeg starts, then FFmpeg's own
timing (NTP accuracy: later, with the photodiode measurement).

Changing a pattern restarts only that pattern. A pattern that fails (bad
value, encoder that does not work, media server unreachable) is started
again 2 s later, then up to every 30 s; the others go on. A listener whose
reader left listens again at once.

## Settings and catalog

FFmpeg is **installed separately**: in the PATH of the service, or
`ffmpeg = "…"` in `[osmirabars]` of `agent.toml` (see
`agent/agent.toml.example`); `font` gives another font file.

At start, the agent asks FFmpeg for its version and tries each known
encoder for one second (NVENC, Quick Sync, AMF, VAAPI, then libx265 /
libx264), from the service itself: the catalog sends the ones that work.

```json
{"osmirabars": {"ffmpeg": "9.0.2-essentials_build-www.gyan.dev", "error": null,
                "encoders": {"hevc": ["hevc_qsv", "libx265"], "h264": ["h264_qsv", "libx264"]}}}
```

## Status

Per pattern: `state` (`starting`, `listening`, `running`, `failed`,
`stopped`), `encoder`, `fps` produced, `frames`, `starts`, `last_error`
(FFmpeg's last error line).

## Install

With the agent, next to another module (ADR 0029):

```powershell
.\agent\windows\install.ps1 update -Package osmira-mediamtx,osmirabars
```

## Tests

`uv run pytest`: a fake FFmpeg (`tests/fake_ffmpeg.py`) on Linux and
Windows; when FFmpeg is installed, a real one-second encode checks the
filters of a pattern.
