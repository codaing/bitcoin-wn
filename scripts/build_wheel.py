"""Build a platform-specific wheel containing the compiled `wnd` binary."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "src" / "bitcoin_wn" / "bin"


def retag_wheel(wheel_path: Path, platform_tag: str) -> Path:
    """Retag a `py3-none-any` wheel to `py3-none-<platform_tag>` and update WHEEL metadata."""
    parts = wheel_path.stem.split("-")
    if len(parts) < 5:
        raise ValueError(f"Unexpected wheel filename: {wheel_path.name}")
    parts[-1] = platform_tag
    new_name = "-".join(parts) + ".whl"
    target = wheel_path.with_name(new_name)

    with (
        zipfile.ZipFile(wheel_path, "r") as zin,
        zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zout,
    ):
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.endswith(".dist-info/WHEEL"):
                lines = data.decode("utf-8").splitlines()
                new_lines = [
                    f"Tag: py3-none-{platform_tag}" if line.startswith("Tag:") else line
                    for line in lines
                ]
                data = ("\n".join(new_lines) + "\n").encode("utf-8")
            zout.writestr(item, data)

    wheel_path.unlink()
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Build platform wheel for bitcoin-wn.")
    parser.add_argument("--wnd-binary", type=Path, required=True, help="Path to compiled wnd")
    parser.add_argument(
        "--platform-tag",
        type=str,
        required=True,
        help="Wheel platform tag (e.g. manylinux_2_17_x86_64, macosx_11_0_arm64)",
    )
    parser.add_argument("--out-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()

    binary_name = "wnd.exe" if args.wnd_binary.name.endswith(".exe") else "wnd"
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    staged = BIN_DIR / binary_name
    shutil.copy2(args.wnd_binary, staged)
    if binary_name == "wnd":
        staged.chmod(0o755)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--outdir", str(args.out_dir)],
            cwd=ROOT,
            check=True,
        )
    finally:
        staged.unlink(missing_ok=True)

    wheels = sorted(args.out_dir.glob("bitcoin_wn-*-py3-none-any.whl"))
    if not wheels:
        raise RuntimeError(f"No built wheel found in {args.out_dir}")
    retagged = retag_wheel(wheels[-1], args.platform_tag)
    print(f"Built platform wheel: {retagged}")


if __name__ == "__main__":
    main()
