"""set_toml.py <file> <table> <key> <value>: sets key = "value" in a TOML
table ("" = top level), keeping the comments and the rest of the file; a
commented-out key of the table is replaced. Used by install.sh and
install-user.sh (Debian's python3, nothing to install)."""

import re
import sys


def set_key(text: str, table: str, key: str, value: str) -> str:
    lines = text.splitlines()
    line = f'{key} = "' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    start: int | None = 0
    if table:
        start = next((i + 1 for i, t in enumerate(lines) if t.strip() == f"[{table}]"), None)
        if start is None:
            lines += ["", f"[{table}]", line]
    if start is not None:
        header = re.compile(r"^\s*\[")
        end = next((i for i in range(start, len(lines)) if header.match(lines[i])), len(lines))
        wanted = re.compile(rf"^\s*#?\s*{re.escape(key)}\s*=")
        found = next((i for i in range(start, end) if wanted.match(lines[i])), None)
        if found is None:
            lines.insert(end, line)
        else:
            lines[found] = line
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    path, table, key, value = sys.argv[1:]
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8") as f:
        f.write(set_key(text, table, key, value))
