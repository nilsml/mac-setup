"""Sett opp brukerens CLAUDE.md og statuslinje i en Claude-sandbox.

Kjøres inne i sandboxen. Leser JSON fra stdin med claude_md og statusline.
CLAUDE.md legges utenfor sbx sin egen blokk, og bare blokken mellom egne
markører erstattes, slik at kjøring flere ganger ikke gir duplikater.
Statuslinjen bytter bare statusLine i settings.json; sbx sine hooks beholdes.
"""

import json
import os
from pathlib import Path
import re
import sys
import tempfile

START, END = "<!-- nml:start -->", "<!-- nml:end -->"
SBX_HOOK = "/usr/local/bin/sbx-claude-hook"
# sbx rapporterer status via claude-status uten utskrift. Behold kallet, og
# vis deretter brukerens egen statuslinje.
STATUS_COMMAND = (
    'input=$(cat); '
    f'[ -x {SBX_HOOK} ] && printf "%s" "$input" | {SBX_HOOK} claude-status >/dev/null 2>&1; '
    'printf "%s" "$input" | bash ~/.claude/statusline-command.sh'
)


def merged(current, own):
    """Return current with exactly one own block at the end."""
    pattern = re.escape(START) + r".*?" + re.escape(END) + r"\n?"
    without = re.sub(pattern, "", current, flags=re.S).rstrip("\n")
    prefix = without + "\n\n" if without else ""
    return f"{prefix}{START}\n{own.strip()}\n{END}\n"


def with_statusline(settings):
    """Return settings with only statusLine replaced."""
    return {**settings, "statusLine": {"type": "command", "command": STATUS_COMMAND}}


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
    payload = json.load(sys.stdin)
    own, statusline = payload.get("claude_md", ""), payload.get("statusline", "")
    if not own.strip() or not statusline.strip():
        raise SystemExit("Tom CLAUDE.md eller statuslinje fra verten. Ingen endring.")
    claude = Path.home() / ".claude"
    target = claude / "CLAUDE.md"
    write(target, merged(target.read_text() if target.exists() else "", own))
    write(claude / "statusline-command.sh", statusline)
    settings = claude / "settings.json"
    current = json.loads(settings.read_text()) if settings.exists() else {}
    write(settings, json.dumps(with_statusline(current), indent=2, ensure_ascii=False) + "\n")
    print(f"CLAUDE.md ({len(own.strip())} tegn) og statuslinje oppdatert.")
