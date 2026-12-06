"""Assemble a player release from the local sources and the compiled senders."""

from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "lowlatency"
NAME = "dualsense-edge-lowlatency"
BINARIES = ("sender-bin", "sender-adjustable", "sender-optional", "continuous-probe")
SOURCE_TREES = {
    "docs": "docs",
    "research": "research",
    "lowlatency/edge_audio": "edge_audio",
    "lowlatency/ui": "ui",
    "lowlatency/harness": "harness",
    "lowlatency/radio": "radio",
    "lowlatency/sender": "lowlatency/sender",
}


def copy_tracked_sources(payload):
    output = subprocess.check_output(["git", "ls-files", "-z", "--", *SOURCE_TREES], cwd=ROOT)
    for name in filter(None, output.decode("utf-8").split("\0")):
        source = Path(name)
        tree = next(parent for parent in SOURCE_TREES if source.is_relative_to(parent))
        if tree == "lowlatency/harness" and (source.suffix == ".c" or source.name == "Makefile"):
            continue
        file = ROOT / source
        if file.is_symlink() or not file.is_file():
            raise ValueError(f"Package source is not an ordinary file: {name}.")
        destination = payload / SOURCE_TREES[tree] / source.relative_to(tree)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file, destination)


def write_archive(payload, path, epoch):
    with path.open("xb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=epoch) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for item in (payload, *sorted(payload.rglob("*"))):
                arcname = item.relative_to(payload.parent).as_posix()
                info = archive.gettarinfo(str(item), arcname)
                if not (info.isdir() or info.isfile()):
                    raise ValueError(f"Unexpected archive entry: {arcname}.")
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                info.mtime = epoch
                info.mode = 0o755 if info.isdir() or info.mode & 0o111 else 0o644
                if info.isfile():
                    with item.open("rb") as source:
                        archive.addfile(info, source)
                else:
                    archive.addfile(info)


def package(build, staging, revision, *, epoch=0, build_receipt=None):
    if revision is not None and not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("The source revision must be a full Git commit ID.")
    if not 0 <= epoch < 2 ** 32:
        raise ValueError("The archive timestamp is outside the gzip range.")
    for name in BINARIES:
        file = build / name
        with file.open("rb") as binary:
            header = binary.read(20)
        if (not file.stat().st_mode & 0o111 or not header.startswith(b"\x7fELF\x02\x01\x01")
                or header[18:20] != b"\x3e\x00"):
            raise ValueError(f"{name} needs to be an executable x86-64 ELF.")
    payload = staging / NAME
    payload.mkdir(parents=True)
    (payload / "bin").mkdir()
    for filename in BINARIES:
        shutil.copy2(build / filename, payload / "bin" / filename)
    copy_tracked_sources(payload)
    shutil.copy2(ROOT / "research/methods/waveform.py", payload / "harness")
    shutil.copy2(SOURCE / "install.py", payload)
    shutil.copy2(SOURCE / (NAME + ".service"), payload)
    shutil.copy2(ROOT / "LICENSE", payload)
    shutil.copy2(ROOT / "README.md", payload)
    if build_receipt is not None:
        (payload / "BUILD.json").write_text(json.dumps(build_receipt, indent=2, sort_keys=True) + "\n")
    hashes = {item.relative_to(payload).as_posix(): sha256(item.read_bytes()).hexdigest()
              for item in sorted(payload.rglob("*")) if item.is_file()}
    manifest = {"source_revision": revision, "source_date_epoch": epoch, "sha256": hashes}
    (payload / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    archive = staging / (NAME + "-x86_64.tar.gz")
    write_archive(payload, archive, epoch)
    (staging / (archive.name + ".sha256")).write_text(
        f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("staging", type=Path, help="new disk-backed output directory")
    parser.add_argument("--revision", help="Git commit ID of the source used for the build")
    parser.add_argument("--source-date-epoch", type=int, default=0, help="fixed timestamp in the archive")
    args = parser.parse_args()
    package(args.build, args.staging, args.revision, epoch=args.source_date_epoch)
