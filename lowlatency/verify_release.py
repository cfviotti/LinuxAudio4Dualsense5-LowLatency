"""Compare a packaged release and its checksum with a trusted Git revision."""

from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from package import (BINARIES, BUILD_STEPS, BUILD_TOOLS, BUNDLED_METHODS, MODULES, NAME, ROOT, elf_dependencies,
                     snapshot, source_members, verify_executable)


def git_identity(ref):
    revision = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
        cwd=ROOT, text=True).strip()
    tree, epoch = subprocess.check_output(
        ["git", "--no-replace-objects", "show", "-s", "--format=%T%n%ct", revision], cwd=ROOT, text=True).splitlines()
    return {"source_revision": revision, "source_tree": tree, "source_date_epoch": int(epoch)}


def source_files(identity):
    scratch = ROOT / "dist"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".release-verify-", dir=scratch) as directory:
        archive_path = Path(directory) / "source.tar"
        snapshot(identity["source_revision"], archive_path)
        with tarfile.open(archive_path, mode="r:") as source:
            files = {}
            for item, relative in source_members(source):
                with source.extractfile(item) as stream:
                    digest = file_digest(stream, "sha256").hexdigest()
                files[relative.as_posix()] = (digest, 0o755 if item.mode & 0o111 else 0o644)
    for method in BUNDLED_METHODS:
        files[f"harness/{method}"] = files[f"research/methods/{method}"]
    return files


def payload_files(bundle):
    entries = {}
    for item in bundle:
        path = PurePosixPath(item.name)
        if (path.is_absolute() or ".." in path.parts or item.name != path.as_posix()
                or not path.parts or path.parts[0] != NAME or item.name in entries
                or item.type not in (tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE) or item.sparse
                or item.mode not in ((0o755,) if item.isdir() else (0o644, 0o755))):
            raise ValueError(f"Unexpected archive entry: {item.name}.")
        entries[item.name] = item
    if NAME not in entries or not entries[NAME].isdir():
        raise ValueError("The package root directory is missing.")
    for filename in entries:
        if filename == NAME:
            continue
        parent = PurePosixPath(filename).parent.as_posix()
        if parent not in entries or not entries[parent].isdir():
            raise ValueError(f"Invalid package directory for {filename}.")
    files = {name.removeprefix(NAME + "/"): item for name, item in entries.items() if item.isreg()}
    parents = {parent.as_posix() for item in files.values() for parent in PurePosixPath(item.name).parents
               if parent.parts}
    if parents != {name for name, item in entries.items() if item.isdir()}:
        raise ValueError("The archive has extra directories.")
    return files


def read_receipt(bundle, item):
    if item.size > 4 * 1024 * 1024:
        raise ValueError(f"Package metadata is too large: {item.name}.")
    with bundle.extractfile(item) as stream:
        raw = stream.read()
    record = json.loads(raw)
    if not isinstance(record, dict):
        raise ValueError(f"Expected an object in {item.name}.")
    return record, sha256(raw).hexdigest()


def verify_dependencies(bundle, files, recorded):
    if not isinstance(recorded, dict) or recorded.keys() != set(BINARIES):
        raise ValueError("The build receipt needs dependency information for every packaged binary.")
    with TemporaryDirectory(prefix=".release-elf-", dir=ROOT / "dist") as directory:
        for name in BINARIES:
            binary = Path(directory) / name
            with bundle.extractfile(files[f"bin/{name}"]) as source, binary.open("xb") as copy:
                shutil.copyfileobj(source, copy)
            if elf_dependencies(binary) != recorded[name]:
                raise ValueError(f"ELF dependencies differ from the build receipt: {name}.")


def verify_build_recipe(build):
    for field, keys in (("build_tools", BUILD_TOOLS), ("pkg_config_versions", MODULES)):
        values = build.get(field)
        if (not isinstance(values, dict) or values.keys() != set(keys)
                or not all(isinstance(value, str) and value.strip() for value in values.values())):
            raise ValueError(f"The build receipt needs recorded versions for {field}.")
    compiler, target = build.get("compiler"), build.get("compiler_target")
    if (not isinstance(compiler, str) or not compiler.strip()
            or not isinstance(target, str) or not target.startswith("x86_64-")):
        raise ValueError("The build receipt needs the compiler version and x86-64 target.")
    if build.get("make_targets") != [list(step) for step in BUILD_STEPS]:
        raise ValueError("The build receipt does not list the package's Make targets.")


def verify(archive, checksum, ref):
    identity = git_identity(ref)
    sources = source_files(identity)
    binaries = {f"bin/{name}" for name in BINARIES}
    expected_names = set(sources) | binaries | {"MANIFEST.json", "BUILD.json"}
    with checksum.open(encoding="utf-8") as stream:
        line = stream.read(4096)
    expected = re.fullmatch(r"([0-9a-f]{64})  " + re.escape(archive.name) + r"\n?", line)
    with archive.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
        if not expected or expected[1] != digest:
            raise ValueError("The archive does not match its checksum file.")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as bundle:
            files = payload_files(bundle)
            if files.keys() != expected_names:
                raise ValueError("The archive file list does not match the selected release sources.")
            manifest, manifest_digest = read_receipt(bundle, files.pop("MANIFEST.json"))
            build, build_digest = read_receipt(bundle, files["BUILD.json"])
            if (any(build.get(key) != value for key, value in identity.items())
                    or manifest.get("source_revision") != identity["source_revision"]
                    or manifest.get("source_date_epoch") != identity["source_date_epoch"]):
                raise ValueError("The package receipts do not match the selected Git revision.")
            verify_build_recipe(build)
            hashes = manifest.get("sha256")
            if not isinstance(hashes, dict) or hashes.keys() != files.keys():
                raise ValueError("The archive file list does not match its manifest.")
            for name, item in files.items():
                with bundle.extractfile(item) as member:
                    if name in binaries:
                        if item.mode != 0o755:
                            raise ValueError(f"{name} is missing its executable mode.")
                        verify_executable(member, item.size, name)
                        member.seek(0)
                    actual = file_digest(member, "sha256").hexdigest()
                if actual != hashes[name]:
                    raise ValueError(f"Archive checksum mismatch: {name}.")
                if name in sources and (actual, item.mode) != sources[name]:
                    raise ValueError(f"Archived file differs from Git: {name}.")
            verify_dependencies(bundle, files, build.get("elf_dependencies"))
    method_hashes = {Path(name).name: hashes[name] for name in sorted(sources)
                     if Path(name).parent == Path("research/methods") and Path(name).suffix == ".py"}
    recorder_inputs = {name: hashes[f"harness/{name}"] for name in ("EdgeWasapiCapture.cs", "wasapi_stream.py")}
    return identity | {"archive_sha256": digest, "manifest_sha256": manifest_digest,
                       "build_receipt_sha256": build_digest,
                       "sender_sha256": hashes["bin/sender-bin"], "probe_sha256": hashes["bin/continuous-probe"],
                       "source_files_verified": len(sources),
                       "payload_files_verified": len(files), "elf_dependencies_verified": len(BINARIES),
                       "research_method_sha256": method_hashes, "recorder_inputs_sha256": recorder_inputs}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--revision", required=True, help="expected trusted Git tag or commit")
    parser.add_argument("--checksum", type=Path, help="checksum file beside the archive by default")
    args = parser.parse_args()
    try:
        checksum = args.checksum or args.archive.with_name(args.archive.name + ".sha256")
        print(json.dumps(verify(args.archive, checksum, args.revision), indent=2))
    except (OSError, ValueError, EOFError, tarfile.TarError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Release verification failed: {error}\n")
