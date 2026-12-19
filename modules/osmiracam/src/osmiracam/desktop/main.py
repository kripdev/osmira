"""osmiracam-window <osmiracam-player.conf>: started by the OsmiraCam
instance in place of osmiracam-player ([osmiracam.player] binary), or by
hand for a test. Ctrl+C or SIGTERM closes the windows and exits.

A window closed by the user ends the engine (code 3: the agent starts it
again), or, with quit_parent_on_close = 1, stops the agent: SIGINT to the
parent process, which stops its cameras first then this engine (ADR 0026)."""

import argparse
import logging
import os
import shutil
import signal
import sys
import tempfile
import threading
from pathlib import Path

from osmiracam.desktop import conf as engine_conf
from osmiracam.desktop.engine import Engine
from osmiracam.desktop.http import EngineServer
from osmiracam.desktop.mpv import MpvError

log = logging.getLogger("osmiracam.desktop")

# Exit code when a window went away by itself (closed, or mpv crashed): the
# agent starts the engine again, as after a player crash.
WINDOW_GONE = 3
# With quit_parent_on_close: how long to wait for the parent to stop us.
PARENT_STOP_TIMEOUT_S = 10.0


def quit_parent(stop: threading.Event) -> bool:
    """Ask the parent process (the agent) to stop, then wait until it stops
    this engine. False when there is no parent to ask."""
    parent = os.getppid()
    if parent <= 1:
        return False
    log.info("window closed: stopping the parent process (pid %d)", parent)
    os.kill(parent, signal.SIGINT)
    if not stop.wait(PARENT_STOP_TIMEOUT_S):
        log.warning("the parent process did not stop this engine")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="osmiracam-window", description="OsmiraCam engine in desktop windows (mpv)."
    )
    parser.add_argument("conf", type=Path, help="osmiracam-player.conf")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="osmiracam-window: %(message)s", stream=sys.stderr
    )
    conf = engine_conf.read(args.conf)
    # Short path for the IPC sockets (a Unix socket path is limited to ~100 bytes).
    runtime_dir = Path(
        tempfile.mkdtemp(prefix="osmiracam-window-", dir=os.environ.get("XDG_RUNTIME_DIR"))
    )
    engine = Engine(conf, runtime_dir)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    server: EngineServer | None = None
    try:
        server = EngineServer(engine, conf.http_bind, conf.http_port)
        threading.Thread(target=server.serve_forever, name="http", daemon=True).start()
        log.info("HTTP API on %s:%d", conf.http_bind, server.server_address[1])
        engine.start()
        engine.run(stop)
        if engine.window_gone is not None and conf.quit_parent_on_close and quit_parent(stop):
            return 0
    except (MpvError, OSError) as exc:
        log.error("%s", exc)
        return 1
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        engine.close()
        shutil.rmtree(runtime_dir, ignore_errors=True)
    return WINDOW_GONE if engine.window_gone is not None else 0


if __name__ == "__main__":
    sys.exit(main())
