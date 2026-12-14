# 0030 — Player: screens plugged and unplugged while it runs

- Status: Accepted
- Date: 2026-12-14

## Context
`osmiracam-player` looked for its screens only once, at start. A screen
plugged later was never used (seen on panelTest, 2026-12-14: a second screen
plugged on HDMI-A-2, kernel `connected`, output 2 left without a picture);
the agent had to be restarted. With no screen at all at start, the player
exited with an error. With `connector = auto`, an output took "the first
plugged screen not taken yet", so which port fed which output depended on
what was plugged at start.

## Decision
1. **Kernel hotplug events.** The player listens to the kernel uevents
   (`NETLINK_KOBJECT_UEVENT` socket, no new library). On a DRM `HOTPLUG=1`
   event it waits for 500 ms without new events (an HDMI plug bounces),
   then reads the connector of each output again (probing the screen).
   Without the socket (rights, container), it reads the connectors every
   2 s without probing.
2. **Unplugged screen: the output is released.** Its display thread ends,
   the CRTC and planes are switched off and given back, its OSD buffers
   freed. It keeps its selected source and shows it again when a screen
   comes back. A screen that changed (its mode is no longer offered, or a
   different mode) is released then opened again.
3. **Start without a screen.** The player starts all the same (inputs,
   decoding, HTTP API) and waits for screens. It fails only without a
   usable DRM device.
4. **`connector = auto` = fixed port, strict.** Output N uses the N-th
   connector of the card (writeback connectors left out): on a Pi 4,
   output 1 = HDMI-A-1 and output 2 = HDMI-A-2, at start and while
   running, even with a single output. A connector name (`HDMI-A-2`) still
   chooses the port explicitly.
5. **Missing mode refused and reported.** If the screen does not offer
   `hdmi_mode` (e.g. no 1080p50), the output stays without a picture; it is
   tried again at the next hotplug event only. `hdmi_mode = auto` keeps
   taking the preferred mode.
6. **Why there is no screen** is reported per output in `/status`
   (`"reason"`: `no screen on HDMI-A-2`, `mode 1920x1080@50 not offered by
   HDMI-A-2`, `no connector 2 on this card`…), passed by the agent and shown
   by the Core (Routing, Nodes). No history of plugs is kept.

## Options set aside
- Reading the connectors every 1–2 s: a permanent reading, up to 2 s late;
  kept only as a fallback.
- A `/rescan` route called by the agent or the Core: nothing automatic.
- Keeping the output on when its screen goes (no modeset): simpler and
  would not disturb the other output (see Consequences), but the output
  would keep CRTC and planes for nothing and a new screen with another mode
  would still need a modeset.
- "First free screen" for `auto`: the port feeding an output changed with
  what was plugged; the user prefers a fixed wiring.
- Taking the preferred mode of a screen without `hdmi_mode`: a 60 Hz
  screen would show 50 i/s sources with judder, silently. Replaces the
  roadmap item of 2026-12-07.

## Consequences
- A screen can be plugged, unplugged or swapped without restarting the agent;
  the picture comes back about 20 ms after the event is handled (bench
  2026-12-14).
- **On a Pi 4, switching one output on or off blanks the other screen for a
  few seconds** (its monitor resyncs; seen on the bench, no error in the
  player): probably the vc4 driver re-arranging its HVS channels or core
  clock at each modeset. Accepted by the user: two outputs are rare and
  re-wiring one while the other is in use even more.
- With `auto`, a single screen on HDMI-A-2 of a one-output instance stays
  dark ("no screen on HDMI-A-1"): plug it on HDMI-A-1, or set
  `connector = HDMI-A-2`.
- Player log, messages and comments now in English (same work).
