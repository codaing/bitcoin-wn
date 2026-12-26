"""Minimal Python wrapper for the official Marmot / White Noise `wnd` daemon."""

from .binary import (
    MDK_REPO,
    MDK_TAG,
    MDK_VERSION,
    WndBinaryNotFoundError,
    get_platform_binary_name,
    get_wnd_path,
    get_wnd_version,
)
from .daemon import (
    WndConfig,
    WndDaemon,
    WndDaemonError,
    WndStartupError,
)

__version__ = "0.1.1"

__all__ = [
    "MDK_REPO",
    "MDK_TAG",
    "MDK_VERSION",
    "WndBinaryNotFoundError",
    "WndConfig",
    "WndDaemon",
    "WndDaemonError",
    "WndStartupError",
    "__version__",
    "get_platform_binary_name",
    "get_wnd_path",
    "get_wnd_version",
]
