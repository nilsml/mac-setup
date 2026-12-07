#!/usr/bin/env python3
"""Opprett, åpne og stopp Claude-sandboxer. Ingen sletting.

Skills hentes med sbx skills import, din CLAUDE.md legges inn utenfor sbx sin
egen blokk, og statuslinjen din erstatter statusLine i sandboxens settings.json.
Resten av ~/.claude (hooks, tillatelser) følger ikke med.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import oc

ROOT = Path(__file__).resolve().parent
AGENTS = ("claude", "sbx-kit-claude")
BLOCKED_MCP = ("poweroffice", "readwise")  # Claude-sandboxer skal ikke røre disse
HOST_CLAUDE_MD = Path.home() / ".claude" / "CLAUDE.md"
HOST_STATUSLINE = Path.home() / ".claude" / "statusline-command.sh"


def sandbox_name(workspace):
    slug = re.sub(r"[^a-z0-9]+", "-", workspace.name.lower()).strip("-") or "workspace"
    digest = hashlib.sha256(str(workspace).encode()).hexdigest()[:10]
    return f"cs-{slug[:35]}-{digest}"


def sandboxes():
    result = subprocess.run(
        ["sbx", "ls", "--format", "json"],
        capture_output=True, text=True, check=True, timeout=30,
    )
    entries = json.loads(result.stdout)
    if not isinstance(entries, list):
        raise ValueError("Ukjent svar fra sbx ls. Ingen handling utført.")
    selected = [entry for entry in entries if entry.get("agent") in AGENTS]
    for entry in selected:
        oc.validate_name(entry.get("name", ""))
    return sorted(selected, key=lambda entry: entry["name"].casefold())


def show(entries):
    for index, entry in enumerate(entries, 1):
        print(f"{index:>2}. {entry['name']} [{entry.get('status', 'ukjent')}]")
        print(f"    {oc.workspace_label(entry)}")
    if not entries:
        print("Ingen Claude-sandboxer. Opprett med: cs .")


def named(entries, name):
    oc.validate_name(name)
    matches = [entry for entry in entries if entry["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"Fant ikke en Claude-sandbox med navn {name}.")
    return matches[0]


def checked_info(entry):
    info = subprocess.run(
        ["sbx", "inspect", entry["name"], "--format", "json"],
        check=True, capture_output=True, text=True,
    )
    info = json.loads(info.stdout)
    if info.get("name") != entry["name"] or info.get("agent") not in AGENTS:
        raise ValueError("Sandboxen har endret seg siden oversikten ble lest. Avbryter.")
    return info


def sync_skills(dry_run):
    oc.execute(["sbx", "skills", "import", "--force"], dry_run)


def sync_claude_md(name, dry_run):
    command = [
        "sbx", "exec", "-i", "-u", "agent", name,
        "python3", "-c", (ROOT / "cc_runtime.py").read_text(),
    ]
    if dry_run:
        print(f"sbx exec -i -u agent {name} python3 -c <cc_runtime.py> < {HOST_CLAUDE_MD}, {HOST_STATUSLINE}")
        return
    payload = {
        "claude_md": HOST_CLAUDE_MD.resolve(strict=True).read_text(),
        "statusline": HOST_STATUSLINE.resolve(strict=True).read_text(),
    }
    subprocess.run(command, input=json.dumps(payload), text=True, check=True)


def attach(name, directory, dry_run):
    oc.execute(["sbx", "run", "--name", name, "--workdir", str(directory)], dry_run)


def static_mcp(override=None):
    """Fast MCP-sett for en ny sandbox: alle registrerte tjenester unntatt de sperrede."""
    if override is not None:
        return override
    result = subprocess.run(
        ["sbx", "mcp", "ls", "--format", "json"],
        capture_output=True, text=True, check=True, timeout=30,
    )
    names = [entry["name"] for entry in json.loads(result.stdout)]
    return ",".join(name for name in names if name not in BLOCKED_MCP) or "none"


def create(workspace, name, dry_run, mcp=None):
    command = [
        "sbx", "create", "claude", str(workspace), "--name", name,
        "--static-mcp", static_mcp(mcp),
    ]
    if dry_run:
        print(" ".join(command))
        return
    if not sys.stdin.isatty():
        raise ValueError("Første oppsett må kjøres i en interaktiv terminal for godkjenning.")
    answer = input("Hele arbeidsområdet blir skrivbart fra sandboxen. Opprette? [y/N] ")
    if answer.strip().lower() not in ("y", "yes", "j", "ja"):
        raise ValueError("Avbrutt. Ingen sandbox opprettet.")
    oc.execute(command, False)


def project(entries, path, args):
    directory = Path(path).expanduser().resolve()
    if not directory.is_dir() or directory in (Path("/"), Path.home()):
        raise ValueError("Velg en eksisterende prosjektmappe, ikke hjemmemappen eller filsystemroten.")
    workspace = oc.project_workspace(directory)
    if workspace in (Path("/"), Path.home()) or ":" in str(workspace):
        raise ValueError("Ugyldig arbeidsområde (hjemmemappe, rot eller kolon i stien).")
    matches = [
        entry for entry in entries
        if entry.get("workspaces") and Path(entry["workspaces"][0]).resolve() == workspace
    ]
    if matches and not args.name:
        selected = matches[0] if len(matches) == 1 else oc.choose(matches)
        if selected is None:
            return
        attach(selected["name"], directory, args.dry_run)
        return
    name = args.name or sandbox_name(workspace)
    oc.validate_name(name)
    if any(entry["name"] == name for entry in entries):
        raise ValueError(f"{name} finnes allerede for en annen mappe. Velg et annet --name.")
    create(workspace, name, args.dry_run, args.mcp)
    sync_skills(args.dry_run)
    sync_claude_md(name, args.dry_run)
    if not args.setup_only:
        attach(name, directory, args.dry_run)


def sync(entries, target, dry_run):
    chosen = [named(entries, target)] if target else entries
    sync_skills(dry_run)
    for entry in chosen:
        if entry.get("status") != "running":
            print(f"{entry['name']}: hoppet over, ikke i gang. Start med cs open {entry['name']}.")
            continue
        sync_claude_md(entry["name"], dry_run)


def shell(entry, dry_run):
    info = checked_info(entry)
    command = ["sbx", "exec", "-it", "-u", "agent"]
    if info.get("workspace"):
        command += ["--workdir", info["workspace"]]
    oc.execute(command + [entry["name"], "bash", "-l"], dry_run)


def stop(entry, dry_run):
    info = checked_info(entry)
    if info.get("state") == "stopped":
        print(f"{entry['name']} er allerede stoppet.")
        return
    if not dry_run:
        if not sys.stdin.isatty():
            raise ValueError("Stopp krever bekreftelse i terminalen. Bruk sbx stop NAVN for automatisering.")
        print(f"Stopp {entry['name']}? Aktive prosesser avbrytes. Data beholdes.")
        if input("Bekreft [j/N]: ").strip().lower() not in ("j", "ja", "y", "yes"):
            print("Avbrutt.")
            return
    oc.execute(["sbx", "stop", entry["name"]], dry_run)


ACTIONS = ("list", "open", "shell", "stop", "sync")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Eksempler: cs . | cs list | cs open NAVN | cs shell NAVN | cs stop NAVN | cs sync [NAVN]",
    )
    parser.add_argument("action", nargs="?", default="list", help="list, open, shell, stop, sync, project eller prosjektsti")
    parser.add_argument("target", nargs="?", help="Sandboxnavn, eller sti etter project")
    parser.add_argument("--name", help="Eksplisitt sandboxnavn ved prosjektoppstart")
    parser.add_argument("--dry-run", action="store_true", help="Vis planen uten å endre noe")
    parser.add_argument("--setup-only", action="store_true", help="Bare oppsett, uten å åpne Claude")
    parser.add_argument("--mcp", help="MCP-tjenester for ny sandbox, kommaseparert eller none. Standard: alle unntatt sperrede")
    args = parser.parse_args(argv)
    is_project = args.action == "project" or args.action not in ACTIONS
    if not is_project and (args.name or args.setup_only or args.mcp):
        parser.error("--name, --setup-only og --mcp gjelder bare prosjektoppstart.")
    if args.action == "list" and args.target:
        parser.error("list tar ikke et ekstra argument.")
    entries = sandboxes()
    if is_project:
        path = (args.target or ".") if args.action == "project" else args.action
        if args.action != "project" and args.target:
            parser.error("Bruk cs project STI for eksplisitt prosjektoppstart.")
        project(entries, path, args)
    elif args.action == "list":
        show(entries)
    elif args.action == "sync":
        sync(entries, args.target, args.dry_run)
    else:
        entry = named(entries, args.target) if args.target else oc.choose(entries)
        if entry is None:
            return
        if args.action == "stop":
            stop(entry, args.dry_run)
        elif args.action == "shell":
            shell(entry, args.dry_run)
        else:
            attach(entry["name"], (checked_info(entry).get("workspace") or "."), args.dry_run)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAvbrutt.", file=sys.stderr)
        sys.exit(130)
    except Exception as error:
        print(f"Feil: {error}", file=sys.stderr)
        sys.exit(1)
