# Osmira

**A modular system for remote live video production.** Camera operators drive
PTZ cameras from anywhere with a gamepad, watching a broadcast-quality,
low-latency picture; a central server configures and supervises the whole
system, and every part of it is a piece you can add, swap or leave out.

The first module, **OsmiraCam**, turns a Raspberry Pi 4, an HDMI screen and a
gamepad into a camera operator position: several PTZ cameras decoded all the
time, an instant switch between them (next frame, no waiting for a
keyframe), tally and UMD drawn over the picture, and direct control of the
camera on screen.

> Status: in active development, tested on a bench with Panasonic, Sony and
> Canon PTZ cameras. No authentication yet: keep the Core on a trusted
> network (LAN or VPN), never on the Internet.

## Built from modules

> **A node hosts, an instance does, the agent links.**

```
                 ┌─────────────── OsmiraCore (central server) ───────────────┐
                 │ configuration · rights · routing matrix · tally · UMD     │
                 │ supervision · web interface · REST API + SSE              │
                 └───────▲─────────────────▲─────────────────▲───────────────┘
                         │ REST + SSE      │                 │  the agent always
                         │                 │                 │  opens the connection
        ┌────────────────┴───┐  ┌──────────┴─────────┐  ┌────┴───────────────┐
        │ node (Raspberry Pi)│  │ node (Windows PC)  │  │ node (any machine) │
        │ osmira-agent       │  │ osmira-agent       │  │ osmira-agent       │
        │  └ osmiracam       │  │  ├ mediamtx        │  │  └ your module     │
        │     instances      │  │  └ osmirabars      │  │     instances      │
        └────────────────────┘  └────────────────────┘  └────────────────────┘
```

- **Core** (OsmiraCore): the one central server. It holds the configuration,
  the rights and the routing matrix, sends tally and UMD, and shows the
  state of everything. It is not a module, and it can be far away: if it
  goes down, pictures and camera control go on.
- **Node**: any machine of the system: a Raspberry Pi, a Windows PC, a VM.
- **Agent**: one per node, generic. It talks to the Core, keeps the last
  configuration on disk and runs the instances. **It knows no module.**
- **Module**: a type of software plugged into the system.
- **Instance**: a running copy of a module on a node, with its own settings.
  A node can run several modules and several instances.

Full vocabulary: [glossary](docs/glossary.md).

### The modules today

| Module | What it does | Runs on |
|---|---|---|
| [**osmiracam**](modules/osmiracam/) | Camera operator position: decodes several SRT streams (HEVC/H.264) in hardware, switches between them at the next frame, draws tally, UMD and NO SIGNAL, drives the PTZ camera on screen from a gamepad | Raspberry Pi 4 (Linux, no desktop) |
| [**mediamtx**](modules/mediamtx/) | Links a [MediaMTX](https://github.com/bluenviron/mediamtx) media server: reports its SRT statistics, adds and keeps the paths the Core asks for (streams it pulls from cameras, published test patterns) | Linux, Windows |
| [**osmirabars**](modules/osmirabars/) | Test patterns made by FFmpeg (moving pattern or bars, timecode, flash and beep each second), each one a source of the system | Windows, Linux |

Planned: a multiviewer (OsmiraView, Windows PC with GPU), tally from video
switchers, then production and mixing positions.

### Three contracts, nothing more

```
Core    ── generic REST + SSE (nodes, instances, events) ──► Agent
Agent   ── Python interface ModuleAdapter ─────────────────► Adapter
Adapter ── the module's own language (HTTP, file, API) ────► Module
```

Each layer only knows the one next to it. This is what keeps the system
open:

- **A new module** is an adapter class plus one entry point. The agent finds
  it at start, with no change to the agent itself:

  ```toml
  # pyproject.toml of the module
  [project.entry-points."osmira.adapters"]
  mymodule = "my_module.adapter:MyAdapter"
  ```

  ```python
  class MyAdapter:  # implements osmira_agent.adapter.ModuleAdapter
      module = "mymodule"
      def catalog(settings, settings_dir): ...   # what it can do on this node
      async def apply_config(self, config): ...  # settings from the Core
      async def start(self): ...
      async def handle_event(self, event): ...   # select, tally, UMD...
      async def status(self): ...                # reported to the Core
      async def stop(self): ...                  # leave things safe
  ```

  The engine behind an adapter can be in any language: OsmiraCam's video
  player is a C program driven over local HTTP; osmirabars runs FFmpeg;
  mediamtx talks to an existing server's API.
- **A new camera brand** is one camera driver: the controller, the gamepad
  mapping and the rest of the code do not change. Drivers today: Panasonic
  AW (HTTP), Sony FR7 (HTTP CGI), Canon CR-N (WebView HTTP).
- **A new input device** is one input driver (DualShock 4 today; MIDI and
  control panels later) and its input profiles, edited in the Core: dead
  zone, curve, inversion, buttons.
- The drivers of a release are described once, in the shared package
  [`osmira-drivers`](drivers/), read by both the Core and the modules.

## Three separate paths

| Path | Route | If the Core goes down |
|---|---|---|
| **Video** | senders (cameras, patterns) → (MediaMTX) → node, over SRT | goes on |
| **Camera control** | gamepad → node → camera, directly | goes on |
| **Control** | Core ↔ agent of each node, REST + SSE | the node keeps its last configuration |

The Core never carries video or camera commands: it can run at home or on a
VPS while the cameras are on site.

## Design priorities

1. Lowest glass-to-glass latency: 150 to 200 ms.
2. Instant switch between cameras, at the next frame.
3. Reliability: a node keeps its picture and camera control without the Core.
4. Extensibility: a camera brand, an input device or a module is added
   without rewriting what exists.

Every choice is written down as an architecture decision record:
[`docs/decisions/`](docs/decisions/README.md).

## Repository

```
core/                      OsmiraCore: central server (Python, FastAPI) and web interface
agent/                     osmira-agent: the generic agent of a node (Python, Linux and Windows)
drivers/                   osmira-drivers: description of the drivers of the release
modules/osmiracam/         OsmiraCam module: adapter, camera control, gamepad, camera drivers
modules/osmiracam/player/  osmiracam-player: video engine (C, FFmpeg, DRM/KMS)
modules/mediamtx/          mediamtx module: adapter for a MediaMTX server
modules/osmirabars/        osmirabars module: FFmpeg test patterns
docs/                      vision, architecture, API, decisions, measurements
```

Installation and usage: [Core service](core/linux/README.md),
[agent](agent/), [drivers](drivers/),
[OsmiraCam](modules/osmiracam/), [player](modules/osmiracam/player/),
[mediamtx](modules/mediamtx/), [osmirabars](modules/osmirabars/).
The Python parts use [uv](https://docs.astral.sh/uv/) (`uv sync`,
`uv run pytest`); the agent installs as a systemd or Windows service, the
Core as a systemd service.

## Documentation

- [Architecture](docs/architecture.md)
- [Glossary](docs/glossary.md)
- [Data model](docs/data-model.md)
- [API](docs/api.md)
- [Decisions (ADR)](docs/decisions/README.md)
- Older documents, in French: [vision](docs/vision.md),
  [test environment](docs/environnement-de-test.md),
  [measurements](docs/mesures/), [roadmap](docs/roadmap.md)

## License

Osmira is free software, released under the
[GNU General Public License v3.0 or later](LICENSE) (`GPL-3.0-or-later`).
