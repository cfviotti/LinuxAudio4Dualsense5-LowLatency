"""Declared package identity and the bytes of an owned running process."""

from hashlib import sha256
import json
from pathlib import Path
import re


def read_manifest(directory):
    try:
        raw = (directory / "MANIFEST.json").read_bytes()
        record = json.loads(raw)
    except (OSError, ValueError):
        return {}, None
    return (record, sha256(raw).hexdigest()) if isinstance(record, dict) else ({}, None)


def declared_sender(manifest, binary):
    revision = manifest.get("source_revision")
    hashes = manifest.get("sha256")
    digest = hashes.get(f"bin/{binary}") if isinstance(hashes, dict) else None
    return {
        "source_revision": revision if isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{40}", revision) else None,
        "executable_sha256": digest if isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest) else None,
    }


def running_binary(child, binary, manifest, manifest_sha256):
    declared = declared_sender(manifest, binary)
    actual = None
    try:
        # Open the inode that exec loaded. The installed pathname may have
        # been replaced by an update since this process started.
        digest = sha256()
        with Path(f"/proc/{child.pid}/exe").open("rb") as executable:
            for block in iter(lambda: executable.read(64 * 1024), b""):
                digest.update(block)
        actual = digest.hexdigest()
    except OSError:
        pass
    expected = declared["executable_sha256"]
    return {
        "binary": binary,
        "executable_sha256": actual,
        "package": declared | {"manifest_sha256": manifest_sha256},
        "package_digest_match": (actual == expected) if actual is not None and expected is not None else None,
    }
