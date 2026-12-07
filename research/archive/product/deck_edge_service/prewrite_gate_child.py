#!/usr/bin/env python3
"""Inert inherited-FD exec barrier for an uninstalled Neo launch candidate.

This process never opens or writes a HID device. The only path to the target
exec is a one-byte grant on an inherited private pipe. A future supervisor
must hold that pipe until selected-generation and cgroup ownership are proved.
"""
from __future__ import annotations

import os
import stat
import sys


def main() -> int:
    env = os.environ.copy()
    try:
        gate = int(env.pop("EDGE_PREWRITE_GATE_FD"))
        hid = int(env["EDGE_OPENED_HID_FD"])
        lease = int(env["EDGE_WRITER_LEASE_FD"])
        control = int(env["EDGE_CONTROL_FD"])
        if (len(sys.argv) < 2 or not os.path.isabs(sys.argv[1])
                or len({gate, hid, lease, control}) != 4
                or min(gate, hid, lease, control) <= 2
                or not stat.S_ISFIFO(os.fstat(gate).st_mode)
                or not stat.S_ISREG(os.fstat(lease).st_mode)):
            return 90
        # fstat only. No pathname reopen and no HID output before the grant.
        os.fstat(hid)
        os.fstat(control)
        if os.read(gate, 1) != b"G":
            return 91
        os.close(gate)
        os.execve(sys.argv[1], sys.argv[1:], env)
    except (OSError, ValueError, KeyError):
        return 92
    return 93


if __name__ == "__main__":
    raise SystemExit(main())
