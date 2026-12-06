"""Install a built DualSense Edge LowLatency package for the current user."""

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


NAME = "dualsense-edge-lowlatency"
UNIT = NAME + ".service"
ROOT = Path.home() / ".local/share" / NAME
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
UNIT_PATH = CONFIG / "systemd/user" / UNIT
HERE = Path(__file__).resolve().parent
UNIT_TEXT = """[Unit]
Description=DualSense Edge LowLatency headphones and settings
After=pipewire.service wireplumber.service
StartLimitIntervalSec=60
StartLimitBurst=5

[Service]
Type=notify
TimeoutStartSec=20
ExecStart=/usr/bin/python3 -B "%h/.local/share/dualsense-edge-lowlatency/current/edge_audio/service.py"
Environment=PYTHONNOUSERSITE=1
UnsetEnvironment=LD_PRELOAD PYTHONPATH
UMask=0077
KillMode=mixed
TimeoutStopSec=90
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
"""


def systemctl(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check, timeout=110)


def check_ownership():
    if UNIT_PATH.is_symlink() or (UNIT_PATH.exists() and UNIT_PATH.read_text() != UNIT_TEXT):
        raise RuntimeError("A different user unit already uses this service name.")
    if ROOT.is_symlink():
        raise RuntimeError("The install directory must be local to this account.")
    for name in ("current", "previous"):
        entry = ROOT / name
        if entry.exists() or entry.is_symlink():
            if not entry.is_symlink() or entry.resolve().parent != ROOT / "versions":
                raise RuntimeError(f"Unexpected {name} install link.")


def set_link(name, target):
    link = ROOT / name
    if target is None:
        link.unlink(missing_ok=True)
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        pending = Path(folder) / name
        pending.symlink_to(target)
        pending.replace(link)


def installed(name):
    link = ROOT / name
    return link.resolve() if link.is_symlink() else None


def manifest(directory):
    raw = (directory / "MANIFEST.json").read_bytes()
    files = json.loads(raw).get("sha256")
    if not isinstance(files, dict) or not files:
        raise ValueError("The package needs a file manifest.")
    actual = {path.relative_to(directory).as_posix() for path in directory.rglob("*")
              if path.is_file() and path != directory / "MANIFEST.json"}
    if actual != files.keys():
        raise ValueError("Package contents do not match the manifest.")
    for relative, digest in files.items():
        file = directory / relative
        if file.is_symlink() or not file.resolve().is_relative_to(directory):
            raise ValueError("Package files must use ordinary local paths.")
        if sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Checksum mismatch for {relative}.")
    return sha256(raw).hexdigest()


def stage():
    key = manifest(HERE)
    versions = ROOT / "versions"
    if versions.is_symlink():
        raise RuntimeError("The versions directory is a symlink.")
    versions.mkdir(exist_ok=True)
    target = versions / key
    if target.exists():
        if manifest(target) != key:
            raise RuntimeError("The installed version does not match its manifest.")
        return target
    with tempfile.TemporaryDirectory(dir=versions) as folder:
        pending = Path(folder) / "files"
        shutil.copytree(HERE, pending)
        if manifest(pending) != key:
            raise RuntimeError("The staged version does not match the package.")
        pending.rename(target)
    return target


def activate(target):
    previous = installed("current")
    former_rollback = installed("previous")
    first_install = not UNIT_PATH.exists()
    if target == previous and not first_install:
        systemctl("enable", "--now", UNIT)
        return
    created_unit = False
    try:
        if first_install:
            UNIT_PATH.parent.mkdir(parents=True, exist_ok=True)
            with UNIT_PATH.open("x") as unit:
                created_unit = True
                unit.write(UNIT_TEXT)
        else:
            systemctl("stop", UNIT)
        # Preserve a usable rollback target before changing what systemd starts.
        set_link("previous", previous)
        set_link("current", target)
        systemctl("daemon-reload")
        systemctl("enable", "--now", UNIT)
    except (OSError, subprocess.SubprocessError, KeyboardInterrupt):
        if first_install and not created_unit:
            raise
        systemctl("stop", UNIT, check=False)
        set_link("current", previous)
        set_link("previous", former_rollback)
        if first_install:
            systemctl("disable", UNIT, check=False)
            UNIT_PATH.unlink(missing_ok=True)
            systemctl("daemon-reload", check=False)
        elif previous:
            systemctl("start", UNIT, check=False)
        raise


def uninstall():
    if UNIT_PATH.exists():
        systemctl("disable", "--now", UNIT)
        UNIT_PATH.unlink()
        systemctl("daemon-reload")
    set_link("current", None)
    set_link("previous", None)
    versions = ROOT / "versions"
    if versions.is_dir() and not versions.is_symlink():
        for item in versions.iterdir():
            if item.is_dir() and not item.is_symlink() and len(item.name) == 64:
                try:
                    owned = manifest(item) == item.name
                except (OSError, ValueError, AttributeError):
                    owned = False
                if owned:
                    shutil.rmtree(item)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "update", "rollback", "status", "uninstall"])
    args = parser.parse_args()
    if args.action == "status":
        return systemctl("status", UNIT, check=False).returncode
    if os.geteuid() == 0:
        raise SystemExit("Run as your regular SteamOS user.")
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    with (runtime / (NAME + "-installer.lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        check_ownership()
        ROOT.mkdir(parents=True, mode=0o700, exist_ok=True)
        if args.action == "rollback":
            target = installed("previous")
            if not target or manifest(target) != target.name:
                raise SystemExit("No intact previous version is installed.")
            activate(target)
        elif args.action == "uninstall":
            uninstall()
        else:
            activate(stage())
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
