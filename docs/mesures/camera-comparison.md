# Camera comparison — latency and control protocol

Living synthesis of what was measured on each PTZ camera model, to help
choose cameras for Osmira. Each figure links to its measurement note; update
this page whenever a camera is measured again or a new model is tried.

Models so far (the CR-N300 was measured only directly on a laptop, not yet
through MediaMTX):

| | Panasonic AW-UE150 | Sony ILME-FR7 | Canon CR-N300 |
|---|---|---|---|
| Firmware tested | V3.20 | 4.00 (latest, 2026-12-01) | 1.1.1 (WebView protocol 5.0.0) |
| Lens | built-in 20× | E-mount, tested with FE PZ 28-135 mm F4 G OSS (power zoom) | built-in 20× |
| Osmira driver | `panasonic_aw` (+ declarative `panasonic_aw_http`) | `sony_cgi` | `canon_wvhttp` |
| Protocol sheet | `docs/drivers/Panasonic_AW-HUE150.md` | `docs/drivers/Sony_ILME-FR7.md` | `docs/drivers/Canon_CR-N300.md` |
| Measured | 2026-11-28 → 2026-11-30, 2027-01-01 (direct) | 2026-12-01 (camera in the dark) | 2026-12-09, 2026-12-19 (on a desk, straight on the laptop) |

## 1. Picture latency

### How it was measured — read before comparing

Two methods were used; they do not measure exactly the same thing.

| Method | What it times | Used on | Tool |
|---|---|---|---|
| **A. Head motion → picture** | real head motion (position polled) to the picture moving, by cross-correlation; excludes the command and the mechanical start | UE150 | `tools/ptz_latency_probe.py` + `ptz_latency_xcorr.py` (`protocol-ptz-to-picture-latency.md`) |
| **A′. Command → picture (motion)** | commanded pan profile (from each command to its stop) to the picture moving, by cross-correlation; **includes** the command and the mechanical start (~250 ms on the CR-N300) | CR-N300 (with A) | `tools/canon_latency_probe.py` |
| **B. Command → picture (color bars)** | HTTP command switching the color bars on/off to the first decoded frame that changes; **includes** the camera's handling of the command, so it is an upper bound of the picture path | FR7 | `tools/fr7_colorbar_latency.py` |

Both are read on the PC (`10.7.1.63`) with ffmpeg in low-delay mode, one
thread; the Pi's own decoding and display are **not** included in either.
Bars "on" are always faster than "off" on the FR7 (by 20–60 ms): the "on"
values are the closest to the pure picture path.

**Not yet comparable on equal terms**: the UE150 was not measured with
method B, nor the FR7 with method A (see §5).

### Best setting of each camera

| | UE150 | FR7 | CR-N300 |
|---|---|---|---|
| Best stream | read directly: RTSP H.265 1080p50, 16 Mb/s, **audio off**; through MediaMTX: SRT H.265 1080p50, 16–24 Mb/s (RTSP not measured there yet) | RTSP H.264 or H.265 Main 1080p50, 8–16 Mb/s | SRT H.264 or H.265 1080p50, CBR, latency 20, **audio off** (firmware 1.8.0) |
| **Read directly from the camera** | **~210 ms** in RTSP without audio (A, 2027-01-01), ~295–315 ms in SRT | **~200 ms** (B; 188–226) | **~200 ms** in SRT without audio (A, laptop, firmware 1.8.0), ~340 ms with audio; ~390 ms command → picture (A′) |
| **Through MediaMTX, SRT read (the path to the Pi)** | **~350 ms** (A; 340–365 over several sessions, up to 400) | **~267 ms** (B; 229–294) | not measured |
| Camera's MJPEG preview | ~200 ms (A) | not measured | not measured |

Even though method B includes the command handling, the FR7 is about
80 ms faster than the UE150 (in SRT) through MediaMTX. Read directly, at
their best settings, the three cameras are close: ~200–210 ms.

### Every setting measured

UE150 — method A, through MediaMTX (SRT read, latency 20 ms)
(`2026-11-29-ptz-to-picture-latency.md`, `2026-11-29-ue150-streaming-settings.md`):

| Stream | Lag |
|---|---|
| SRT H.265 1080p50, 16 384 kb/s | ~350 ms (345–400 depending on the session) |
| SRT H.265 1080p50, 20 480 kb/s | ~350 ms |
| SRT H.265 1080p50, 24 576 kb/s | ~340 ms |
| SRT H.265 1080p25, 8 192 kb/s | ~540 ms |
| SRT H.264 1080p50, 16 384 kb/s | ~400 ms |
| SRT H.264 1080p25, 10 240 kb/s | ~625 ms |
| MJPEG 320 px (camera web preview) | ~200 ms |

UE150 — method A, read **directly** on the laptop, H.265 1080p
(`2027-01-01-ue150-audio-rtsp-latency.md`):

| Stream | Audio on | Audio off |
|---|---|---|
| SRT 50 fps, 16 384 kb/s | 295 ms | 315 ms (silent AAC track still sent) |
| RTSP 25 fps, 14 336 kb/s | 290 ms | 245 ms |
| **RTSP 50 fps, 16 384 kb/s** | not measured | **~210 ms** (200 and 220, one spoiled move left out of each) |

FR7 — method B (`2026-12-01-sony-fr7-cgi.md`), median of 16 toggles:

| Stream | Read | Median | Range |
|---|---|---|---|
| SRT H.264 1080p25 16 Mb/s | direct | 348 ms | 313–388 |
| SRT H.264 720p25 16 Mb/s | direct | 355 ms | 312–381 |
| RTSP H.264 1080p25 16 Mb/s | direct | 310 ms | 286–332 |
| RTSP H.265 Main 1080p25 16 Mb/s | direct | 332–344 ms | 288–391 |
| SRT H.264 1080p50 16 Mb/s | direct | ~230 ms | 197–291 (last values spoiled) |
| **RTSP H.264 1080p50 16 Mb/s** | direct | **200 ms** | 188–226 |
| RTSP H.264 1080p50 8 Mb/s | direct | 196 ms | 179–218 |
| RTSP H.264 1080p50 32 Mb/s | direct | 225 ms | 177–281 |
| RTSP H.264 1080p50, I-frame every 50 frames | direct | 201 ms | 174–222 |
| RTSP H.265 Main 1080p50 16 Mb/s | direct | 209–219 ms | 178–268 |
| **RTSP H.265 Main 1080p50 → MediaMTX → SRT** | MediaMTX | **267 ms** | 229–294 |
| RTSP H.265 Main 1080p25 → MediaMTX → SRT | MediaMTX | 375 ms | 350–447 |
| SRT H.264 1080p25 → MediaMTX (pull `?latency=20`) → SRT | MediaMTX | 407 ms | 380–453 |
| SRT H.264 1080p25 → MediaMTX (pull, default latency) → SRT | MediaMTX | 538 ms | 469–839 |

CR-N300 — methods A and A′, read directly on the laptop
(`2026-12-09-canon-cr-n300.md`), pan 15 °/s, 10 moves:

| Stream | Head → picture (A) | Command → picture (A′) |
|---|---|---|
| RTSP H.264 1080p50 20 Mb/s, TCP, factory image settings | unusable (repeated frames, stabilizer) | — |
| RTSP H.264 1080p50 20 Mb/s, TCP, stabilizer off, shutter 1/50 | 625 ms | ~900 ms |
| **RTSP H.264 1080p50 20 Mb/s, UDP**, stabilizer off, shutter 1/50 | **440 ms** | **725–766 ms** |

2026-12-19 (`2026-12-19-canon-cr-n300-video.md`), RTSP over UDP, stabilizer
off, shutter 1/100; the same setting measured twice gave 445 then 390 ms:

| Stream | Head → picture (A) | Command → picture (A′) |
|---|---|---|
| H.264 1080p50 VBR 20 Mb/s, I every 1 s (as found) | 390–445 ms | 690–725 ms |
| H.264 1080p50 VBR 20 Mb/s, ALL-I | 435 ms | 740 ms |
| H.264 1080p50 VBR 20 Mb/s, I every 0.5 s | 410 ms | 715 ms |
| H.265 Main 1080p50 VBR 20 Mb/s | 415 ms | 685 ms |
| H.264 1080p50 CBR 6 Mb/s | 400 ms | 685 ms |
| Sub stream H.264 640×360 25 fps | 640 ms | 910 ms |
| **Firmware 1.8.0, SRT H.264 or H.265 CBR 20 Mb/s, latency 20** | **340–345 ms** | **525–545 ms** |
| Firmware 1.8.0, RTSP H.264 UDP CBR 20 Mb/s | 410 ms | 605 ms |
| **Firmware 1.8.0, SRT H.264, audio off** | **200 ms** | **385–400 ms** |
| Firmware 1.8.0, RTSP H.264 UDP, audio off | 215 ms | 420 ms |
| Firmware 1.8.0, **SRT H.265, audio off** (any bit rate, I interval, 720p/1080p, ABR on or off) | **195–225 ms** | 390–420 ms |

FR7 through MediaMTX: `2026-12-01-fr7-srt-h264-via-mediamtx.md`. On the Pi,
add the decoder: ~40 ms in H.264, ~5 ms in HEVC (ADR 0020).

### What the cameras teach

- **Frame rate is the setting that matters**: 25 → 50 fps saves ~110 ms
  (FR7) to ~200 ms (UE150). Encoders count their delay in frames.
- Bit rate, picture size and I-frame mode change nothing measurable (CR-N300:
  ALL-I included).
- Codec: H.265 ~50 ms better than H.264 on the UE150; no difference on the
  FR7 nor on the CR-N300.
- MediaMTX + SRT 20 ms add ~50–60 ms (FR7, direct vs MediaMTX). A source
  that MediaMTX **pulls in SRT** needs `?latency=20` in its URL, or the
  chain gets ~130 ms slower.
- FR7 at 25p through MediaMTX: RTSP/H.265 is ~30 ms faster than SRT/H.264
  on a PC, ~65 ms on the Pi (H.264 decoder delay).
- CR-N300: its factory **image stabilizer** delays the picture of a pan
  (it moves late, then jumps) and its **auto slow shutter** repeats frames
  in a dim room: turn both off for remote driving. RTSP over TCP adds
  ~180 ms against UDP on the reader's side.
- CR-N300: the **audio of the stream** delays the picture by ~135–170 ms
  (the camera keeps them in step): turn it off, Osmira plays no audio.
  On the UE150 it costs ~45 ms in RTSP; in SRT the setting changes nothing
  (a silent track is always sent). Not checked on the FR7.
- UE150: **RTSP is ~85–105 ms faster than SRT** read directly (50 fps, no
  audio in RTSP); through MediaMTX still to measure.
- On every camera, most of the delay is **inside the camera**; the 150–200 ms goal
  is not reached yet: ~200 ms at best, read directly, before the Pi.

## 2. Streaming options

| | UE150 | FR7 | CR-N300 |
|---|---|---|---|
| SRT | listener or caller, **H.264 or H.265** | listener or caller, **H.264 only** (fixed by Sony) | since firmware 1.2.0 (tested on 1.8.0): listener or caller, H.264 Main or H.265, **CBR only**, latency ≥ 20 ms; absent from 1.1.1 |
| RTSP | H.264 or H.265, `rtsp://…/MediaInput/h265/stream_1`, own encoder settings; tested in H.265 | H.264 or H.265, `rtsp://…/media/video1`, TCP | H.264 or H.265, `rtsp://…:554/rtpstream/config1` (main), Digest; tested in H.264 and H.265, UDP faster than TCP |
| NDI | NDI HX2 (not tested) | NDI\|HX2, H.264/H.265, licence included (not tested) | NDI\|HX (off; forces H.264; not tested) |
| 50 fps stream | yes, in SRT H.265 at 16–24 Mb/s and RTSP H.265 at 16 Mb/s | only when the camera output is **1080p** (output in 1080i caps the stream at 25 fps); this also changes the SDI/HDMI output | yes, 1080p50 at the factory frame frequency 50 Hz (4K not at 50), **also with the output in 1080i50** (stream unchanged, 2026-12-19) |
| Change settings by CGI | yes, SRT stream stopped first, `POST` | yes, `GET`, live (picture back in a few seconds) | yes, `POST /admin/config` of the web app (not documented), live, Digest administrator |
| Fits the Pi player (HEVC 8-bit or H.264, ADR 0020) | yes, SRT H.265 directly | yes: SRT H.264 directly (since 2026-12-01, ~35 ms more decoding than HEVC, at most one H.264 1080p50 per Pi 4 next to 3 HEVC), or RTSP H.265 **Main** pulled by MediaMTX and served in SRT (default H.265 profile is Main 10, to change) | yes, SRT H.265 Main or H.264 directly (firmware ≥ 1.2.0) |

## 3. Control protocol

| | UE150 | FR7 | CR-N300 |
|---|---|---|---|
| Interface | HTTP CGI, **documented** by Panasonic | HTTP CGI of the web app, **not documented** (read in the web app; may change with firmware). VISCA over IP documented (UDP 52381, needs SETUP switch 3) | HTTP API of the web app (`/-wvhttp-01-/control.cgi`, Canon "XC"), **not documented** in the manuals (read in the web app) |
| Authentication | none by default ("User auth." off); Digest when on | Digest **+ `Referer` header** required | Digest for admin pages and RTSP; **`control.cgi` open to the guest user by default** (any password works) |
| Speed command | `#PTS[pan][tilt]`, 01–99 (50 = stop) | `PanTiltMove=<direction>,<pan>,<tilt>`, 0–50 | `pan=left\|right` + `pan.speed.dir`, in 1/100 °/s, 20–10000 (exact) |
| Zoom / focus speed | `#Z` / `#F` 01–99 | `ZoomMove` 0–32766 / **no focus speed over HTTP** (`Move=near\|far` ignored, even with a picture): emulated with `AbsoluteFocus` steps, ~4 per second (each answered in ~0.23 s), small steps fairly smooth | `zoom.speed.dir` 0–15 / **real focus speed** `focus.action=near\|far` + `focus.speed` 0–2, works in autofocus too |
| Minimum gap | 40 ms (manual) | none documented (40 ms used) | none documented (40 ms used) |
| Keep-alive | no (one connection per command) | yes | yes |
| Command answer, while driving | 24–53 ms from the PC; Pi median 34 ms | 13–100 ms from the PC (most 40–50) | 18–43 ms from the laptop (direct cable) |
| Commands in a burst | — | slows down: median 120 ms, up to 336 ms | not measured |
| Mechanical start after the command | ~75 ms | not measured | ~250–290 ms on firmware 1.1.1, **~125–145 ms on 1.8.0** (±60 ms: positions refresh every ~100–120 ms) |
| Acceleration ramp | ~200 ms | not measured (`RampCurve` setting 1–9, at 8) | `pan.ramp`/`tilt.ramp` 0–2 (1); 0 saves ~25 ms |
| Stop → head still | 75–160 ms | < 700 ms (only one coarse reading) | within the next position refresh (~120 ms) |
| **Stops by itself without commands (watchdog)** | not measured | **no** (kept moving 9 s) | **no** (kept moving 7 s; also after its session was closed) |
| Presets | 100, `#R` / `#M` | 100, `PresetCall` / `PresetSet` (speed 1–25) | 100, recall `p=<n>` (preset's own speed); **store not found** |
| Position read | `#APC` (4 hex), `#PTV` all axes | `AbsolutePTZF` (pan/tilt 5 hex), `PtzfStatus` | `info.cgi?item=c.1.pan` (~23 ms), 1/100 degree |
| Absolute move | `#APS` (answers at once) | `AbsolutePanTilt` (answers **only at the end of the move**) | not tried |
| Notifications of other controllers | yes (TCP events, 5 receivers) | not found | `info.cgi?s=…&timeout=30&interval=33` (web app; not tried) |
| Tally lamp from outside | TSL 5.0 (not tested) | VISCA tally (15 s expiry), `tally.cgi` settings (not tested) | `f.tally` on/off, preview/program (not tested) |

## 4. For the choice, in short

- **Picture latency**: FR7 better (~267 ms vs ~350 ms in SRT to the PC through
  MediaMTX, with a method that is unfavourable to the FR7), provided its
  output is set to 1080p50. The UE150 in RTSP without audio may close the
  gap (~210 ms read directly), not measured through MediaMTX.
- **Control**: UE150 better documented, faster and steadier per command,
  real focus speed; FR7 depends on an undocumented interface, has only an
  emulated focus speed over HTTP (position steps, ~4 per second) and does
  not stop by itself.
- **Integration**: UE150 sends SRT H.265 straight to MediaMTX; FR7 needs
  RTSP H.265 Main pulled by MediaMTX.
- **CR-N300**: simplest and fastest control (one HTTP request per move,
  exact speeds, real focus speed, 20–40 ms answers), ~200 ms head →
  picture read directly in SRT without audio (~440 ms with the first
  settings tried), guest control open by default.

## 5. To measure for an equal comparison

1. UE150 with method B (color bars: `aw_cam` `DCB:1` / `DCB:0`), direct and
   through MediaMTX, 1080p50 H.265 — then both cameras on the same method.
2. FR7 with method A (head motion, `AbsolutePTZF` polling), for its
   mechanical start and ramp.
3. UE150 watchdog (agent killed in the middle of a move).
4. UE150 RTSP through MediaMTX (direct: done 2027-01-01) and NDI HX2; FR7 NDI|HX.
5. Real glass-to-glass on site (clock in front of the cameras, high-speed
   video of the Pi's screen), Pi decoding included.
6. CR-N300: H.265, SRT listener, lower bit rate and I-frame interval, then
   through MediaMTX to the Pi; how to store a preset.
7. ~~FR7 focus speed with a picture~~: `Move` ignored; emulated with
   `AbsoluteFocus` steps (2026-12-01).

## 6. Trying a new camera model

Same checklist, results added to this page:

- protocol sheet in `docs/drivers/` (transport, auth, commands, errors,
  ranges), driver or declarative definition, tests with a fake camera;
- per command: answer time while driving and in bursts, stop time,
  watchdog (no stop for 10 s at a slow speed), mechanical start and ramp;
- stream options (SRT/RTSP/NDI, H.264/H.265, profiles, 50 fps conditions);
- picture latency with methods A and B, direct and through MediaMTX, at
  25 and 50 fps;
- never store or delete a preset on a test camera; put every setting back
  and check it.
