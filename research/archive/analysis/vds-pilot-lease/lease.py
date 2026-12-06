"""Cooperative V0 writer lease for an eventual vDS supervisor.

This file does not stop/start services, touch controllers, change Bluetooth,
or launch vDS. The caller must stop the pilot before acquisition and retain
the lease until the vDS writer and Bluetooth handoff are fully cleaned up.
"""
from __future__ import annotations
import fcntl
import os
from pathlib import Path
import stat

LOCK_NAME = "dualsense-edge-audio-v0.lock"
LATCH_NAME = "dualsense-edge-audio-v0-recovery-required"


class LeaseUnavailable(RuntimeError):
    pass


class PilotLease:
    def __init__(self, runtime: Path):
        self.runtime = Path(runtime)
        self.lock = self.runtime / LOCK_NAME
        self.latch = self.runtime / LATCH_NAME
        self.fd: int | None = None

    def _verify_runtime(self) -> None:
        current = self.runtime.lstat()
        if not stat.S_ISDIR(current.st_mode) or current.st_uid != os.getuid() or current.st_mode & 0o077:
            raise LeaseUnavailable("runtime directory is not a private owned directory")

    def verify(self) -> None:
        if self.fd is None:
            raise LeaseUnavailable("lease is not held")
        try:
            self._verify_runtime()
            opened, named = os.fstat(self.fd), self.lock.lstat()
        except OSError as exc:
            raise LeaseUnavailable("pilot lock or runtime disappeared") from exc
        if (not stat.S_ISREG(opened.st_mode) or not stat.S_ISREG(named.st_mode)
                or opened.st_uid != os.getuid() or opened.st_nlink != 1
                or (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino)):
            raise LeaseUnavailable("pilot lock identity changed")
        try:
            self.latch.lstat()
        except FileNotFoundError:
            return
        raise LeaseUnavailable("pilot recovery latch requires inspection")

    def acquire(self) -> None:
        if self.fd is not None:
            raise LeaseUnavailable("lease already held")
        self._verify_runtime()
        fd = None
        try:
            fd = os.open(self.lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            opened = os.fstat(fd)
            if not stat.S_ISREG(opened.st_mode) or opened.st_uid != os.getuid() or opened.st_nlink != 1:
                raise LeaseUnavailable("pilot lock is not an owned regular file")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.fd = fd
            self.verify()
        except (OSError, LeaseUnavailable) as exc:
            self.fd = None
            if fd is not None:
                os.close(fd)
            raise LeaseUnavailable("pilot lease could not be safely acquired") from exc

    def close(self) -> None:
        if self.fd is not None:
            fd, self.fd = self.fd, None
            os.close(fd)

    def __enter__(self) -> "PilotLease":
        self.acquire()
        return self

    def __exit__(self, *_args) -> None:
        self.close()
