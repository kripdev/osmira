# Disabled sources and sources without a position on the bench (ADR 0031)

Date: 2026-12-14. `main` after #124 to #135, deployed on the dev Core
(database created again, configuration restored through the API with the
same ids), on panelTest and, unchanged, on the MediaMTX PC.

## Setup

- Dev Core (systemd service `osmira-core`).
- Node panelTest: Raspberry Pi 4 (1 GB), instance ins-35vy69 (OsmiraCam),
  2 outputs: output 1 on a 1080p50 screen (followed by the gamepad),
  output 2 without a screen; 4 player inputs, decoding window 3.
- The MediaMTX PC: MediaMTX, its agent with `osmira-mediamtx` and
  `osmirabars` (test pattern BARS1 published to path `bars1`, BARS2 an SRT
  listener), pulled sources CDL6_pulled (path `pulled`) and others.
- Sources switched off and on through `PUT /api/sources/{id}` (same as the
  switch of the Sources page).

## Results

| Test | Result |
|---|---|
| Disable BARS1 (published test pattern) | its FFmpeg stopped and path `bars1` gone from MediaMTX within 5 s; the other patterns untouched |
| Disable CDL6_pulled (pulled source, on output 2) | path `pulled` removed from MediaMTX; output 2 switched to an input without a source at once; Core: output 2 shows nothing, cells "disabled" |
| Enable both again | a new FFmpeg publishes `bars1`, path `pulled` back; output 2 shows CDL6_pulled again by itself |
| Disable the source on output 1 (screen) | output 1 switched to an emptied input in 25 ms: **black + NO SIGNAL**, empty UMD (after #130 and #132, see below) |
| Enable it again | back on output 1 about 1 s later (decoded again, then a 14 to 34 ms switch) |
| BARS2 with `-` as position (instance page) | the row goes after the positioned sources; the gamepad (next, previous) never stops on it; Routing shows it on output 1; from it, next goes to the first positioned source |

## Seen and fixed

- **Frozen picture of another camera instead of black** (first try): an
  input pointed at another source (or emptied) kept the last frame of its
  previous source, shown under NO SIGNAL. Fixed in two steps: #130 frees the
  frame when the URL of an input changes and blanks an output on it; #132
  drops the frames the input thread still decodes from the old stream
  until it reconnects (a race: one or two late frames came back as the
  input's picture, seen with FR7-1). After #132 the player logs
  `switch cam1 -> cam3 … (no frame: black screen)` and the screen is black.
- **Enabled again from the Sources page, the source did not come back**
  (black after 5 s): while output 1 waited for its first frame, output 2
  switched again with the same configuration and moved the decoding window
  around what output 1 still showed (nothing), emptying the input loading
  the source. Fixed in #134: the source an output is switching to stays in
  the window until the switch ends.
- **A few pictures of FR7-1 before the source came back**: output 1 still
  showed the blank input while the source loaded, and the window gave that
  input to a neighbour (FR7-1) at once. Fixed in #135: the blank input stays
  empty while an output shows it. After #135: black + NO SIGNAL, then the
  source, nothing in between.
- The agent's log named the chosen source on an emptied output; it now
  says `no source: black, NO SIGNAL` (#130).
- Routing: "Showing …" under an output flashed at each switch, and the grid
  jumped back to the left at each reload: both fixed in #131.

## Not tested

- PTZ stop of a disabled controlled camera on real cameras (covered by the
  tests with the fake camera).
- Duplicate a source, UMD column in Sources: not done yet.
