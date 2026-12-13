"""Install a built DualSense Edge LowLatency package for the current user."""

import argparse
import ast
import errno
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile


NAME = "dualsense-edge-lowlatency"
UNIT = NAME + ".service"
LAUNCHER = NAME + ".desktop"
PANEL_ADDRESS = ("127.0.0.1", 43131)
PANEL_URL = f"http://{PANEL_ADDRESS[0]}:{PANEL_ADDRESS[1]}/"
SERVICE_PYTHON = "/usr/bin/python3"
UPSTREAM_UNIT = "ds5-membrane-sink.service"
ROOT = Path.home() / ".local/share" / NAME
ACTIVATION = ROOT / "pending-activation.json"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
UNIT_PATH = CONFIG / "systemd/user" / UNIT
PROFILE_PATH = CONFIG / NAME / "profile.json"
HERE = Path(__file__).resolve().parent
PLAYBACK_LIBS = ("libpipewire-0.3.so.0", "libopus.so.0", "libz.so.1")
PLAYBACK_BINARIES = ("sender-bin", "sender-adjustable", "sender-optional")
HARNESS_LIBS = ("libsamplerate.so.0", "libfftw3.so.3")
GLIBC_SYMBOL = re.compile(r"GLIBC_\d+(?:\.\d+)+")
LIBRARY_NAME = re.compile(r"[a-zA-Z0-9_+.-]+\.so(?:\.[a-zA-Z0-9_.-]+)?")
ENABLEMENT = {"enabled", "enabled-runtime", "disabled"}
STOPPED = {"inactive", "failed"}
PLAYBACK_OPTIONS = """Choose a playback profile on install:
  fe29 (fresh-install default)   No sudo, 9.88 ms p90 over wired in one clean run. Repeat ended early.
  fe24-scan-hold                 One-time sudo, 4.75–4.88 ms p90 in two clean runs.
                                 May delay other incoming Classic Bluetooth connections.
  fe24-normal                    No sudo, 5.62 ms p90. The test flagged suspected cuts.
Updates and reinstalls keep existing settings unless you choose --profile with install."""


def systemctl(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check, timeout=110)


def check_links():
    if ROOT.is_symlink():
        raise RuntimeError("The install directory must be local to this account.")
    versions = ROOT / "versions"
    if versions.is_symlink():
        raise RuntimeError("The versions directory is a symlink.")
    versions = versions.resolve()
    for name in ("current", "previous"):
        entry = ROOT / name
        if entry.exists() or entry.is_symlink():
            if not entry.is_symlink() or entry.resolve().parent != versions:
                raise RuntimeError(f"Unexpected {name} install link.")


def current_unit():
    if UNIT_PATH.is_symlink() or (UNIT_PATH.exists() and not UNIT_PATH.is_file()):
        raise RuntimeError("A different user unit already uses this service name.")
    return UNIT_PATH.read_bytes() if UNIT_PATH.exists() else None


def check_ownership():
    check_links()
    content = current_unit()
    if content is not None:
        candidates = (installed("current"), installed("previous"))
        for target in candidates:
            try:
                if target is not None and unit_for(target) == content:
                    break
            except (OSError, ValueError):
                continue
        else:
            raise RuntimeError("The existing user unit does not match an installed LowLatency package.")
    state = resolved_unit()
    if content is None and state is not None and (state["ActiveState"] not in STOPPED or state["Job"]):
        raise RuntimeError("The LowLatency service is running or has a scheduled job without its installed unit file.")
    if content is not None and state is not None:
        verify_launch(content)
    return content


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


def read_unit(directory):
    unit = directory / UNIT
    if unit.exists():
        return unit.read_bytes()
    # Preview packages stored their unit as a literal in the verified installer.
    try:
        source = ast.parse((directory / "install.py").read_bytes())
    except SyntaxError as error:
        raise ValueError("The preview package does not contain a usable service unit.") from error
    for node in source.body:
        if (isinstance(node, ast.Assign) and any(
                isinstance(name, ast.Name) and name.id == "UNIT_TEXT" for name in node.targets)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            return node.value.value.encode("utf-8")
    raise ValueError("The package does not contain a service unit.")


def unit_for(target):
    if not re.fullmatch(r"[0-9a-f]{64}", target.name) or manifest(target) != target.name:
        raise ValueError("The installed package does not match its manifest.")
    return read_unit(target)


def set_unit(content):
    if content is None:
        UNIT_PATH.unlink(missing_ok=True)
        return
    UNIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=UNIT_PATH.parent) as folder:
        pending = Path(folder) / UNIT
        pending.write_bytes(content)
        pending.chmod(0o644)
        pending.replace(UNIT_PATH)


def manifest(directory, *, allow_missing=False):
    if directory.is_symlink() or (directory / "MANIFEST.json").is_symlink():
        raise ValueError("Use an ordinary extracted package directory and manifest.")
    raw = (directory / "MANIFEST.json").read_bytes()
    record = json.loads(raw)
    files = record.get("sha256") if isinstance(record, dict) else None
    if not isinstance(files, dict) or not files:
        raise ValueError("The package needs a file manifest.")
    actual = set()
    for path in directory.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("Package entries must be ordinary files or directories.")
        if path.is_file() and path != directory / "MANIFEST.json":
            actual.add(path.relative_to(directory).as_posix())
    if not actual <= files.keys() or (not allow_missing and actual != files.keys()):
        raise ValueError("Package contents do not match the manifest.")
    for relative in actual:
        file = directory / relative
        if not file.resolve().is_relative_to(directory.resolve()):
            raise ValueError("Package files must use ordinary local paths.")
        if sha256(file.read_bytes()).hexdigest() != files[relative]:
            raise ValueError(f"Checksum mismatch for {relative}.")
    return sha256(raw).hexdigest()


def probe(args, *, env=None):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=5, check=True, env=env).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def upstream_conflict():
    output = probe(["systemctl", "--user", "show", "--all",
                    "--property=LoadState,ActiveState,UnitFileState,Job", UPSTREAM_UNIT])
    state = dict(line.split("=", 1) for line in (output or "").splitlines() if "=" in line)
    load, active, enabled = (state.get(key) for key in ("LoadState", "ActiveState", "UnitFileState"))
    if state.get("Job"):
        return "has a queued or running job"
    if active in {"active", "activating", "reloading", "deactivating", "refreshing"}:
        return "is running or changing state"
    if enabled in {"enabled", "enabled-runtime"}:
        return "is still enabled for automatic start"
    known_stopped = ((load == "not-found" and enabled == "")
                     or (load == "masked" and enabled in {"masked", "masked-runtime"})
                     or (load == "loaded" and enabled in {"disabled", "static", "indirect", "linked", "linked-runtime"}))
    if active in STOPPED and known_stopped and state.get("Job") == "":
        return None
    return "could not be verified as absent or stopped and disabled"


def check_upstream_inactive():
    if conflict := upstream_conflict():
        raise RuntimeError(f"The upstream Bluetooth service ({UPSTREAM_UNIT}) {conflict}. "
                           "Switch between senders using the existing-install section in docs/INSTALL.md.")


def check_panel_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as port:
        port.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            port.bind(PANEL_ADDRESS)
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                raise RuntimeError(
                    f"Another program uses the panel address {PANEL_URL}. Close it and retry."
                ) from error
            raise RuntimeError(f"Could not reserve the local panel address {PANEL_URL}. {error.strerror}.") from error


def service_environment():
    # The native sender removes loader overrides. Check the same libraries
    # without relying on paths or preload libraries from the calling shell.
    return {key: value for key, value in os.environ.items() if not key.startswith("LD_")}


def service_runtime(names):
    reader = '''
import ctypes
import json
import os
import sys

missing = []
for soname in sys.argv[1:]:
    try:
        ctypes.CDLL(soname)
    except OSError:
        missing.append(soname)
print(json.dumps([list(sys.version_info[:2]), os.confstr("CS_GNU_LIBC_VERSION") or "", missing]))
'''
    reply = probe([SERVICE_PYTHON, "-I", "-B", "-c", reader, *names], env=service_environment())
    try:
        python, runtime, missing = json.loads(reply or "null")
    except (TypeError, ValueError) as error:
        raise RuntimeError(f"Could not check the SteamOS service interpreter at {SERVICE_PYTHON}.") from error
    if not (isinstance(python, list) and len(python) == 2 and all(type(part) is int for part in python)
            and isinstance(runtime, str) and isinstance(missing, list)
            and all(isinstance(name, str) and name in names for name in missing)):
        raise RuntimeError(f"The SteamOS service interpreter at {SERVICE_PYTHON} returned an invalid readiness report.")
    if python < [3, 10]:
        raise RuntimeError(f"The audio service needs Python 3.10 or later at {SERVICE_PYTHON}.")
    return runtime, missing


def dependency_receipt(directory):
    path = directory / "BUILD.json"
    if not path.is_file():
        return None
    try:
        receipt = json.loads(path.read_bytes())["elf_dependencies"]
        if isinstance(receipt, dict):
            return receipt
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("The package has an invalid ELF dependency receipt.") from error
    raise ValueError("The package has an invalid ELF dependency receipt.")


def runtime_requirements(receipt, binaries, fallback=()):
    if receipt is None:
        return (), fallback
    versions = set()
    libraries = set()
    for name in binaries:
        record = receipt.get(name)
        glibc = record.get("glibc_versions") if isinstance(record, dict) else None
        needed = record.get("libraries") if isinstance(record, dict) else None
        if (not isinstance(glibc, list) or not glibc
                or not all(isinstance(value, str) and GLIBC_SYMBOL.fullmatch(value) for value in glibc)
                or not isinstance(needed, list) or not needed
                or not all(isinstance(value, str) and LIBRARY_NAME.fullmatch(value) for value in needed)):
            raise ValueError(f"The package has invalid ELF dependencies for {name}.")
        versions.update(tuple(map(int, value.removeprefix("GLIBC_").split("."))) for value in glibc)
        libraries.update(needed)
    return max(versions), sorted(libraries)


def check_saved_profile(directory):
    profile = CONFIG / NAME / "profile.json"
    if not os.path.lexists(profile):
        return
    # Use the candidate's profile parser, including the first preview's format.
    reader = '''
import json
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
import settings

document = json.loads(Path(sys.argv[2]).read_bytes())
normalizer = getattr(settings, "normalize_profile", None)
if normalizer is not None:
    normalizer(document)
elif isinstance(document, dict) and document.get("schema") == settings.SCHEMA:
    settings.validate(document.get("settings"))
else:
    raise ValueError("Saved profile format does not match the preview.")
print("profile-ready")
'''
    launch = [SERVICE_PYTHON, "-I", "-B", "-c", reader, str(directory / "edge_audio"), str(profile)]
    if probe(launch, env=service_environment()) != "profile-ready":
        raise RuntimeError("This version could not read the saved profile. See Saved profile recovery in docs/INSTALL.md.")


def check_playback_binaries(directory):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("This package needs x86-64 Linux.")
    for name in PLAYBACK_BINARIES:
        sender = directory / "bin" / name
        # Preview packages shipped before the optional sender was added.
        if name == "sender-optional" and not sender.exists() and not (directory / "BUILD.json").is_file():
            continue
        if not sender.is_file() or not os.access(sender, os.X_OK):
            raise ValueError(f"{name} is missing or cannot be executed in {directory}.")
        with sender.open("rb") as binary:
            header = binary.read(20)
        if (not header.startswith(b"\x7fELF\x02\x01\x01") or header[18:20] != b"\x3e\x00"
                or header[16:18] not in (b"\x02\x00", b"\x03\x00")):
            raise ValueError(f"{name} needs to be an x86-64 Linux executable.")


def preflight(directory, *, report=False):
    key = manifest(directory)
    read_unit(directory)
    check_playback_binaries(directory)
    receipt = dependency_receipt(directory)
    minimum, playback_libs = runtime_requirements(receipt, PLAYBACK_BINARIES, PLAYBACK_LIBS)
    runtime, playback_missing = service_runtime(playback_libs)
    check_saved_profile(directory)
    version = re.fullmatch(r"glibc (\d+(?:\.\d+)+)", runtime)
    host_version = tuple(map(int, version[1].split("."))) if version else ()
    if minimum and host_version < minimum:
        raise RuntimeError(f"This build needs glibc {'.'.join(map(str, minimum))}; detected {runtime or 'unavailable'}.")
    missing = [name for name in ("systemctl", "busctl", "pactl") if not shutil.which(name)]
    missing.extend(playback_missing)
    if missing:
        raise RuntimeError("Missing playback dependencies: " + ", ".join(missing))
    if probe(["systemctl", "--user", "show", "-p", "Version", "--value"]) is None:
        raise RuntimeError("Open the installer in your regular SteamOS session so its user services are reachable.")
    manager = probe(["busctl", "--user", "--json=short", "get-property", "org.freedesktop.systemd1",
                     "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager", "Version"])
    try:
        reply = json.loads(manager or "null")
        manager_ready = (isinstance(reply, dict) and reply.get("type") == "s"
                         and isinstance(reply.get("data"), str) and bool(reply["data"]))
    except ValueError:
        manager_ready = False
    if not manager_ready:
        raise RuntimeError("SteamOS could not reach the user service manager on D-Bus. Open a terminal in your Deck session.")
    if probe(["pactl", "info"]) is None:
        raise RuntimeError("The session sound server is unavailable. Check SteamOS audio and retry.")
    output_status = probe(["pactl", "-f", "json", "list", "sinks"])
    try:
        readable = isinstance(json.loads(output_status or "null"), list)
    except ValueError:
        readable = False
    if not readable:
        raise RuntimeError("The SteamOS session could not report output details through pactl. Retry after audio is ready.")
    check_upstream_inactive()
    unit = resolved_unit()
    if unit is None or (unit["ActiveState"] in STOPPED and not unit["Job"]):
        check_panel_port()
    if report:
        print("Package checksums, x86-64 senders, user service manager and audio dependencies are ready.")
        print(f"Host C library: {runtime or 'unavailable'}. Playback requirement: "
              + (".".join(map(str, minimum)) if minimum else "unrecorded") + ".")
        lab = [name for name in ("/usr/bin/ssh", "pw-dump", "pw-top", "pw-link") if not shutil.which(name)]
        try:
            probe_minimum, probe_libs = runtime_requirements(receipt, ("continuous-probe",))
        except ValueError:
            lab.append("valid continuous-probe dependency receipt")
            probe_minimum, probe_libs = (), ()
        if probe_minimum and host_version < probe_minimum:
            lab.append("glibc " + ".".join(map(str, probe_minimum)) + " for continuous-probe")
        _, recorder_missing = service_runtime(sorted(set(HARNESS_LIBS) | set(probe_libs)))
        lab.extend(recorder_missing)
        if not os.access(directory / "bin/continuous-probe", os.X_OK):
            lab.append("executable continuous-probe")
        print("Optional recorder tools missing: " + ", ".join(lab) + "." if lab
              else "Optional local recorder tools found. The Windows recorder has its own setup.")
    return key


def stage(key):
    versions = ROOT / "versions"
    if versions.is_symlink():
        raise RuntimeError("The versions directory is a symlink.")
    versions.mkdir(exist_ok=True)
    target = versions.resolve() / key
    if target.exists():
        if manifest(target) != key:
            raise RuntimeError("The installed version does not match its manifest.")
        check_playback_binaries(target)
        return target
    with tempfile.TemporaryDirectory(dir=versions) as folder:
        pending = Path(folder) / "files"
        shutil.copytree(HERE, pending)
        if manifest(pending) != key:
            raise RuntimeError("The staged version does not match the package.")
        check_playback_binaries(pending)
        pending.rename(target)
    return target


def service_fields():
    result = probe([
        "systemctl", "--user", "show", "--all",
        "--property=Id,LoadState,FragmentPath,UnitFileState,ActiveState,Job", UNIT,
    ])
    fields = dict(line.split("=", 1) for line in (result or "").splitlines() if "=" in line)
    if not {"Id", "LoadState", "FragmentPath", "UnitFileState", "ActiveState", "Job"} <= fields.keys():
        raise RuntimeError("The SteamOS user service manager could not report the LowLatency service state.")
    return fields


def resolved_unit(*, required=False):
    fields = service_fields()
    load, fragment, active = fields["LoadState"], fields["FragmentPath"], fields["ActiveState"]
    # Systemd can retain a failed runtime record after its unit file is removed.
    if (fields["Id"] == UNIT and load == "not-found" and not fragment
            and not fields["UnitFileState"] and active in STOPPED and not fields["Job"]):
        if required:
            raise RuntimeError("Systemd did not load the installed LowLatency service.")
        return None
    if (load != "loaded" or fields["Id"] != UNIT or not fragment
            or Path(fragment).resolve() != UNIT_PATH.resolve()):
        raise RuntimeError("Systemd resolves the LowLatency service name to a different, masked or invalid unit.")
    return fields


def verify_launch(unit):
    """Verify the effective launch command, including systemd drop-ins."""
    bus = ["busctl", "--user", "--json=short"]
    service = "org.freedesktop.systemd1"
    args = [SERVICE_PYTHON, "-B", str(ROOT / "current/edge_audio/service.py")]
    # Early preview units had no Type directive and used systemd's simple default.
    declared_types = [line for line in unit.splitlines() if line.startswith(b"Type=")]
    if declared_types not in ([], [b"Type=notify"]):
        raise RuntimeError("The installed LowLatency unit declares an unsupported service type.")
    expected_type = "notify" if declared_types else "simple"
    try:
        reply = probe([*bus, "call", service, "/org/freedesktop/systemd1",
                       service + ".Manager", "LoadUnit", "s", UNIT])
        path = json.loads(reply or "null")
        if path["type"] != "o" or not isinstance(path["data"], list) or len(path["data"]) != 1:
            raise ValueError("Missing unit object path.")
        object_path = path["data"][0]
        if not isinstance(object_path, str) or not object_path.startswith("/org/freedesktop/systemd1/unit/"):
            raise ValueError("Unexpected unit object path.")
        properties = probe([*bus, "get-property", service, object_path, service + ".Service", "Type", "ExecStartEx"])
        unit_type, start = [json.loads(line) for line in (properties or "").splitlines()]
        if unit_type["type"] != "s" or start["type"] != "a(sasasttttuii)" or not isinstance(start["data"], list):
            raise ValueError("Unexpected launch property types.")
    except (ValueError, TypeError, KeyError, IndexError) as error:
        raise RuntimeError("Systemd did not report the effective LowLatency launch settings.") from error
    commands = start["data"]
    if (unit_type.get("data") != expected_type or len(commands) != 1 or not isinstance(commands[0], list)
            or len(commands[0]) != 10 or commands[0][:3] != [args[0], args, []]):
        raise RuntimeError("A systemd override changes how LowLatency starts. Review its service configuration before retrying.")


def unit_state():
    state = resolved_unit(required=True)
    if state["Job"]:
        raise RuntimeError("Systemd is still changing the LowLatency service. Retry after its current job finishes.")
    enabled, active = state["UnitFileState"], state["ActiveState"]
    running = {"active", "activating", "reloading"}
    if enabled not in ENABLEMENT or active not in STOPPED | running:
        raise RuntimeError("The existing service's enablement or runtime state could not be saved.")
    return enabled, active in running


def read_profile():
    if PROFILE_PATH.is_symlink() or PROFILE_PATH.parent.is_symlink():
        raise RuntimeError("The playback profile must be a local configuration file.")
    if not PROFILE_PATH.exists():
        return None
    if not PROFILE_PATH.is_file():
        raise RuntimeError("The playback profile is not a regular file.")
    return PROFILE_PATH.read_text(encoding="utf-8")


def write_config(path, contents):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        pending = Path(folder) / path.name
        pending.write_text(contents, encoding="utf-8")
        pending.chmod(0o600)
        pending.replace(path)


def prepare_profile(target, choice):
    # Import the schema and the existing privileged helper check from the verified package.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(target / "edge_audio"))
    from settings import INSTALL_PROFILES, SCHEMA, validate

    recipe, hold = INSTALL_PROFILES[choice]
    if hold:
        from radio import helper

        def authorized():
            try:
                result = subprocess.run(helper("verify"), capture_output=True, text=True, timeout=5)
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                return False
            return result.returncode == 0 and result.stdout.strip() == "Edge scan access ready"

        if not authorized():
            subprocess.run(["/usr/bin/bash", str(target / "radio/install_scan_hold_access.sh"), "--install"], check=True)
            if not authorized():
                raise RuntimeError("The Classic page scan helper could not be verified. Choose fe29 for setup without sudo.")
    return json.dumps({"schema": SCHEMA, "settings": validate(recipe), "classic_scan_hold": hold}) + "\n"


def restore_activation(before, current, rollback, enabled, active, profile):
    state = resolved_unit()
    if UNIT_PATH.is_file():
        if state is None:
            # The installer may have stopped before the first daemon reload.
            systemctl("daemon-reload")
            state = resolved_unit()
        if state is not None:
            if state["ActiveState"] not in STOPPED or state["Job"]:
                verify_launch(UNIT_PATH.read_bytes())
                systemctl("stop", UNIT)
            if state["UnitFileState"] != "disabled":
                systemctl("disable", *(["--runtime"] if state["UnitFileState"] == "enabled-runtime" else []), UNIT)
    elif state is not None and (state["ActiveState"] not in STOPPED or state["Job"]):
        raise RuntimeError("The LowLatency service is running or has a scheduled job without its installed unit file.")
    if profile is not None:
        saved = read_profile()
        if saved == profile["after"]:
            if profile["before"] is None:
                PROFILE_PATH.unlink()
            else:
                write_config(PROFILE_PATH, profile["before"])
        elif saved != profile["before"]:
            raise RuntimeError("The playback profile changed outside the installer during activation.")
    set_link("current", current)
    set_link("previous", rollback)
    set_unit(before)
    systemctl("daemon-reload")
    restored = resolved_unit(required=before is not None)
    if before is None and restored is not None:
        raise RuntimeError("Systemd still resolves the service after first-install recovery.")
    if before is not None and (enabled != "disabled" or active):
        verify_launch(before)
        # Rollback can follow an upstream activation race. Leave the
        # journal pending instead of restoring a second sender at login.
        check_upstream_inactive()
    enable_scope = ("--runtime",) if enabled == "enabled-runtime" else ()
    if enabled != "disabled":
        systemctl("enable", *enable_scope, UNIT)
    if active:
        resolved_unit(required=True)
        verify_launch(before)
        try:
            check_upstream_inactive()
        except RuntimeError:
            if enabled != "disabled":
                systemctl("disable", *enable_scope, UNIT)
            raise
        systemctl("start", UNIT)
    if before is not None and unit_state() != (enabled, active):
        raise RuntimeError("The prior service state did not return.")


def save_activation(target, current, previous, before, enabled, active):
    # Every version ID refers to a staged, checksummed package under versions/.
    # Keep the prior unit's identity so recovery never writes arbitrary unit text.
    record = {
        "target": target.name,
        "current": current.name if current is not None else None,
        "previous": previous.name if previous is not None else None,
        "unit": sha256(before).hexdigest() if before is not None else None,
        "enabled": enabled,
        "active": active,
    }
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=ROOT) as pending:
        json.dump(record, pending)
        pending.flush()
        # Link the complete record in one operation. Refuse to replace an existing journal.
        os.link(pending.name, ACTIVATION)


def recover_activation():
    check_links()
    if ACTIVATION.is_symlink() or not ACTIVATION.is_file():
        raise RuntimeError("The pending activation record is not a regular file.")
    record = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    required = {"target", "current", "previous", "unit", "enabled", "active"}
    if (not isinstance(record, dict) or not required <= record.keys() <= required | {"profile"}
            or type(record["active"]) is not bool
            or not isinstance(record["enabled"], str) or record["enabled"] not in ENABLEMENT
            or record["target"] is None):
        raise ValueError("The pending activation record is invalid.")
    for field in ("target", "current", "previous", "unit"):
        value = record[field]
        if value is not None and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)):
            raise ValueError("The pending activation record contains an invalid identifier.")
    profile = record.get("profile")
    if "profile" in record and (not isinstance(profile, dict) or profile.keys() != {"before", "after"}
                                or not isinstance(profile["after"], str)
                                or profile["before"] is not None and not isinstance(profile["before"], str)):
        raise ValueError("The pending playback profile record is invalid.")
    versions = (ROOT / "versions").resolve()
    target = versions / record["target"]
    current = versions / record["current"] if record["current"] is not None else None
    previous = versions / record["previous"] if record["previous"] is not None else None
    before = None
    if record["unit"] is not None:
        for version in (current, previous):
            if version is None:
                continue
            try:
                unit = unit_for(version)
            except (OSError, ValueError):
                continue
            if sha256(unit).hexdigest() == record["unit"]:
                before = unit
                break
        else:
            raise RuntimeError("The previous service file could not be recovered from an installed package.")
    if before is None and (record["enabled"] != "disabled" or record["active"]):
        raise ValueError("The pending activation record requires a missing prior service file.")
    present = current_unit()
    # The prior unit can establish ownership even if the staged target became unreadable.
    if (installed("current") not in (current, target)
            or installed("previous") not in (current, previous)
            or (present not in (None, before) and present != unit_for(target))):
        raise RuntimeError("Installed files have changed since activation started. Check the service and install links before recovering.")
    restore_activation(before, current, previous, record["enabled"], record["active"], profile)
    ACTIVATION.unlink()


def activate(target, profile=None):
    desired = unit_for(target)
    # Package staging can outlast the checks at the start of the command.
    before = check_ownership()
    previous = installed("current")
    former_rollback = installed("previous")
    enabled, active = unit_state() if before is not None else ("disabled", False)
    check_upstream_inactive()
    if not active:
        check_panel_port()
    save_activation(target, previous, former_rollback, before, enabled, active)
    try:
        if before is not None and (profile is not None or target != previous or before != desired):
            systemctl("stop", UNIT)
        if profile is not None:
            record = json.loads(ACTIVATION.read_text(encoding="utf-8"))
            record["profile"] = {"before": read_profile(), "after": profile}
            write_config(ACTIVATION, json.dumps(record))
            write_config(PROFILE_PATH, profile)
        if target != previous or before != desired:
            # Preserve a usable rollback target before changing what systemd starts.
            set_link("previous", previous)
            set_link("current", target)
            if before != desired:
                set_unit(desired)
            systemctl("daemon-reload")
        resolved_unit(required=True)
        verify_launch(desired)
        systemctl("enable", UNIT)
        resolved_unit(required=True)
        verify_launch(desired)
        check_upstream_inactive()
        systemctl("start", UNIT)
        state = resolved_unit(required=True)
        if state["UnitFileState"] != "enabled" or state["ActiveState"] != "active":
            raise RuntimeError("Systemd did not confirm the LowLatency service is enabled and running.")
        verify_launch(desired)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt) as activation_error:
        try:
            recover_activation()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as recovery_error:
            failure = str(activation_error) or "interrupted"
            reason = str(recovery_error)
            detail = f"Activation failed ({failure}). " if failure != reason else "Activation failed. "
            raise RuntimeError(
                f"{detail}Recovery is pending. {reason} Run python3 -B install.py recover to retry."
            ) from recovery_error
        print("Restored the LowLatency state from before activation.", file=sys.stderr)
        raise
    ACTIVATION.unlink()


def packaged_launcher(target):
    if target is None or not os.path.lexists(target / LAUNCHER):
        return None
    if manifest(target) != target.name:
        raise ValueError("The launcher package does not match its manifest.")
    return (target / LAUNCHER).read_bytes()


def owned_launcher(destination):
    if destination.is_symlink() or not destination.is_file():
        return False
    versions = ROOT / "versions"
    if not versions.is_dir():
        return False
    size = destination.stat().st_size
    for version in versions.iterdir():
        if not re.fullmatch(r"[0-9a-f]{64}", version.name) or version.is_symlink() or not version.is_dir():
            continue
        candidate = version / LAUNCHER
        try:
            if (candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size != size
                    or candidate.read_bytes() != destination.read_bytes()):
                continue
            if manifest(version) == version.name:
                return True
        except (OSError, ValueError):
            # A half-removed or damaged version cannot establish ownership.
            continue
    return False


def desktop_launcher(*, remove=False):
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if not base.is_absolute():
        base = Path.home() / ".local/share"
    destination = base / "applications" / LAUNCHER
    try:
        source = None if remove else packaged_launcher(installed("current"))
        exists = os.path.lexists(destination)
        if exists:
            if not owned_launcher(destination):
                print("Kept the existing Desktop Mode launcher with that name.")
                return
            if source is None:
                destination.unlink()
                return
            if destination.read_bytes() == source:
                return
        if source is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
                pending = Path(folder) / LAUNCHER
                pending.write_bytes(source)
                pending.chmod(0o644)
                if exists:
                    pending.replace(destination)
                else:
                    os.link(pending, destination)
    except (OSError, ValueError):
        if remove:
            print("Could not remove the Desktop Mode launcher.")
        else:
            print(f"Could not add the Desktop Mode launcher. Open {PANEL_URL} on the Deck.")


def uninstall():
    reload_needed = UNIT_PATH.exists() or installed("current") is not None or installed("previous") is not None
    if UNIT_PATH.exists():
        state = resolved_unit()
        if state is None:
            systemctl("daemon-reload")
            state = resolved_unit()
        if state is not None:
            verify_launch(UNIT_PATH.read_bytes())
            if state["ActiveState"] not in STOPPED or state["Job"]:
                systemctl("stop", UNIT)
            if state["UnitFileState"] != "disabled":
                systemctl("disable", UNIT)
        UNIT_PATH.unlink()
    if reload_needed:
        systemctl("daemon-reload")
    desktop_launcher(remove=True)
    set_link("current", None)
    set_link("previous", None)
    versions = ROOT / "versions"
    if versions.is_dir() and not versions.is_symlink():
        for item in versions.iterdir():
            if not re.fullmatch(r"[0-9a-f]{64}", item.name) or item.is_symlink() or not item.is_dir():
                continue
            if not any(item.iterdir()):
                item.rmdir()
                continue
            try:
                owned = manifest(item, allow_missing=True) == item.name
            except (OSError, ValueError, AttributeError):
                owned = False
            if not owned:
                continue
            # Keep the manifest until the payload is gone. A retry can verify
            # every remaining file even if an earlier uninstall removed some.
            receipt = item / "MANIFEST.json"
            for child in item.iterdir():
                if child == receipt:
                    continue
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            receipt.unlink()
            item.rmdir()


def report_status():
    pending = os.path.lexists(ACTIVATION)
    if pending:
        print("Activation recovery is pending. Run python3 -B install.py recover.", flush=True)
    state = service_fields()
    active, load = state["ActiveState"], state["LoadState"]
    load_labels = {"loaded": "Loaded", "not-found": "Absent", "masked": "Masked",
                   "error": "Load error", "bad-setting": "Invalid settings"}
    lifecycle = {"active": "Running", "reloading": "Reloading", "refreshing": "Refreshing",
                 "activating": "Starting", "deactivating": "Stopping", "inactive": "Stopped", "failed": "Failed"}
    startup = {"enabled": "Enabled", "enabled-runtime": "Enabled until reboot", "disabled": "Disabled",
               "masked": "Masked", "masked-runtime": "Masked until reboot"}
    print("LowLatency unit · " + load_labels.get(load, "Unverified"))
    print("Runtime state · " + lifecycle.get(active, "Unverified"))
    if load != "not-found":
        print("Automatic start · " + startup.get(state["UnitFileState"], "Unverified"))
    if state["Job"]:
        print("A systemd job is pending.")
    if active in {"active", "reloading", "refreshing"}:
        return 1 if pending else 0
    return 4 if load == "not-found" and active == "inactive" else 3


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=PLAYBACK_OPTIONS,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["check", "install", "update", "rollback", "recover", "status", "uninstall"])
    parser.add_argument("--profile", choices=("fe29", "fe24-scan-hold", "fe24-normal"),
                        help="choose a playback profile with install")
    args = parser.parse_args()
    if args.profile is not None and args.action != "install":
        parser.error("--profile is available with install only")
    if args.action == "status":
        return report_status()
    if os.geteuid() == 0:
        raise SystemExit("Run as your regular SteamOS user.")
    if sys.version_info < (3, 10):
        raise SystemExit("This package needs Python 3.10 or later.")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime or not Path(runtime).is_dir() or Path(runtime).stat().st_uid != os.getuid():
        raise SystemExit("Run the installer from a terminal in your SteamOS user session.")
    if args.action == "check":
        if os.path.lexists(ACTIVATION):
            raise RuntimeError("If the installer stopped during activation, run install.py recover before checking.")
        check_ownership()
        preflight(HERE, report=True)
        print(PLAYBACK_OPTIONS)
        return 0
    with (Path(runtime) / (NAME + "-installer.lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.lexists(ACTIVATION):
            if args.action != "recover":
                raise RuntimeError("An activation is pending. Run install.py recover first.")
            recover_activation()
            print("Restored the state before the interrupted activation.")
            return 0
        if args.action == "recover":
            print("No activation is pending.")
            return 0
        check_ownership()
        package_id = preflight(HERE) if args.action in ("install", "update") else None
        ROOT.mkdir(parents=True, mode=0o700, exist_ok=True)
        if args.action == "rollback":
            target = installed("previous")
            if not target or preflight(target) != target.name:
                raise SystemExit("No intact previous version is installed.")
            activate(target)
            desktop_launcher()
        elif args.action == "uninstall":
            uninstall()
        else:
            choice = args.profile
            if args.action == "install":
                print(PLAYBACK_OPTIONS, flush=True)
                if choice is None and installed("current") is None and read_profile() is None:
                    choice = "fe29"
            target = stage(package_id)
            profile = None if choice is None else prepare_profile(target, choice)
            activate(target, profile)
            desktop_launcher()
            print(f"Open DualSense Edge Audio in Desktop Mode or visit {PANEL_URL} on the Deck.")
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("LowLatency setup interrupted.", file=sys.stderr)
        raise SystemExit(130) from None
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"LowLatency setup could not finish: {error}") from None
