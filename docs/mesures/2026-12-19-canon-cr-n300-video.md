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

## SRT: not in firmware 1.1.1 (added by 1.2.0, § Firmware 1.8.0)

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

## Firmware 1.8.0: SRT

The user then updated the camera to firmware **1.8.0** (latest on
canon.jp, 2026-10-15; SRT came with 1.2.0). Settings were kept by the
update. The web app moved to `/pages/` (new bundle) but still uses
`/admin/config` with the same keys; SRT keys:

| Key | Setting | Notes |
|---|---|---|
| `ij00` | SRT on | `1` needs the main stream in **CBR** (`dc08-0=0`), else `C005 illegal combination` |
| `ij20` | mode | `1` listener (default), else caller (`ij21` address, `ij22` port) |
| `ij23` | listening port | default 5100 |
| `ij25` | SRT latency, ms | 20 minimum (10 is out of range); default 250 |
| `ij26`, `ij27`, `ij38` | stream ID, encryption algorithm (`0` off), passphrase | |
| `ij29` | adaptive bit rate | `0` off |
| `ij40`, `ij41`, `ij42` | connect at start, reconnect after a break, delay | |

SRT on, listener, latency 20 ms: the stream is H.264 **Main** (High over
RTSP) or H.265 Main 1080p50, read with
`srt://<camera>:5100?mode=caller&latency=20000`. Same method as above,
image settings for the measurements, main stream CBR 20 Mb/s:

| Stream (firmware 1.8.0) | Mechanical start | Head → picture (A) | Command → picture (A′) |
|---|---|---|---|
| **SRT H.264** CBR 20 Mb/s | 132 ms | **345 ms** (0.90) | **540 ms** (0.95) |
| Same, repeated | 124 ms | 340 ms (0.91) | 525 ms (0.95) |
| **SRT H.265** CBR 20 Mb/s | 131 ms | 345 ms (0.90) | 545 ms (0.95) |
| RTSP H.264 over UDP, CBR 20 Mb/s (same session) | 147 ms | 410 ms (0.86) | 605 ms (0.94) |
| SRT H.264, **camera output (HDMI/SDI) in 1080i50** (`dp20=2`) | 122 ms | 345 ms (0.89) | 540 ms (0.92) |

- **SRT is ~65 ms faster than RTSP over UDP** (340–345 against 410 ms),
  in H.264 as in H.265.
- **The head starts sooner on 1.8.0**: 125–145 ms after the command
  against 230–290 ms on 1.1.1, so the command → picture goes down to
  ~530 ms in SRT (725–766 ms in RTSP/UDP on 1.1.1).
- **Output in 1080i50 changes nothing on the stream** (unlike the FR7,
  whose 1080i output caps the stream at 25 fps): the SRT and RTSP streams
  stay 1080p50 progressive, 50 different pictures per second (no repeated
  frame during the moves), same latency. The camera can feed the
  production in 1080i and Osmira in 1080p50 at the same time. Output put
  back to 1080p (`dp20=1`) afterwards; the change needed no restart.
- Left on the camera at the end (after all the tests below): SRT on
  (listener 5100, latency 20 ms, **no audio**), main stream **H.265** CBR
  20 Mb/s, I every 1 s; RTSP audio on; image settings back to factory.

## Audio delays the picture by ~135–170 ms

All the measurements above ran with the audio of the stream on (factory:
AAC in the SRT stream, `ij10=1`; AAC track in RTSP, `ig20-0=1`). Turning
it off, same session, firmware 1.8.0, SRT latency 20 ms, H.264 CBR 20 Mb/s:

| Stream | Audio | Head → picture (A) | Command → picture (A′) |
|---|---|---|---|
| SRT | **off** (`ij10=0`) | **200 ms** (0.91) | **385 ms** (0.96) |
| SRT | off, repeated | 200 ms (0.90) | 400 ms (0.96) |
| SRT | on | 335 ms (0.89) | 530 ms (0.95) |
| RTSP over UDP | on | 385 ms (0.78) | 580 ms (0.86) |
| RTSP over UDP | **off** (`ig20-0=0`) | **215 ms** (0.77) | 420 ms (0.78) |

- **The audio costs ~135 ms in SRT and ~170 ms in RTSP.** Over RTSP the
  audio is a separate RTP stream that the reader ignores (`-an`), so the
  delay is **in the camera**: it holds the picture back to keep it in
  step with the audio.
- Without audio, SRT gives **~200 ms from head motion to the picture** and
  ~390 ms from the command: the best camera of the bench with the FR7
  (~200 ms, method B, read directly).
- Osmira plays no audio (the player decodes video only): **turn the audio
  of the stream off** on a CR-N300 driven through Osmira.
- After the test: SRT audio left **off** (user's choice), RTSP audio back on.

## SRT H.265 without audio: no setting goes below ~200 ms

H.265 is the target format (HEVC decoder of the Pi, ADR 0020). SRT
listener, latency 20 ms, no audio, image settings for the measurements;
one setting changed at a time:

| H.265 main stream | Head → picture (A) | Command → picture (A′) |
|---|---|---|
| 1080p50 CBR 20 Mb/s, I every 1 s | 220 ms (0.80) | 405 ms (0.88) |
| Same, repeated (end of the series) | 215 ms (0.90) | 405 ms (0.93) |
| CBR 10 Mb/s | 195 ms (0.87) | 390 ms (0.95) |
| I every 0.5 s | 220 ms (0.90) | 410 ms (0.95) |
| I every 2 s (new in firmware 1.7.0) | 225 ms (0.90) | 420 ms (0.94) |
| 1280×720 50 fps | 210 ms (0.91) | 400 ms (0.96) |
| Noise reduction manual 0 (factory: auto) | 205 ms (0.89) | 395 ms (0.96) |
| Reader decoding on one thread (`-threads 1`) | 215 ms (0.90) | 420 ms (0.95) |
| Adaptive bit rate on (`ij29=1`), two series | 215 ms (0.91, 0.90) | 405–410 ms (0.96, 0.94) |
| Adaptive bit rate off again (same session) | 220 ms (0.91) | 405 ms (0.96) |

- Everything lands in **195–225 ms**: bit rate, I-frame interval, picture
  size, noise reduction and adaptive bit rate change nothing measurable. The reader's
  decoder holds nothing back either (one thread = default). The ~200 ms
  are the camera's own pipeline; the 150–200 ms goal is only reachable
  with the Pi's decoder and display adding very little.
- **Adaptive bit rate costs nothing** on a clean link (direct cable, no
  loss): same latency on or off. How it behaves when the network degrades
  (lower bit rate, more delay?) was not tested; left off.
- With SRT on, the main stream cannot go above ~20 Mb/s (`C005 illegal
  combination` with `ij00`/`ij27` at 40 Mb/s; the `pt=9` check alone does
  not catch it).
- **The SRT listener takes one reader at a time**: a second caller is
  rejected (`Application-defined rejection reason`). A reader killed
  without closing keeps the place for a few seconds. Several nodes need
  MediaMTX in between (or the camera as caller to MediaMTX).
- VAAPI decoding on the laptop failed at the start of this stream (FFmpeg
  `hevc` hwaccel error); not a camera matter, not pursued.

## Outcome

- **Turning the audio off saves ~135–170 ms** (§ Audio): ~200 ms head →
  picture in SRT. It is the only setting that matters, with SRT.
- **SRT H.265 without audio: 195–225 ms whatever the video settings**
  (§ SRT H.265); the SRT listener takes one reader only.
- **No video setting shortens the picture**: codec, I-frame interval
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

1. SRT through MediaMTX (pulled with `?latency=20`), then the whole Osmira
   path: the camera as an SRT source of the Core, `osmiracam-window` on the
   laptop or `osmiracam-player` on the Pi.
2. The output keys at 50 Hz: `dp20` `0` 720p, `1` 1080p, `2` 1080i;
   `dp21` SDI level A (`0`) or B.
