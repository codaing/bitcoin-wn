# bitcoin-wn

Minimal Python package that distributes and manages the official Marmot / White Noise `wnd` daemon binary built from [`marmot-protocol/mdk`](https://github.com/marmot-protocol/mdk) (pinned at `v0.24.0`, with zero patches).

## Scope

`bitcoin-wn` intentionally does **not** implement Marmot messaging abstractions or a new IPC protocol. Its sole responsibilities are:

- Bundling precompiled `wnd` binaries in platform-specific Python wheels.
- Locating the bundled (or overridden) `wnd` executable and reporting its version.
- Starting, health-checking, and cleanly shutting down `wnd`.
- Exposing `wnd`'s existing IPC endpoint (`socket_path`).

All Marmot / White Noise protocol integration lives in `bitcoin-nostr-chat`.

## Usage

```python
from pathlib import Path
from bitcoin_wn import WndConfig, WndDaemon, get_wnd_path, get_wnd_version

print("wnd binary:", get_wnd_path())
print("wnd version:", get_wnd_version())

config = WndConfig(
    home_dir=Path("/tmp/my-wn-home"),
    discovery_relays=("wss://relay.damus.io",),
    default_account_relays=("wss://relay.damus.io",),
    secret_store="file",
)

with WndDaemon(config) as daemon:
    assert daemon.health_check()
    print("IPC socket:", daemon.socket_path)
    print("Status:", daemon.status())
```

## Platform Notes

- **Linux (`x86_64`, `aarch64`)** and **macOS (`x86_64`, `arm64`)**: Precompiled `wnd` wheels are built directly from upstream `marmot-protocol/mdk` `v0.24.0`.
- **Windows**: Upstream `marmot-protocol/mdk` `crates/cli` (`wnd`) currently uses Unix domain sockets. `bitcoin-wn` includes `wnd.exe` binary discovery so Windows wheels can be enabled automatically once upstream adds Windows IPC support.
