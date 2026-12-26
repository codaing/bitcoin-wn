"""Unit and integration tests for bitcoin-wn."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from bitcoin_wn import (
    MDK_TAG,
    MDK_VERSION,
    WndBinaryNotFoundError,
    WndConfig,
    WndDaemon,
    get_platform_binary_name,
    get_wnd_path,
    get_wnd_version,
)
from bitcoin_wn.binary import ENV_WND_PATH


def test_platform_binary_name() -> None:
    assert get_platform_binary_name("linux") == "wnd"
    assert get_platform_binary_name("darwin") == "wnd"
    assert get_platform_binary_name("win32") == "wnd.exe"


def test_mdk_version_constants() -> None:
    assert MDK_VERSION
    assert MDK_TAG


def test_windows_pipe_name(tmp_path: Path) -> None:
    from bitcoin_wn.daemon import windows_pipe_name

    assert windows_pipe_name(Path(r"\\.\pipe\custom-wn")) == r"\\.\pipe\custom-wn"
    derived = windows_pipe_name(tmp_path / "wnd.sock")
    assert derived.startswith("\\\\.\\pipe\\wn-")
    assert len(derived) == len("\\\\.\\pipe\\wn-") + 32


def test_env_override_missing_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ENV_WND_PATH, str(tmp_path / "does-not-exist"))
    with pytest.raises(WndBinaryNotFoundError):
        get_wnd_path()


def test_env_override_valid_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    if os.name == "nt":
        pytest.skip("Shell script stub is Unix-only")
    fake = tmp_path / "wnd"
    fake.write_text("#!/bin/sh\necho 'wnd 0.24.0'\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv(ENV_WND_PATH, str(fake))
    assert get_wnd_path() == fake.resolve()
    assert "0.24.0" in get_wnd_version()


def test_build_command(tmp_path: Path) -> None:
    fake = tmp_path / "wnd"
    fake.write_text("", encoding="utf-8")
    sock = tmp_path / "wnd.sock"
    cfg = WndConfig(
        home_dir=tmp_path / "home",
        socket_path=sock,
        discovery_relays=("wss://relay.example.com",),
        default_account_relays=("wss://relay.example.com",),
        secret_store="file",
        wnd_path=fake,
    )
    daemon = WndDaemon(cfg)
    cmd = daemon.build_command()
    assert cmd[0] == str(fake)
    assert "--home" in cmd
    assert "--socket" in cmd
    assert str(sock.resolve()) in cmd
    assert "--secret-store" in cmd
    assert "file" in cmd


def test_live_wnd_lifecycle(tmp_path: Path) -> None:
    """Runs against the real `wnd` binary when bundled or provided via BITCOIN_WN_WND_PATH."""
    try:
        wnd_path = get_wnd_path()
    except WndBinaryNotFoundError:
        pytest.skip("No wnd binary available in test environment")

    if os.name != "nt" and not os.access(wnd_path, os.X_OK):
        pytest.skip(f"{wnd_path} is not executable")

    # On Unix/macOS, stay well under the 104-byte sun_path limit by placing
    # the socket inside a short /tmp directory. On Windows, wnd maps any path
    # to a local Named Pipe (`\\.\pipe\wn-<hash>`).
    import contextlib
    import tempfile

    ctx = (
        tempfile.TemporaryDirectory(dir="/tmp", prefix="bwn-")
        if os.name != "nt"
        else contextlib.nullcontext(str(tmp_path))
    )
    with ctx as sock_dir:
        socket_path = Path(sock_dir) / "w.sock"
        cfg = WndConfig(
            home_dir=tmp_path / "home",
            socket_path=socket_path,
            discovery_relays=("wss://127.0.0.1:1",),
            default_account_relays=("wss://127.0.0.1:1",),
            secret_store="file",
            startup_timeout=15.0,
            wnd_path=wnd_path,
        )
        with WndDaemon(cfg) as daemon:
            assert daemon.is_running()
            assert daemon.socket_path == socket_path.resolve()
            assert daemon.health_check()
            status = daemon.status()
            assert status["running"] is True
            assert status["pid"] == daemon.pid

        assert not daemon.is_running()
        assert not daemon.ping(timeout=0.5)
