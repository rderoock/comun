"""Where memory-only data lives: a RAM-backed folder, so nothing is written to the disk."""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
from pathlib import Path

RAMDISK_MB = 256


def _macos_ramdisk() -> str | None:
    """A RAM disk that is removed on exit. macOS has no /dev/shm."""
    name = f"ComunMem{os.getpid()}"
    try:
        out = subprocess.run(["hdiutil", "attach", "-nomount", f"ram://{RAMDISK_MB * 2048}"],
                             capture_output=True, text=True, timeout=30, check=True).stdout
        dev = out.split()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return None

    def detach():
        done = subprocess.run(["hdiutil", "detach", dev, "-force"], capture_output=True, timeout=60)
        if done.returncode != 0:
            subprocess.run(["diskutil", "eject", dev], capture_output=True, timeout=60)

    try:
        subprocess.run(["diskutil", "erasevolume", "HFS+", name, dev], capture_output=True, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError):
        detach()
        return None
    atexit.register(detach)
    mount = Path("/Volumes") / name
    try:
        (mount / ".metadata_never_index").touch()      # Spotlight must not read it
    except OSError:
        pass
    return str(mount) if mount.is_dir() else None


def memory_dir() -> str | None:
    """Folder to make memory-only data in; None means the system's temp folder (which may be a disk)."""
    if Path("/dev/shm").is_dir():
        return "/dev/shm"
    if sys.platform == "darwin":
        return _macos_ramdisk()
    return None
