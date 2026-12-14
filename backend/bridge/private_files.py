"""Create and verify owner-private credential and one-time grant files."""

from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import subprocess

_ACE_LINE = re.compile(r"^(.+?):(.*)$")


def _windows_owner() -> str:
    result = subprocess.run(["whoami"], check=True, capture_output=True, text=True)
    owner = result.stdout.strip()
    if not owner or "\n" in owner or "\r" in owner:
        raise PermissionError("Could not identify the current Windows account")
    return owner


def _windows_aces(path: Path) -> list[tuple[str, str]]:
    result = subprocess.run(["icacls", str(path)], check=True, capture_output=True, text=True)
    entries = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.startswith(str(path)):
            line = line[len(str(path)):].strip()
        match = _ACE_LINE.match(line)
        if match:
            entries.append((match.group(1).strip(), match.group(2).strip()))
    return entries


def _windows_private(path: Path) -> bool:
    try:
        owner = _windows_owner().casefold()
        entries = _windows_aces(path)
    except (OSError, subprocess.SubprocessError):
        return False
    principals = {name.casefold() for name, _ in entries}
    if owner not in principals or not entries:
        return False
    if principals != {owner}:
        return False
    # Inherited ACEs or permissions broader than Full Control indicate the ACL
    # was not locked down to the current account.
    return all("(I)" not in rights and "(DENY)" not in rights and "(F)" in rights
               for _, rights in entries)


def is_private_file(path: str | Path) -> bool:
    path = Path(path)
    if os.name == "nt":
        return _windows_private(path)
    try:
        return stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    except OSError:
        return False


def secure_private_file(path: str | Path) -> None:
    """Restrict an existing file to its owner."""
    path = Path(path)
    if os.name != "nt":
        os.chmod(path, 0o600)
        if not is_private_file(path):
            raise PermissionError("Could not restrict file permissions")
        return

    owner = _windows_owner()
    subprocess.run(["icacls", str(path), "/inheritance:r"], check=True,
                   capture_output=True, text=True)
    # Remove any explicit ACE inherited from a managed/sandboxed workspace.
    for principal, _ in _windows_aces(path):
        if principal.casefold() != owner.casefold():
            subprocess.run(["icacls", str(path), "/remove", principal], check=True,
                           capture_output=True, text=True)
    subprocess.run(["icacls", str(path), "/grant:r", f"{owner}:(F)"],
                   check=True, capture_output=True, text=True)
    if not is_private_file(path):
        raise PermissionError("Could not set a private Windows ACL")
