"""Copy verbatim notices from the actual build environment into a release."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import sys
from pathlib import Path


def collect(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    notices = []
    for name, suffix, filename in (
        ("PyInstaller", "licenses/COPYING.txt", "PyInstaller-COPYING.txt"),
        ("pyinstaller-hooks-contrib", "licenses/LICENSE", "pyinstaller-hooks-contrib-LICENSE.txt"),
        ("cffi", "LICENSE", "cffi-LICENSE.txt"),
    ):
        distribution = importlib.metadata.distribution(name)
        entry = next(path for path in distribution.files or [] if path.as_posix().endswith('/' + suffix))
        data = distribution.locate_file(entry).read_bytes()
        (output / filename).write_bytes(data)
        notices.append({"package": name, "version": distribution.version,
                        "distributionFile": str(entry), "file": filename,
                        "sha256": hashlib.sha256(data).hexdigest()})
    (output / "license-sources.json").write_text(json.dumps(notices, indent=2) + "\n", encoding="utf-8")
    versions = {"Python": sys.version.split()[0], **{
        name: importlib.metadata.version(name) for name in (
            "PySide6-Essentials", "shiboken6", "cryptography", "PyInstaller", "pyinstaller-hooks-contrib",
            "PyYAML", "cffi", "zstandard")}}
    (output / "runtime-versions.json").write_text(json.dumps(versions, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    collect(parser.parse_args().output)
