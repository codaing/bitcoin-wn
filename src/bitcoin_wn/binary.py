"""Locate the bundled `wnd` binary and report its version."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

MDK_REPO = "https://github.com/codaing/mdk.git"
MDK_VERSION = "0.25.0-dev"
MDK_TAG = "73aa44cfb74bd8c7f760f22e921a97243ab96a61"

ENV_WND_PATH = "BITCOIN_WN_WND_PATH"


class WndBinaryNotFoundError(FileNotFoundError):
    """Raised when no usable `wnd` binary can be located."""


def get_platform_binary_name(platform: str | None = None) -> str:
    """Return the platform-specific executable name for `wnd`."""
    target = platform if platform is not None else sys.platform
    return "wnd.exe" if target.startswith("win") else "wnd"


def _ensure_executable(path: Path) -> None:
    if sys.platform.startswith("win"):
        return
    mode = path.stat().st_mode
    if not (mode & stat.S_IXUSR):
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def get_wnd_path() -> Path:
    """Locate the `wnd` executable.

    Resolution order:
    1. ``BITCOIN_WN_WND_PATH`` environment variable (for development / custom builds).
    2. Bundled binary at ``bitcoin_wn/bin/wnd`` (or ``wnd.exe`` on Windows).
    3. ``wnd`` on ``PATH``.
    """
    env_override = os.environ.get(ENV_WND_PATH)
    if env_override:
        override_path = Path(env_override).expanduser().resolve()
        if override_path.is_file():
            _ensure_executable(override_path)
            return override_path
        raise WndBinaryNotFoundError(f"{ENV_WND_PATH} points to non-existent file: {override_path}")

    binary_name = get_platform_binary_name()
    bundled = Path(__file__).resolve().parent / "bin" / binary_name
    if bundled.is_file():
        _ensure_executable(bundled)
        return bundled

    on_path = shutil.which(binary_name)
    if on_path:
        return Path(on_path).resolve()

    raise WndBinaryNotFoundError(
        f"Could not locate `{binary_name}`. Checked {ENV_WND_PATH}, bundled path "
        f"{bundled}, and system PATH."
    )


def get_wnd_version(wnd_path: Path | None = None) -> str:
    """Return the version string reported by `wnd --version` (or pinned MDK version)."""
    binary = wnd_path if wnd_path is not None else get_wnd_path()
    try:
        completed = subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except OSError as exc:
        raise WndBinaryNotFoundError(f"Failed to execute {binary}: {exc}") from exc

    output = (completed.stdout or completed.stderr).strip()
    if completed.returncode == 0 and output:
        return output
    return f"wnd (mdk {MDK_VERSION})"
