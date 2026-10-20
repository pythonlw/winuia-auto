"""Deploy the bundled Skills and register the MCP server for Codex.

Plain ``pip install winuia-auto`` stays a library install: no MCP dependency and
nothing is written outside site-packages. Installing the extras opts in:

    pip install "winuia-auto[mcp]"      # MCP server dependency
    pip install "winuia-auto[skills]"   # then: winuia-skills

This module only needs the standard library, so the deployment command works
without the ``mcp`` extra.
"""
from __future__ import annotations
import argparse, shutil, sys
from datetime import datetime
from pathlib import Path


DEFAULT_SKILLS_DIR = Path.home() / ".codex" / "skills"
DEFAULT_CONFIG = Path.home() / ".codex" / "config.toml"
SERVER_SECTION = "[mcp_servers.winuia-auto]"


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _toml_string(value: str) -> str:
    return '"{}"'.format(str(value).replace("\\", "\\\\"))


def _server_snippet(python: str) -> str:
    return "\n".join([
        SERVER_SECTION,
        "command = {}".format(_toml_string(python)),
        'args = ["-m", "winuia.mcp.server"]',
        "",
    ])


def _install_skills(source: Path, dest: Path, force: bool) -> tuple:
    """Copy the bundled skills. Existing directories are never deleted silently."""
    installed, skipped, backups = [], [], []
    for skill in sorted(source.iterdir()):
        if not (skill.is_dir() and (skill / "SKILL.md").is_file()):
            continue
        target = dest / skill.name
        if target.exists():
            if not force:
                skipped.append(str(target))
                continue
            backup = target.with_name("{}.bak-{}".format(target.name, _timestamp()))
            shutil.move(str(target), str(backup))
            backups.append(str(backup))
        shutil.copytree(skill, target)
        installed.append(str(target))
    return installed, skipped, backups


def _write_mcp_config(path: Path, python: str) -> tuple:
    """Append the MCP server section once. Returns (changed, message, backup)."""
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if SERVER_SECTION in existing:
        return False, "already configured", ""
    backup = ""
    if existing:
        backup_path = path.with_name("{}.bak-{}".format(path.name, _timestamp()))
        shutil.copy2(str(path), str(backup_path))
        backup = str(backup_path)
    separator = "" if not existing or existing.endswith("\n") else "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{}\n{}".format(separator, _server_snippet(python)))
    return True, "configured", backup


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deploy winuia-auto Skills and register the MCP server for Codex")
    parser.add_argument("--skills-dir", default=str(DEFAULT_SKILLS_DIR),
                        help="Destination skills directory (default: ~/.codex/skills)")
    parser.add_argument("--force", action="store_true",
                        help="Replace existing skill directories after backing them up")
    parser.add_argument("--config", default="",
                        help="Codex config.toml to update (pass with --write-config)")
    parser.add_argument("--write-config", action="store_true",
                        help="Append the [mcp_servers.winuia-auto] section to the Codex config")
    parser.add_argument("--python", default="",
                        help="Interpreter for the MCP server (default: this interpreter)")
    parser.add_argument("--print-mcp-config", action="store_true",
                        help="Only print the config snippet")
    args = parser.parse_args()

    python = str(Path(args.python).resolve()) if args.python else str(Path(sys.executable).resolve())

    if args.print_mcp_config:
        print(_server_snippet(python).rstrip("\n"))
        return 0

    source = Path(__file__).resolve().parents[1] / "skills"
    if not source.exists():
        print("Bundled skills directory not found: {}".format(source), file=sys.stderr)
        print("Install from a wheel/sdist that ships winuia/skills, or run this from "
              "the source checkout.", file=sys.stderr)
        return 1

    dest = Path(args.skills_dir).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    installed, skipped, backups = _install_skills(source, dest, args.force)

    print("Installed Skills:")
    for path in installed or ["  (none)"]:
        print("  {}".format(path))
    if skipped:
        print("Skipped (already present, use --force to replace):")
        for path in skipped:
            print("  {}".format(path))
    if backups:
        print("Backed up before replacing:")
        for path in backups:
            print("  {}".format(path))

    if args.write_config:
        config = Path(args.config).expanduser() if args.config else DEFAULT_CONFIG
        changed, message, backup = _write_mcp_config(config, python)
        print("Codex MCP config ({}): {}".format(config, message))
        if changed:
            print("  command = {}".format(_toml_string(python)))
            print('  args = ["-m", "winuia.mcp.server"]')
        if backup:
            print("  previous config backed up to {}".format(backup))
        if changed:
            print("  restart the Codex app (or reload the window) so it picks up the server.")
    else:
        print("")
        print("Add this to {} (or re-run with --write-config):".format(DEFAULT_CONFIG))
        print("")
        print(_server_snippet(python).rstrip("\n"))

    if not args.print_mcp_config:
        print("")
        print("Notes:")
        print("  - The MCP server runs in this interpreter: {}".format(python))
        print("  - Install its dependency with: \"{}\" -m pip install \"winuia-auto[mcp]\"".format(python))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
