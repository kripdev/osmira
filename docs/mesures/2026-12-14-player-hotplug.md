# Player hotplug on panelTest (ADR 0030)

Date: 2026-12-14. Branch `feat/player-hotplug`, player built on the Pi
(strict flags) and installed in place of `/opt/osmira/bin/osmiracam-player`.

## Setup

- Node panelTest: Raspberry Pi 4 (1 GB), Raspberry Pi OS Trixie, kernel
  6.18.65+rpt-rpi-v8, agent as the systemd service `osmira-agent`.
- Instance ins-35vy69 (OsmiraCam), `outputs = 2`, `connector = auto`,
  `hdmi_mode = 1920x1080@50`, 4 inputs (HEVC sources and test patterns
  through MediaMTX).
- Two 1080p50 screens on HDMI-A-1 and HDMI-A-2.

## Results

| Test | Result |
|---|---|
| Start with both screens | both outputs on, `reason: null`; kernel event socket opened (no fallback message) |
| Unplug HDMI-A-2 | `output 2: screen unplugged` 0.5 s after the event (debounce), `/status` reason `no screen on HDMI-A-2`; CMA free +18 MB (OSD buffers given back); output 1 undisturbed |
| Replug HDMI-A-2 | `screen plugged`, first frame on its source (cam3) 20 ms after the rescan |
| Unplug/replug HDMI-A-1 3 times, fast | each plug and unplug seen, picture back about 20 ms after the rescan; no player error |
| Reboot with no screen | player up, `/status`: `no screen on HDMI-A-1` / `HDMI-A-2`, sources kept (cam2, cam4) |
| Then plug HDMI-A-1, then HDMI-A-2 | each output opened on its source: first frame 100 ms and 17 ms after the rescan |

## Seen

- **Switching one output on or off blanks the other screen for a few
  seconds** (its monitor resyncs). The player shows no error and the
  display thread of that output goes on; probably the vc4 driver
  re-arranging its HVS channels or core clock at each modeset. At the first
  start of the new player (output 2 opened next to output 1), the kernel
  printed one `WARNING … __vc4_hvs_stop_channel` (once per boot only, so
  it may have happened again silently). Not reproduced after the reboot.
  Accepted by the user: two outputs are rare, and re-wiring one while the
  other is in use even more.
- Not tested: a screen without 1080p50 (`mode … not offered`), no such
  screen at hand.
