"""One-use, no-controller probe of a delegated systemd user-service child cgroup.

Run only through a transient `systemd-run --user -p Delegate=yes` service whose
unit name is supplied as the single argument. It creates one disposable child
cgroup, moves a gate-blocked `sleep` child into it, then stops and removes it.
This is a host capability check, not the Edge audio service launcher.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time


def one_property(unit: str, prop: str) -> str:
    return subprocess.check_output(
        ["systemctl", "--user", "show", unit, f"--property={prop}", "--value"],
        text=True, timeout=2.0,
    ).strip()


def membership(pid: int) -> str:
    lines = Path(f"/proc/{pid}/cgroup").read_text("ascii").splitlines()
    if len(lines) != 1 or not lines[0].startswith("0::/"):
        raise RuntimeError("unified process cgroup unavailable")
    return lines[0][3:]


def empty(path: Path) -> bool:
    return ("populated 0" in (path / "cgroup.events").read_text("ascii").splitlines()
            and not (path / "cgroup.procs").read_text("ascii").strip())


def main(unit: str) -> dict[str, object]:
    if (not unit.startswith("edge-audio-service-probe-")
            or not unit.endswith(".service")
            or not os.environ.get("INVOCATION_ID")):
        raise RuntimeError("explicit transient probe service required")
    own = membership(os.getpid())
    if (one_property(unit, "ActiveState") != "active"
            or one_property(unit, "Delegate") != "yes"
            or one_property(unit, "ControlGroup") != own):
        raise RuntimeError("systemd delegation provenance mismatch")
    root = Path("/sys/fs/cgroup") / own.lstrip("/")
    if root.stat().st_uid != os.geteuid() or not os.access(root, os.W_OK):
        raise RuntimeError("service cgroup is not delegated to this user")
    child = root / "owned-writer-probe"
    if child.exists():
        raise RuntimeError("refuse pre-existing child cgroup")
    child.mkdir(mode=0o700)
    reader, writer = os.pipe()
    process: subprocess.Popen[bytes] | None = None
    moved = False
    gate_opened = False
    child_was_populated = False
    workload_started = False
    try:
        # The child cannot exec its harmless workload until the parent has
        # moved and verified it. The actual Neo writer needs its own reviewed
        # pre-first-HID-write gate; this synthetic pipe is not that contract.
        code = ("import os,sys; fd=int(sys.argv[1]); "
                "b=os.read(fd,1); os.close(fd); "
                "sys.exit(9) if b!=b'G' else os.execv('/usr/bin/sleep',['sleep','30'])")
        process = subprocess.Popen(
            [sys.executable, "-c", code, str(reader)], pass_fds=(reader,),
            start_new_session=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        os.close(reader)
        reader = -1
        if membership(process.pid) != own:
            raise RuntimeError("blocked child did not start in service cgroup")
        (child / "cgroup.procs").write_text(str(process.pid), encoding="ascii")
        moved = membership(process.pid) == own + "/owned-writer-probe"
        child_was_populated = ("populated 1" in
                               (child / "cgroup.events").read_text("ascii").splitlines())
        if not moved or not child_was_populated:
            raise RuntimeError("child cgroup placement not proven")
        os.write(writer, b"G")
        gate_opened = True
        os.close(writer)
        writer = -1
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("blocked child exited before harmless workload")
            if Path(f"/proc/{process.pid}/comm").read_text("ascii").strip() == "sleep":
                workload_started = True
                break
            time.sleep(0.01)
        if not workload_started:
            raise RuntimeError("harmless workload did not start within bound")
        process.terminate()
        try:
            process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2.0)
        if not empty(child):
            raise RuntimeError("child cgroup still populated after stop")
        return {"systemd_delegate": True, "child_moved_before_gate": moved,
                "child_populated": child_was_populated,
                "gate_opened": gate_opened, "workload_started": workload_started,
                "empty_after_stop": True}
    finally:
        for fd in (reader, writer):
            if fd >= 0:
                os.close(fd)
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2.0)
        if child.exists() and empty(child):
            child.rmdir()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("expected transient probe service unit")
    try:
        print(json.dumps(main(sys.argv[1]), sort_keys=True), flush=True)
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        print(json.dumps({"probe_failed": str(error)}), flush=True)
        raise SystemExit(1)
