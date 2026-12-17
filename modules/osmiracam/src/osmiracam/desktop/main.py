"""osmiracam-window <osmiracam-player.conf>: started by the OsmiraCam
instance in place of osmiracam-player ([osmiracam.player] binary), or by
hand for a test. Ctrl+C or SIGTERM closes the windows and exits."""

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
