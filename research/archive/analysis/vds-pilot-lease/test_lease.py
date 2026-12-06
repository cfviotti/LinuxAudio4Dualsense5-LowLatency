#!/usr/bin/env python3
"""Disposable local tests; never touch the actual pilot lock or services."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lease import LATCH_NAME, LOCK_NAME, LeaseUnavailable, PilotLease


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.root.chmod(0o700)
    def tearDown(self):
        self.tmp.cleanup()

    def test_blocks_other_process_then_releases(self):
        with PilotLease(self.root) as lease:
            lease.verify()
            code = ("import fcntl,sys; f=open(sys.argv[1],'a'); "
                    "fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)")
            result = subprocess.run(['python3', '-I', '-c', code, str(self.root / LOCK_NAME)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertNotEqual(result.returncode, 0)
        with open(self.root / LOCK_NAME, 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_refuses_existing_pilot_style_lock(self):
        with open(self.root / LOCK_NAME, 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(LeaseUnavailable): PilotLease(self.root).acquire()

    def test_refuses_symlink_and_latch(self):
        (self.root / LOCK_NAME).symlink_to(self.root / 'other')
        with self.assertRaises(LeaseUnavailable): PilotLease(self.root).acquire()
        (self.root / LOCK_NAME).unlink()
        (self.root / LATCH_NAME).touch()
        with self.assertRaises(LeaseUnavailable): PilotLease(self.root).acquire()

    def test_detects_replacement_and_new_latch(self):
        with PilotLease(self.root) as lease:
            (self.root / LOCK_NAME).unlink()
            (self.root / LOCK_NAME).touch()
            with self.assertRaises(LeaseUnavailable): lease.verify()
        with PilotLease(self.root) as lease:
            (self.root / LATCH_NAME).touch()
            with self.assertRaises(LeaseUnavailable): lease.verify()

    def test_insecure_runtime_and_missing_lease(self):
        lease = PilotLease(self.root)
        with self.assertRaises(LeaseUnavailable): lease.verify()
        self.root.chmod(0o755)
        with self.assertRaises(LeaseUnavailable): lease.acquire()

if __name__ == '__main__':
    unittest.main()
