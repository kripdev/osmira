# 0034 — A second OsmiraCam engine: a window on a Linux desktop, with mpv

- Status: Accepted
- Date: 2026-12-17

## Context
The user wants to watch the sources on a Linux laptop with a desktop (Debian
13, X11) as a Pi screen shows them: an agent started by hand opens a window,
announces itself to the Core, and the Core chooses what the window shows
(matrix), with tally, UMD and gamepad camera control. First to check the
streams, later as a backup camera operator position.

`osmiracam-player` cannot do it: it displays through DRM/KMS and needs the
screen, which the X server holds (ADR 0001). ADR 0001 set mpv aside **for
the Pi**: one mpv per stream, one screen holder, `--lavfi-complex` stalls
when an input falls, GPU rendering too slow on a Pi 4. On a desktop, one
stream per window and a real GPU, these reasons do not hold.

Bench of 2026-12-17 on the laptop (Intel UHD 620, mpv 0.40, VAAPI): a camera
through MediaMTX plays at 1.000× real time over 40 s with no dropped frame;
a switch by reloading the stream (`loadfile`) takes about 500 ms (16
switches between two cameras, 488 to 502 ms).

## Decision
1. **A second engine of the OsmiraCam module**, `osmiracam-window` (Python,
   standard library only, in `modules/osmiracam`), chosen per node with
   `[osmiracam.player] binary` in `agent.toml`. It answers **the same local
   HTTP API** as `osmiracam-player` (`/status`, `/select`, `/output/M/select`,
   `/input`, `/label`, `/tally`) and reads the same `osmiracam-player.conf`.
   The Core, the agent and the camera control do not change: the Core sees
   an ordinary OsmiraCam instance (ADR 0032 untouched).
2. **One mpv window per output** of the instance, driven through mpv's JSON
   IPC. A switch loads the new stream in that window (about 0.5 s, the
   picture is not instant). Only the shown inputs are decoded: the others
   report `state: "standby"`, and the instance switches to a standby input
   at once instead of waiting for it to be decoded (ADR 0022 window not
   used by this engine).
3. **Overlays drawn by mpv** (`osd-overlay`), never burnt into the picture:
   tally border (red PGM, green PVW), UMD, NO SIGNAL. Each input reconnects
   on its own about every 2 s, as with the C player. No audio.
4. **Closing a window stops the agent**, as Ctrl+C does: cameras stopped
   first, then the engine (ADR 0026). The engine signals its parent only
   when the conf written by the instance asks for it, never when started by
   hand.
5. **Installed without root, without systemd**, in the user's account
   (`agent/linux/install-user.sh`: venv, settings and state under `~/.local`
   and `~/.config`, a launcher `osmira-agent`), started by hand in the
   desktop session. A system service cannot open a window in a user's
   session. The choice between service and user install is made at install
   time. mpv comes from the distribution (Debian package `mpv`), checked by
   the installer.

## Options set aside
- **Port `osmiracam-player` to X11 or OpenGL**: weeks of C, a second display
  path to keep in the engine that must stay a black box.
- **GStreamer** (`input-selector`): instant switch possible, but a heavy new
  dependency (PyGObject, plugins), already set aside for osmirabars
  (ADR 0029).
- **libmpv through Python bindings**: a new Python dependency for what the
  JSON IPC of the `mpv` program already gives.
- **A new module (OsmiraView-like)**: the Core would learn a fourth module
  for what is OsmiraCam with another screen (ADR 0032).
- **Keep every input decoded** (one hidden mpv per input, shown on switch):
  instant switch, but window stacking depends on the window manager. Left
  for later, without changing the API.

## Consequences
- A Linux desktop becomes an OsmiraCam node: picture, matrix, tally, UMD,
  gamepad, and nothing stops when the Core falls.
- A switch takes about half a second (wait for a key frame), not one frame.
- Tested on X11 only. Wayland and Windows later: mpv runs there, its IPC is a
  named pipe on Windows.
- The node's hardware model is unknown to the Core: its decoders and outputs
  are typed on the Nodes page.
- The node metrics do not report the engine's CPU and memory at first
  (`processes` names `osmiracam-player`).
- The osmirabars patterns play at 0.85–0.96× real time in mpv while ffmpeg
  receives them in real time: a pacing problem of the patterns, to look at
  apart; use cameras for the measurements.
