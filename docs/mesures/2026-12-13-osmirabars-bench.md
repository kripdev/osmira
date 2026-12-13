# osmirabars on the MediaMTX PC (ADR 0029 step 5)

Date: 2026-12-13. First run of the test pattern module on a real node, from
the dev Core (main 401d649).

## Setup

- Node: the MediaMTX PC (Windows 10, Intel UHD 630, no usable NVIDIA
  driver), agent as the Windows service `OsmiraAgent` (Network Service,
  session 0).
- FFmpeg 9.0.2 (gyan.dev essentials build), installed separately, its
  `bin` folder in the **system** PATH (the service does not see the
  user's PATH).
- Update of the agent: `install.ps1 update -Package
  osmira-mediamtx,osmirabars` (first install with a list of modules;
  `package.txt` written).

## Results

| Check | Result |
|---|---|
| Catalog sent by the service | FFmpeg 9.0.2; HEVC `hevc_qsv`, `libx265`; H.264 `h264_qsv`, `libx264` |
| Intel QSV from the service (session 0) | works: `auto` picked `hevc_qsv` |
| Published pattern (moving, text, flash, beep, 1080p50 HEVC 8 Mb/s) | `running`; MediaMTX path added by the agent (`source: publisher`), state `ok`, origin Osmira, ready, HEVC 1920x1080, AAC audio |
| Listener pattern (bars, text, flash, port 9111) | `listening` with no reader, `running` while read; HEVC 1080p50; the frame number starts again at each reader (FFmpeg starts again) |
| Pictures | label, time of day and frame number as expected, on both backgrounds |
| Encoder pace (frame counter of FFmpeg, read by the agent) | 50.04 frames/s over 50 s; the start time it gives matches the creation of the pattern within a second after 5 min |
| CPU of the node with both patterns | 3 % (one core at most 15 %) |

## Not measured yet

- **Flash drift** against the clock: left for later (with the photodiode
  measurement, roadmap). Reading the pattern from a laptop over the VPN was
  not reliable for this: SRT dropped packets even at 200 ms latency, and
  the reader (software HEVC decode) fell behind then caught up, so flash
  intervals of 1.17 s there say nothing about the pattern.
- The clock of the MediaMTX PC was about 53 ms off `pool.ntp.org`
  (`w32tm /stripchart`): the time written on the picture and the flash
  carry that offset.
- Reading by an OsmiraCam instance on the Pi (the Pi was offline).
