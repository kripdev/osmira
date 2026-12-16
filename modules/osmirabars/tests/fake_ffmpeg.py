"""A fake FFmpeg for the tests, run as `python fake_ffmpeg.py ...` (Linux and Windows).

- `-version`: answers like FFmpeg 9.9.
- an encoder check (`-f null`): succeeds for the encoders listed in
  FAKE_FFMPEG_ENCODERS (comma separated).
- a pattern (`-progress pipe:1`): writes its progress until it is stopped;
  fails at once when its SRT URL holds FAKE_FFMPEG_FAIL (e.g. ":9666"); ends
  after 10 frames, like a listener whose reader left, when it holds
  FAKE_FFMPEG_READER_LEAVES.
Each call is logged as one JSON file in the folder FAKE_FFMPEG_LOG, when set:
one file per call, written then renamed, because appending to one shared file
from several processes loses or cuts lines on Windows.
"""

import json
import os
import sys
import time

argv = sys.argv[1:]
log = os.environ.get("FAKE_FFMPEG_LOG")
if log:
    # Named by a clock shared by all processes: sorted names = call order.
    name = os.path.join(log, f"{time.monotonic_ns():020d}-{os.getpid()}")
    with open(name + ".tmp", "w", encoding="utf-8") as file:
        file.write(json.dumps({"pid": os.getpid(), "argv": argv}))
    os.replace(name + ".tmp", name + ".json")

if "-version" in argv:
    print("ffmpeg version 9.9-fake Copyright (c) the FFmpeg developers")
    sys.exit(0)

encoder = argv[argv.index("-c:v") + 1] if "-c:v" in argv else ""
if argv[-2:] == ["null", "-"]:
    working = os.environ.get("FAKE_FFMPEG_ENCODERS", "").split(",")
    sys.exit(0 if encoder in working else 1)

fail = os.environ.get("FAKE_FFMPEG_FAIL")
if fail and fail in argv[-1]:
    print(f"[srt @ 0x1] Connection to {argv[-1]} failed: Connection refused", file=sys.stderr)
    sys.exit(1)

# FAKE_FFMPEG_READER_LEAVES: a listener whose reader leaves after a few frames.
leaves = os.environ.get("FAKE_FFMPEG_READER_LEAVES")
frame = 0
while True:
    if leaves and leaves in argv[-1] and frame >= 10:
        print("[out#0/mpegts @ 0x1] Error closing file: Input/output error", file=sys.stderr)
        sys.exit(1)
    frame += 5
    print(f"frame={frame}\nfps=50.0\nprogress=continue", flush=True)
    time.sleep(0.05)
