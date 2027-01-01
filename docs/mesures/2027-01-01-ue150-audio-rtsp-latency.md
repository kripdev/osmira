# Measurements — UE150 stream audio and RTSP vs picture latency (2027-01-01)

On the Canon CR-N300, the audio of the stream delayed the picture by
~135–170 ms (`2026-12-19-canon-cr-n300-video.md`). Same question for the
Panasonic AW-UE150, and first measurement of its RTSP output.

**In short**: turning the audio off gains nothing in SRT, ~45 ms in RTSP.
RTSP H.265 1080p50 without audio gives **~210 ms** from head motion to
picture, against ~295–315 ms in SRT, read directly from the camera.

## Setup

- AW-UE150, firmware V3.20, `192.168.105.51`, filming an empty, lit set.
- Read **directly** by the laptop, on the camera network (ping 0.8 ms), no
  MediaMTX: do not compare with the ~350 ms of 2026-11-29, measured
  through MediaMTX.
- Method A (`protocol-ptz-to-picture-latency.md`): head motion → picture, by
  cross-correlation. One series = 4 out-and-back pans at speed code 65 (8
  moves). It includes capture, encoding, network, SRT buffer (20 ms) and
  decoding on the laptop, not the encoder alone.
- RTSP: `rtsp://<camera>/MediaInput/h265/stream_1`, ffmpeg's default
  transport (UDP tried first), no authentication asked.
- No preset stored, deleted or recalled.

## Results (H.265 Main, 1920×1080)

| Stream | Audio | Head → picture | Each move | Correlation of the series |
|---|---|---|---|---|
| SRT 50 fps, 16 384 kb/s | off | 315 ms | 305–330 | 0.99 |
| SRT 50 fps, 16 384 kb/s | on | 295 ms | 285–300 | 0.99 |
| RTSP 25 fps, 14 336 kb/s | on | 290 ms | 280–300, one at 165 | 0.93 |
| RTSP 25 fps, 14 336 kb/s | off | 245 ms | 240–250 | 0.99 |
| **RTSP 50 fps, 16 384 kb/s** | **off** | **~200 ms** | 170–220, one left out | 0.67 (see below) |
| **RTSP 50 fps, 16 384 kb/s** | **off** | **~220 ms** | 200–240, one left out | 0.63 (see below) |

Mechanical start after the command: ~75 ms, as on 2026-11-29.

The two RTSP 50 fps series have a poor overall correlation because of one
move each; their value is the mean of the 7 other moves, all at 0.97 or
more:

- first series, move 6 (correlation 0.09): the picture goes on changing
  after the head has stopped, probably something passing in the shot;
- second series, move 2 (0.58): the picture is frozen for ~0.7 s, then
  jumps; ffmpeg logged `Could not find ref with POC` during the series.
  Probably lost packets over RTP/UDP, **not confirmed**.

## Audio: what the setting does

| | `audio_transmit=0` | `audio_transmit=1` |
|---|---|---|
| SRT | AAC track **still there**, ~130 kb/s, silent (−91 dB), also after a camera restart | AAC track, silent too |
| RTSP | **no audio track**, video only (as in the Web Control supplement, §12.1) | AAC track |

Silence with the audio on is probably an audio input with nothing plugged
in (the supplement says the camera then sends silence).

- In SRT the 20 ms between "on" and "off" is not a gain of the audio: one
  series each, the camera restarted in between, and sessions differ by up
  to 50 ms.
- In RTSP the gain (~45 ms) is well above the spread of the moves, with one
  series each.

## Changing the settings

Admin level, Digest, `POST` (as on 2026-11-29):

- audio: `/cgi-bin/set_audio`, `audio_transmit=0|1&audio_bitrate=128`, live;
- RTSP H.265: `/cgi-bin/set_stream_mode`, `mode=h265`; RTSP H.265 has **its
  own encoder settings** (found at 25 fps, 14 336 kb/s, second channel in
  720p25), apart from those of `srt_h265`;
- 50 fps: `/cgi-bin/set_h265`,
  `h265_transmit=1&h265_resolution=1920&framerate=50&h265_bandwidth=16384`,
  taken live in this mode.

No camera restart, head position unchanged.

## Not as planned

- The SRT listener sometimes refuses a new reader, or leaves it waiting,
  after the previous one left (several times today, even 10 s later). Cause
  not found. One series ran without any picture because of it and was
  discarded. `ptz_latency_probe.py` now checks that frames arrive before it
  moves the camera.

## Restored

RTSP channel back to 25 fps, 14 336 kb/s; mode `srt_h265` (1920, 50 fps,
16 384 kb/s), audio on as found before the RTSP tests; all settings read
back identical, SRT stream received, head at its start position.

## Left to do

1. SRT and RTSP (50 fps, no audio) **through MediaMTX**, in the same
   session: the player reads SRT only, so MediaMTX has to pull the RTSP
   stream (ADR 0027). The detour added ~50–60 ms on the FR7.
2. RTSP stability over a longer time (lost packets, UDP against TCP).
3. The FR7 with its stream audio off.
