# OsmiraCam on a Linux desktop: the `osmiracam-window` engine

Decision: [ADR 0034](../../docs/decisions/0034-osmiracam-window-engine.md).

`osmiracam-window` replaces `osmiracam-player` on a computer with a desktop
(tested on Debian 13, X11): each output of the instance is an **mpv window**.
It answers the same local HTTP API and reads the same `osmiracam-player.conf`,
so the Core, the agent and the camera control (gamepad) work as on a Pi.

Differences from the player:

- only the inputs on screen are decoded; the others report `standby`;
- a switch loads the new stream: about 0.2 to 0.5 s (a key frame), not
  one frame;
- no audio; no system figures (CMA, temperature) in `/status`;
- closing a window stops the agent (with `quit_parent_on_close = 1`) or
  only restarts the engine (default).

Overlays are drawn by mpv above the picture (`osd-overlay`), never burnt
into it, with the player's look: tally border (red PGM, green PVW), UMD
strip at the bottom, NO SIGNAL in the middle (no URL, picture lost, or
nothing yet one `stall_timeout_ms` after a switch).

Code: `src/osmiracam/desktop/` (conf reader, mpv JSON IPC, engine, HTTP
server). Tests: `tests/test_desktop_engine.py` with a fake mpv
(`tests/fake_mpv.py`): no screen needed.

## Needs

- `mpv` from the distribution (`sudo apt install mpv`); hardware decoding
  through VAAPI when the GPU has it (Intel, AMD).
- The node reaches MediaMTX (or the senders) and the cameras it drives.

## Install

For the desktop user, no root (details in
[agent/linux/README.md](../../agent/linux/README.md)):

```
agent/linux/install-user.sh install --core-url http://10.7.1.211:8000 --label "Laptop 1"
osmira-agent
```

It writes the settings below in `~/.config/osmira/agent.toml` at the first
install. To run the agent from the repository instead, see "Start by hand".

## Settings (`agent.toml`)

```toml
[osmiracam.player]
binary = "osmiracam-window"   # in the PATH of the agent's environment (uv run)
slots = 4

[osmiracam.player.general]
# Extra mpv options, after the engine's own (see src/osmiracam/desktop/mpv.py).
# mpv_options = "--fullscreen --screen=1"
# mpv = "/usr/bin/mpv"
stall_timeout_ms = 1000
reconnect_ms = 2000
# A window closed by the user stops the agent (cameras stopped first, then
# the engine). Without it, the engine exits with code 3 and the agent starts
# it again.
quit_parent_on_close = 1
# Overlays, as the player: UMD strip opacity when the tally is off, font.
# umd_off_alpha = 0.30
# font = "DejaVu Sans"
```

The keys of the C player (`hwaccel`, `connector`, `hdmi_mode`…) are not
used by this engine: leave them out.

In the Core, the node's hardware model is unknown: type its decoders and
outputs on the Nodes page.

## Start by hand

From the repository, in a terminal of the desktop session:

```
cd modules/osmiracam
uv run osmira-agent -c ../../agent/agent.toml
```

Ctrl+C, or closing a window (`quit_parent_on_close = 1`), stops the agent:
cameras stopped first, then the windows.

To try the engine alone on a conf (no agent, no Core):

```
uv run osmiracam-window path/to/osmiracam-player.conf
curl -X POST http://127.0.0.1:8081/select/2
curl http://127.0.0.1:8081/status
```
