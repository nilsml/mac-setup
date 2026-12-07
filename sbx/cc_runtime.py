"""Legg brukerens CLAUDE.md inn i en Claude-sandbox, utenfor sbx sin egen blokk.

Kjøres inne i sandboxen. Leser teksten fra stdin og erstatter bare blokken
mellom egne markører, slik at kjøring flere ganger ikke gir duplikater.
"""

import os
from pathlib import Path
import re
import sys
import tempfile

START, END = "<!-- nml:start -->", "<!-- nml:end -->"


def merged(current, own):
    """Return current with exactly one own block at the end."""
    pattern = re.escape(START) + r".*?" + re.escape(END) + r"\n?"
    without = re.sub(pattern, "", current, flags=re.S).rstrip("\n")
    prefix = without + "\n\n" if without else ""
    return f"{prefix}{START}\n{own.strip()}\n{END}\n"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".claude-md-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


if __name__ == "__main__":
    own = sys.stdin.read()
    if not own.strip():
        raise SystemExit("Tom CLAUDE.md fra verten. Ingen endring.")
    target = Path.home() / ".claude" / "CLAUDE.md"
    write(target, merged(target.read_text() if target.exists() else "", own))
    print(f"CLAUDE.md oppdatert ({len(own.strip())} tegn).")
