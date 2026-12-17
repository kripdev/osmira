"""A fake mpv for the tests of osmiracam-window: serves the JSON IPC socket
(--input-ipc-server=...) and plays "streams" without a screen.

Each command received goes as one JSON line to $FAKE_MPV_LOG, with the
socket name (one per output) and this process's pid. A loaded URL that
contains "fail" fails to load; "freeze" plays then stops sending pictures.
"""

import json
import os
import socket
import sys
import threading
import time

FRAME_S = 0.02


def main() -> None:
    path = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--input-ipc-server="))
    name = os.path.basename(path)
    log = os.environ["FAKE_MPV_LOG"]
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)
    conn, _ = server.accept()
    send_lock = threading.Lock()
    state = {"url": None, "observed": {}, "generation": 0}

    def send(message: dict) -> None:
        with send_lock:
            conn.sendall((json.dumps(message) + "\n").encode())

    def changed(prop: str, value: object) -> None:
        for prop_id, observed in state["observed"].items():
            if observed == prop:
                send({"event": "property-change", "id": prop_id, "name": prop, "data": value})

    def play(url: str, generation: int) -> None:
        if "fail" in url:
            send({"event": "end-file", "reason": "error", "file_error": "loading failed"})
            return
        send({"event": "file-loaded"})
        changed("width", 1920)
        changed("height", 1080)
        changed("current-tracks/video/codec", "hevc")
        changed("hwdec-current", "vaapi")
        changed("video-bitrate", 16_000_000)
        send({"event": "playback-restart"})
        frames = 0
        while state["generation"] == generation:
            if "freeze" in url and frames >= 5:
                time.sleep(FRAME_S)
                continue
            changed("time-pos", frames * FRAME_S)
            frames += 1
            time.sleep(FRAME_S)

    with conn, conn.makefile("rb") as stream:
        for raw in stream:
            message = json.loads(raw)
            command = message["command"]
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"socket": name, "pid": os.getpid(), "command": command}) + "\n")
            answer: dict = {"error": "success", "request_id": message.get("request_id")}
            if command[0] == "observe_property":
                state["observed"][command[1]] = command[2]
            elif command[0] in ("loadfile", "stop"):
                state["generation"] += 1
                if state["url"] is not None:
                    send({"event": "end-file", "reason": "stop"})
                state["url"] = command[1] if command[0] == "loadfile" else None
            send(answer)
            if command[0] == "loadfile":
                threading.Thread(
                    target=play, args=(command[1], state["generation"]), daemon=True
                ).start()
            elif command[0] == "quit":
                break
    os.unlink(path)


if __name__ == "__main__":
    main()
