"""Minimal process lifecycle manager for the official `wnd` daemon."""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from .binary import get_wnd_path

logger = logging.getLogger(__name__)

DEFAULT_RELAYS: tuple[str, ...] = (
    "wss://relay.damus.io",
    "wss://nos.lol",
)


class WndDaemonError(RuntimeError):
    """Base error raised by `WndDaemon`."""


class WndStartupError(WndDaemonError):
    """Raised when `wnd` fails to start or become healthy within timeout."""


@dataclass(frozen=True)
class WndConfig:
    """Configuration for launching a `wnd` daemon instance."""

    home_dir: Path
    socket_path: Path | None = None
    logs_dir: Path | None = None
    discovery_relays: tuple[str, ...] = DEFAULT_RELAYS
    default_account_relays: tuple[str, ...] = DEFAULT_RELAYS
    secret_store: str = "file"
    keychain_service: str | None = None
    startup_timeout: float = 15.0
    wnd_path: Path | None = None

    def resolved_socket_path(self) -> Path:
        if self.socket_path is not None:
            return self.socket_path.expanduser().resolve()
        default = self.home_dir.expanduser().resolve() / "dev" / "wnd.sock"
        if hasattr(socket, "AF_UNIX") and len(str(default).encode("utf-8")) > 80:
            import hashlib

            digest = hashlib.sha256(str(default).encode("utf-8")).hexdigest()[:16]
            base = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
            if len(str(base).encode("utf-8")) > 40:
                base = Path("/tmp")
            return base / "bitcoin-wn" / f"w-{digest}.sock"
        return default


def windows_pipe_name(socket_path: Path) -> str:
    """Map a `--socket` path to the Windows Named Pipe name used by `wnd`."""
    raw = str(socket_path)
    if raw.lower().startswith("\\\\.\\pipe\\"):
        return raw
    import hashlib

    normalized = str(socket_path.expanduser().resolve()).lower()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]
    return f"\\\\.\\pipe\\wn-{digest}"


def _ipc_request_windows(socket_path: Path, raw_line: bytes, timeout: float) -> bytes:
    """Send one NDJSON frame over a local Windows Named Pipe and read the first line."""
    pipe_name = windows_pipe_name(socket_path)
    deadline = time.monotonic() + timeout
    while True:
        try:
            with open(pipe_name, "r+b", buffering=0) as pipe:
                pipe.write(raw_line)
                chunks: list[bytes] = []
                while True:
                    chunk = pipe.read(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    if b"\n" in chunk:
                        break
                if not chunks:
                    raise WndDaemonError("wnd closed pipe without responding")
                return b"".join(chunks).split(b"\n", 1)[0]
        except OSError as exc:
            # ERROR_PIPE_BUSY (231) or pipe briefly unavailable while starting
            if time.monotonic() >= deadline:
                raise WndDaemonError(f"Failed to connect to wnd pipe {pipe_name}: {exc}") from exc
            time.sleep(0.02)


def _ipc_request(socket_path: Path, payload: Any, timeout: float = 2.0) -> dict[str, Any]:
    """Send a single NDJSON control request (`Ping`, `Status`, `Shutdown`) to `wnd`."""
    raw_line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")

    if os.name == "nt":
        first_line = _ipc_request_windows(socket_path, raw_line, timeout)
    else:
        if not hasattr(socket, "AF_UNIX"):
            raise WndDaemonError("Unix domain sockets are not supported on this platform")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(str(socket_path))
            sock.sendall(raw_line)
            sock.shutdown(socket.SHUT_WR)
            chunks: list[bytes] = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
                if b"\n" in chunk:
                    break

        if not chunks:
            raise WndDaemonError("wnd closed connection without responding")
        first_line = b"".join(chunks).split(b"\n", 1)[0]

    parsed = json.loads(first_line.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise WndDaemonError(f"Unexpected wnd IPC response type: {type(parsed).__name__}")
    return parsed


class WndDaemon:
    """Manages a single `wnd` subprocess and exposes its existing IPC socket."""

    def __init__(self, config: WndConfig) -> None:
        self._config = config
        self._process: subprocess.Popen[bytes] | None = None
        self._socket_path = config.resolved_socket_path()

    @property
    def config(self) -> WndConfig:
        return self._config

    @property
    def home_dir(self) -> Path:
        return self._config.home_dir.expanduser().resolve()

    @property
    def socket_path(self) -> Path:
        return self._socket_path

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None else None

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def build_command(self) -> list[str]:
        binary = self._config.wnd_path if self._config.wnd_path is not None else get_wnd_path()
        cmd: list[str] = [
            str(binary),
            "--home",
            str(self.home_dir),
            "--socket",
            str(self._socket_path),
            "--secret-store",
            self._config.secret_store,
        ]
        if self._config.logs_dir is not None:
            cmd.extend(["--logs-dir", str(self._config.logs_dir.expanduser().resolve())])
        if self._config.discovery_relays:
            cmd.extend(["--discovery-relays", ",".join(self._config.discovery_relays)])
        if self._config.default_account_relays:
            cmd.extend(["--default-account-relays", ",".join(self._config.default_account_relays)])
        if self._config.keychain_service:
            cmd.extend(["--keychain-service", self._config.keychain_service])
        return cmd

    def start(self) -> Path:
        """Start `wnd` and wait until its IPC socket responds to `Ping`."""
        if self.is_running():
            return self._socket_path

        self.home_dir.mkdir(parents=True, exist_ok=True)
        self._socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self._config.logs_dir is not None:
            self._config.logs_dir.expanduser().resolve().mkdir(parents=True, exist_ok=True)

        cmd = self.build_command()
        logger.debug("Starting wnd: %s", cmd)
        self._process = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ),
        )

        deadline = time.monotonic() + self._config.startup_timeout
        while time.monotonic() < deadline:
            exit_code = self._process.poll()
            if exit_code is not None:
                stderr_text = ""
                if self._process.stderr is not None:
                    stderr_text = self._process.stderr.read().decode("utf-8", errors="replace")
                self._process = None
                raise WndStartupError(
                    f"wnd exited prematurely with code {exit_code}: {stderr_text.strip()}"
                )

            if self.ping(timeout=0.5):
                return self._socket_path
            time.sleep(0.05)

        self.stop(timeout=2.0)
        raise WndStartupError(
            f"wnd did not become healthy at {self._socket_path} within "
            f"{self._config.startup_timeout:.1f}s"
        )

    def ping(self, timeout: float = 2.0) -> bool:
        """Return True if `wnd` responds cleanly to a `Ping` IPC request."""
        try:
            response = _ipc_request(self._socket_path, "Ping", timeout=timeout)
            return response.get("code") == 0
        except (OSError, ValueError, WndDaemonError):
            return False

    def status(self, timeout: float = 2.0) -> dict[str, Any]:
        """Query `wnd` with a `Status` IPC request and return the parsed `DaemonStatus`."""
        response = _ipc_request(self._socket_path, "Status", timeout=timeout)
        if response.get("code") != 0:
            raise WndDaemonError(
                f"wnd status failed (code={response.get('code')}): {response.get('stderr', '')}"
            )
        stdout = response.get("stdout", "")
        parsed = json.loads(stdout)
        if not isinstance(parsed, dict):
            raise WndDaemonError("wnd status returned non-object JSON")
        return parsed

    def health_check(self, timeout: float = 2.0) -> bool:
        """Check that the managed process is alive and answering IPC pings."""
        return self.is_running() and self.ping(timeout=timeout)

    def stop(self, timeout: float = 5.0) -> None:
        """Request a clean shutdown over IPC so SQLite/WAL closes cleanly, then wait."""
        proc = self._process
        if proc is None:
            return

        try:
            if proc.poll() is None:
                try:
                    _ipc_request(self._socket_path, "Shutdown", timeout=min(timeout, 2.0))
                except (OSError, ValueError, WndDaemonError):
                    pass

                try:
                    proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2.0)
        finally:
            if proc.stdout is not None:
                proc.stdout.close()
            if proc.stderr is not None:
                proc.stderr.close()
            self._process = None

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.stop()
