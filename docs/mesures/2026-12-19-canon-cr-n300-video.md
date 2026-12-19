# Measurements — Canon CR-N300 stream settings and latency (2026-12-19)

Follow-up of `2026-12-09-canon-cr-n300.md` ("Still to try", items 1, 2 and
4): does a stream setting of the camera shorten its picture latency, and
can the camera send SRT? Protocol sheet: `docs/drivers/Canon_CR-N300.md`.

## Setup

- Same camera and bench as on 2026-12-09: Canon CR-N300, firmware 1.1.1,
  WebView protocol 5.0.0, plugged straight into the laptop (USB Ethernet,
  `192.168.100.1`), filming a room.
- Stream settings changed through the settings API of the web app
  (`/admin/config`, found today, § Settings API), all of them saved first
  and checked identical at the end.
- Latency with `tools/canon_latency_probe.py` (methods A and A′ of
  `camera-comparison.md`), RTSP over **UDP**, read on the laptop with
  ffmpeg in low-delay mode; pan 15 °/s, 5 trials (10 moves) per line.
- Image settings for the measurements: stabilizer off, shutter priority
  1/100 (`is=off`, `shooting=manual`, `exp=tv`, `me.shutter=100`); factory
  values put back at the end (`exp=auto`, `shooting=fullauto`, `is=on1`).
- No preset stored or deleted. The pan trials drift a little (4.37° after
  the series): the camera was put back with `pan=0` (absolute position).

## Settings API

The web app (`/admin/`, Digest, administrator account) reads and writes
the camera settings with one CGI, `/admin/config`. Keys are short codes;
those of a stream take a suffix `-0` (main), `-1` (sub 1), `-2` (sub 2).

| Action | Request | Answer |
|---|---|---|
| Read | `GET /admin/config?lg=ja&el=dc02-0,dc07-0` | `Status=0`, then `Val<key>=<value>` per line |
| Check a value, nothing applied | `POST lg=ja&pt=9&em=2&dc07-0=5` | `Status=0`, `reboot=0` (or `SettingError=…`) |
| Save | `POST lg=ja&pt=4&em=2&<key>=<value>&…` | `Status=0`, `reboot=0\|1` |
| Close the edit (the web app does it after a save) | `POST lg=ja&pt=5&em=2` | `Status=0` |
| Restart to apply (when the save answered `reboot=1`) | `POST lg=ja&pt=6&em=2` | not used |

Stream keys (values from the web app):

| Key | Setting | Values |
|---|---|---|
| `dc02` | codec | `0` JPEG, `1` H.264, `2` H.265 |
| `dc22` | picture size | `1920x1080`, `1280x720`, `640x360` (sub 1: `640x360` only) |
| `dc06` | frame rate (at 50 Hz) | `7` 50, `6` 25, `5` 12.5, `3` 5 fps; sub 1 up to 25 |
| `dc07` | I-frame interval | `0` ALL-I (not with H.265), `5` 0.5 s, `10` 1 s |
| `dc08` | bit rate control | `0` CBR, `1` VBR |
| `dc09` | target bit rate | kb/s |
| `dc10` / `dc11` | H.264 / H.265 profile | |
| `dp10` | frame frequency of the camera | `5000` = 50 Hz |

Every stream change below was taken live: `reboot=0`, picture back in a
few seconds. The camera read `dc08-0=1` before the session, so its main
stream was **VBR** 20 Mb/s, not CBR as written on 2026-12-09.

## SRT: not in firmware 1.1.1

The settings guide describes SRT (caller or listener, latency, stream ID,
AES), but this firmware has none of it: the web app has no SRT setting
(only RTSP, RTP multicast, RTMP, NDI|HX), and the camera knows no such key.
SRT probably needs a newer firmware (not tried).

## Command to picture

Main stream 1920×1080 50 fps unless noted, RTSP over UDP.

| Stream | Head → picture (A) | Command → picture (A′) | Picture follows a stop (median) |
|---|---|---|---|
| H.264 VBR 20 Mb/s, I every 1 s (as found), series 1 | 445 ms (0.91) | 725 ms (0.93) | 700 ms |
| Same, series 2 (end of the session) | 390 ms (0.92) | 690 ms (0.94) | 658 ms |
| H.264 VBR 20 Mb/s, **ALL-I** (checked: 136 I frames out of 136) | 435 ms (0.85) | 740 ms (0.88) | 709 ms |
| H.264 VBR 20 Mb/s, I every 0.5 s | 410 ms (0.93) | 715 ms (0.94) | 696 ms |
| **H.265** Main VBR 20 Mb/s, I every 1 s | 415 ms (0.90) | 685 ms (0.95) | 663 ms |
| H.264 **CBR 6 Mb/s**, I every 1 s | 400 ms (0.90) | 685 ms (0.93) | 660 ms |
| **Sub stream 1**: H.264 640×360 25 fps VBR 6 Mb/s | **640 ms** (0.89) | **910 ms** (0.96) | 970 ms |

In brackets: correlation of the cross-correlation. Mechanical start after
the command: 230–285 ms (median per line), as on 2026-12-09.

## Outcome

- **No stream setting shortens the picture**: codec, I-frame interval
  (ALL-I included) and bit rate all land within 390–445 ms, and the same
  setting measured twice gave 445 then 390 ms. The ~400 ms are inside the
  camera, before the stream.
- **The sub stream is slower** (~640 ms): 25 fps, as on the other cameras
  (encoders count their delay in frames).
- For Osmira: the main stream in **H.265** suits the Pi player best (HEVC
  decoder, ADR 0020) and costs nothing here; but without SRT, the camera
  can only reach a Pi through MediaMTX pulling its RTSP (`media.pull_url`,
  ADR 0027).
- The settings API lets a tool (or later a driver) set the stream without
  the web page. The web app also stores presets with
  `/-wvhttp-01-/preset/set?…`: found, not tried (presets are never written
  during tests).

## Still to try

1. A newer firmware, if it brings SRT: SRT direct, then pulled by MediaMTX.
2. The whole Osmira path: MediaMTX pulling the RTSP (UDP), then
   `osmiracam-window` on the laptop or `osmiracam-player` on the Pi; the
   Core accepts only SRT sources, so the camera needs a media server.
