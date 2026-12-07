"""Build the Steam Deck package from a clean Git checkout and record its toolchain."""

from argparse import ArgumentParser
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from package import BINARIES, ROOT, elf_dependencies, package, snapshot


MODULES = ("libpipewire-0.3", "opus", "zlib")
BUILD_STEPS = (("lowlatency/sender", "all", "labs"), ("lowlatency/harness", "all"))


def command(args, env):
    return subprocess.check_output(args, cwd=ROOT, env=env, text=True).strip()


def build_release(staging):
    env = dict(os.environ)
    for argument in ("CFLAGS", "CPPFLAGS", "LDFLAGS", "MAKEFILES", "MAKEFLAGS", "GNUMAKEFLAGS",
                     "MAKEOVERRIDES", "MFLAGS", "CPATH", "C_INCLUDE_PATH", "LIBRARY_PATH",
                     "COMPILER_PATH", "GCC_EXEC_PREFIX", "LD_RUN_PATH", "LD_LIBRARY_PATH", "LD_PRELOAD",
                     "PKG_CONFIG_PATH", "PKG_CONFIG_LIBDIR", "PKG_CONFIG_SYSROOT_DIR"):
        env.pop(argument, None)
    env["LC_ALL"] = "C"

    if staging.is_symlink():
        raise ValueError("Choose a new output directory for this package.")
    staging = staging.resolve()
    if staging.exists():
        raise ValueError("Choose a new output directory for this package.")
    if command(["git", "status", "--porcelain", "--untracked-files=normal"], env):
        raise ValueError("Use a clean Git checkout so the recorded revision identifies the build inputs.")
    revision, source_tree, epoch_text = command(
        ["git", "--no-replace-objects", "show", "-s", "--format=%H%n%T%n%ct", "HEAD"], env).splitlines()
    epoch = int(epoch_text)
    env["SOURCE_DATE_EPOCH"] = epoch_text
    target = command(["gcc", "-dumpmachine"], env)
    compiler = command(["gcc", "--version"], env).splitlines()[0]
    dependencies = {module: command(["pkg-config", "--modversion", module], env) for module in MODULES}
    tooling = {name: command([name, "--version"], env).splitlines()[0]
               for name in ("python3", "git", "make", "readelf", "pkg-config")}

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
            output = os.path.relpath(build, source / path)
            subprocess.run(["make", "-C", path, "CC=gcc", f"OUTPUT={output}", *targets],
                           cwd=source, env=env, check=True)
        abi = {name: elf_dependencies(build / name) for name in BINARIES}
        receipt = {"source_revision": revision, "source_tree": source_tree, "source_date_epoch": epoch, "compiler": compiler,
                   "compiler_target": target, "pkg_config_versions": dependencies, "build_tools": tooling,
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
