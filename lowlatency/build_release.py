"""Build the Steam Deck package from a clean Git checkout and record its toolchain."""

from argparse import ArgumentParser
import os
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from package import BINARIES, ROOT, package, snapshot


MODULES = ("libpipewire-0.3", "opus", "zlib")
BUILD_STEPS = (("lowlatency/sender", "all", "labs"), ("lowlatency/harness", "all"))


def command(args, env):
    return subprocess.check_output(args, cwd=ROOT, env=env, text=True).strip()


def build_release(staging):
    env = dict(os.environ)
    for argument in ("CFLAGS", "CPPFLAGS", "LDFLAGS", "MAKEFLAGS", "GNUMAKEFLAGS",
                     "MAKEOVERRIDES", "MFLAGS", "LD_PRELOAD"):
        env.pop(argument, None)
    env["LC_ALL"] = "C"

    staging = staging.resolve()
    if staging.exists():
        raise ValueError("Choose a new output directory for this package.")
    if command(["git", "status", "--porcelain", "--untracked-files=normal"], env):
        raise ValueError("Use a clean Git checkout so the recorded revision identifies the build inputs.")
    revision, source_tree, epoch_text = command(["git", "show", "-s", "--format=%H%n%T%n%ct", "HEAD"], env).splitlines()
    epoch = int(epoch_text)
    env["SOURCE_DATE_EPOCH"] = epoch_text
    target = command(["gcc", "-dumpmachine"], env)
    compiler = command(["gcc", "--version"], env).splitlines()[0]
    dependencies = {module: command(["pkg-config", "--modversion", module], env) for module in MODULES}

    scratch = ROOT / "dist"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".release-build-", dir=scratch) as directory:
        work = Path(directory)
        archive_path = work / "source.tar"
        source = work / "source"
        build = work / "bin"
        snapshot(revision, archive_path, env=env)
        with tarfile.open(archive_path, mode="r:") as archive:
            archive.extractall(source, filter="data")
        for path, *targets in BUILD_STEPS:
            subprocess.run(["make", "-C", path, "CC=gcc", f"OUTPUT={build}", *targets],
                           cwd=source, env=env, check=True)
        abi = {}
        for name in BINARIES:
            binary = str(build / name)
            dynamic = command(["readelf", "--dynamic", "--wide", binary], env)
            version = command(["readelf", "--version-info", "--wide", binary], env)
            abi[name] = {"libraries": sorted(set(re.findall(r"Shared library: \[([^\]]+)\]", dynamic))),
                         "glibc_versions": sorted(set(re.findall(r"\bGLIBC_\d+(?:\.\d+)+\b", version)))}
        receipt = {"source_revision": revision, "source_tree": source_tree, "source_date_epoch": epoch, "compiler": compiler,
                   "compiler_target": target, "pkg_config_versions": dependencies,
                   "make_targets": [list(step) for step in BUILD_STEPS], "elf_dependencies": abi}
        package(build, staging, revision, source_archive=archive_path, epoch=epoch, build_receipt=receipt)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path, help="new disk-backed package directory")
    args = parser.parse_args()
    try:
        build_release(args.staging)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Build could not finish: {error}\n")
