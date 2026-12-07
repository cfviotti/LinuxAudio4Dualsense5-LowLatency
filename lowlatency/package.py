"""Assemble a player release from the local sources and the compiled senders."""

import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tarfile
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
NAME = "dualsense-edge-lowlatency"
BINARIES = ("sender-bin", "sender-adjustable", "sender-optional", "continuous-probe")
MODULES = ("libpipewire-0.3", "opus", "zlib")
BUILD_TOOLS = ("python3", "git", "make", "readelf", "pkg-config")
BUILD_STEPS = (("lowlatency/sender", "all", "labs"), ("lowlatency/harness", "all"))
SOURCE_TREES = {
    "docs": "docs",
    "research": "research",
    "lowlatency/edge_audio": "edge_audio",
    "lowlatency/ui": "ui",
    "lowlatency/harness": "harness",
    "lowlatency/radio": "radio",
    "lowlatency/sender": "lowlatency/sender",
}
ROOT_FILES = {
    "LICENSE": "LICENSE",
    "README.md": "README.md",
    "lowlatency/install.py": "install.py",
    "lowlatency/release.Dockerfile": "lowlatency/release.Dockerfile",
    "src/ds5_membrane_sink.c": "src/ds5_membrane_sink.c",
    f"lowlatency/{NAME}.service": f"{NAME}.service",
    f"lowlatency/{NAME}.desktop": f"{NAME}.desktop",
}
BUNDLED_METHODS = ("waveform.py", "score.py")
ELF_HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
PROGRAM_HEADER = struct.Struct("<IIQQQQQQ")
GLIBC_INTERPRETER = b"/lib64/ld-linux-x86-64.so.2\0"


def snapshot(revision, destination, *, env=None):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("The source revision must be a full Git commit ID.")
    git = ["git", "--no-replace-objects"]
    listing = subprocess.check_output([*git, "ls-tree", "-rlz", revision], cwd=ROOT, env=env)
    # Read committed blobs directly. Git archive can filter and rewrite
    # files according to repository-local attributes.
    with tarfile.open(destination, "x:") as archive, subprocess.Popen(
            [*git, "cat-file", "--batch"], cwd=ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
        for entry in listing.split(b"\0"):
            if not entry:
                continue
            meta, name = entry.split(b"\t", 1)
            mode, kind, oid, size = meta.split()
            path = os.fsdecode(name)
            if kind != b"blob" or mode not in (b"100644", b"100755"):
                raise ValueError(f"The release source needs an ordinary Git file: {path}.")
            item = tarfile.TarInfo(path)
            item.size = int(size)
            item.mode = int(mode[-3:], 8)
            reader.stdin.write(oid + b"\n")
            reader.stdin.flush()
            if reader.stdout.readline().split() != [oid, kind, size]:
                raise ValueError(f"Git did not return the pinned blob for {path}.")
            archive.addfile(item, reader.stdout)
            if reader.stdout.read(1) != b"\n":
                raise ValueError(f"Git truncated the pinned blob for {path}.")
        reader.stdin.close()
        if reader.wait() != 0:
            raise ValueError("Git could not read the complete source tree.")


def elf_dependencies(binary):
    env = dict(os.environ, LC_ALL="C")
    env.pop("LD_PRELOAD", None)
    env.pop("LD_LIBRARY_PATH", None)
    dynamic = subprocess.check_output(["readelf", "--dynamic", "--wide", str(binary)],
                                      env=env, text=True)
    versions = subprocess.check_output(["readelf", "--version-info", "--wide", str(binary)],
                                       env=env, text=True)
    return {
        "libraries": sorted(set(re.findall(r"Shared library: \[([^\]]+)\]", dynamic))),
        "glibc_versions": sorted(set(re.findall(r"\bGLIBC_\d+(?:\.\d+)+\b", versions))),
    }


def verify_executable(stream, size, name):
    """Check the executable layout before trusting dependency metadata."""
    invalid = f"{name} needs a loadable x86-64 glibc executable."
    header = stream.read(ELF_HEADER.size)
    if len(header) != ELF_HEADER.size:
        raise ValueError(invalid)
    (ident, kind, machine, version, entry, table, _, _, header_size,
     segment_size, count, _, _, _) = ELF_HEADER.unpack(header)
    if (not ident.startswith(b"\x7fELF\x02\x01\x01") or kind not in (2, 3) or machine != 62 or version != 1
            or header_size != ELF_HEADER.size or segment_size != PROGRAM_HEADER.size or not 0 < count <= 256
            or not header_size <= table <= size - segment_size * count):
        raise ValueError(invalid)
    stream.seek(table)
    raw = stream.read(segment_size * count)
    if len(raw) != segment_size * count:
        raise ValueError(invalid)
    entry_mapped = False
    interpreters = []
    for segment, flags, offset, address, _, stored, memory, _ in PROGRAM_HEADER.iter_unpack(raw):
        if segment in (1, 3) and offset + stored > size:
            raise ValueError(invalid)
        if segment == 1:
            if stored > memory:
                raise ValueError(invalid)
            if flags & 1 and address <= entry < address + stored:
                entry_mapped = True
        elif segment == 3:
            interpreters.append((offset, stored))
    if not entry_mapped or len(interpreters) != 1 or interpreters[0][1] != len(GLIBC_INTERPRETER):
        raise ValueError(invalid)
    stream.seek(interpreters[0][0])
    if stream.read(len(GLIBC_INTERPRETER)) != GLIBC_INTERPRETER:
        raise ValueError(invalid)


def source_members(source):
    for item in source:
        path = Path(item.name)
        tree = next((parent for parent in SOURCE_TREES if path.is_relative_to(parent)), None)
        relative = ROOT_FILES.get(item.name)
        if tree is not None:
            relative = Path(SOURCE_TREES[tree]) / path.relative_to(tree)
        if relative is None or item.isdir():
            continue
        if not item.isfile() or path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Package source needs an ordinary committed file: {item.name}.")
        yield item, Path(relative)


def copy_tracked_sources(payload, source_archive):
    with tarfile.open(source_archive, mode="r:") as source:
        for item, relative in source_members(source):
            destination = payload / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(item) as original, destination.open("xb") as copy:
                shutil.copyfileobj(original, copy)
            destination.chmod(0o755 if item.mode & 0o111 else 0o644)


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


def package(build, staging, revision, *, source_archive, epoch, build_receipt):
    if not 0 <= epoch < 2 ** 32:
        raise ValueError("The archive timestamp is outside the gzip range.")
    if staging.exists() or staging.is_symlink():
        raise ValueError("Choose a new output directory for this package.")
    for name in BINARIES:
        file = build / name
        info = file.stat()
        if not info.st_mode & 0o111:
            raise ValueError(f"{name} is missing its executable mode.")
        with file.open("rb") as binary:
            verify_executable(binary, info.st_size, name)
    staging.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".package-staging-", dir=staging.parent) as directory:
        pending = Path(directory) / "release"
        payload = pending / NAME
        (payload / "bin").mkdir(parents=True)
        for filename in BINARIES:
            shutil.copy2(build / filename, payload / "bin" / filename)
        copy_tracked_sources(payload, source_archive)
        for method in BUNDLED_METHODS:
            shutil.copy2(payload / "research/methods" / method, payload / "harness")
        (payload / "BUILD.json").write_text(json.dumps(build_receipt, indent=2, sort_keys=True) + "\n")
        hashes = {item.relative_to(payload).as_posix(): sha256(item.read_bytes()).hexdigest()
                  for item in sorted(payload.rglob("*")) if item.is_file()}
        manifest = {"source_revision": revision, "source_date_epoch": epoch, "sha256": hashes}
        (payload / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        archive = pending / (NAME + "-x86_64.tar.gz")
        write_archive(payload, archive, epoch)
        (pending / (archive.name + ".sha256")).write_text(
            f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
        if staging.exists() or staging.is_symlink():
            raise ValueError("The output directory appeared while assembling the package.")
        pending.rename(staging)
