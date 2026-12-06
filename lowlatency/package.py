"""Assemble a player release from the local sources and the compiled senders."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tarfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "lowlatency"
NAME = "dualsense-edge-lowlatency"


def package(build, staging):
    payload = staging / NAME
    payload.mkdir(parents=True)
    (payload / "bin").mkdir()
    for filename in ("sender-bin", "sender-adjustable", "sender-optional", "continuous-probe"):
        shutil.copy2(build / filename, payload / "bin" / filename)
    shutil.copytree(SOURCE / "edge_audio", payload / "edge_audio",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(SOURCE / "ui", payload / "ui")
    shutil.copytree(SOURCE / "harness", payload / "harness",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.c", "Makefile"))
    shutil.copy2(ROOT / "research/methods/waveform.py", payload / "harness")
    shutil.copy2(SOURCE / "install.py", payload)
    shutil.copy2(ROOT / "LICENSE", payload)
    shutil.copy2(ROOT / "docs/INSTALL.md", payload / "README.md")
    hashes = {item.relative_to(payload).as_posix(): sha256(item.read_bytes()).hexdigest()
              for item in sorted(payload.rglob("*")) if item.is_file()}
    (payload / "MANIFEST.json").write_text(json.dumps({"sha256": hashes}, indent=2) + "\n")
    archive = staging / (NAME + "-x86_64.tar.gz")
    with tarfile.open(archive, "x:gz") as output:
        output.add(payload, arcname=NAME)
    (staging / (archive.name + ".sha256")).write_text(
        f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("staging", type=Path, help="new disk-backed output directory")
    args = parser.parse_args()
    package(args.build, args.staging)
