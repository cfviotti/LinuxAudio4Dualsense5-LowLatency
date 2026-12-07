#!/usr/bin/env python3
"""Deterministic 24 s left-only B stimulus; offline generation and verification.

This extends the previous contiguous active interval from 12 to 20 seconds.
It creates no audio node, controller handle or Windows connection. The 30 s
DirectShow transport remains the limiting bound for this first comparison.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import stat
import struct
import wave

RATE = 48000
SECONDS = 24
GUARD = 2
FRAMES = RATE * SECONDS
PRIVATE = Path.cwd()
PINNED_WAV_SHA256 = "8455bf1d825d15ef8f8de20333a544ed653698d288ed3a3f1ae70d84a4913da4"
PINNED_PCM_SHA256 = "8db11cc2c85c39495fbd1a622c72599e09bf515682f7b11aa178b51467d5ce2c"


def pcm_blocks():
    x = 0x3B6C5E97
    previous = 0.0
    block = bytearray()
    for i in range(FRAMES):
        left = 0
        if GUARD * RATE <= i < (SECONDS - GUARD) * RATE:
            x = (1664525 * x + 1013904223) & 0xFFFFFFFF
            white = (x >> 16) / 32768.0 - 1.0
            previous = .82 * previous + .18 * white
            left = round(13000 * previous)
        block.extend(struct.pack("<hh", left, 0))
        if len(block) >= 192000:
            yield bytes(block)
            block.clear()
    if block:
        yield bytes(block)


def check_destination(path: Path, *, new: bool) -> None:
    if not path.is_absolute() or path.parent != PRIVATE or path.suffix != ".wav":
        raise ValueError("source must be a direct private disk-backed WAV")
    if new and (path.exists() or path.is_symlink()):
        raise FileExistsError("source destination already exists")
    if not new and (path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode)):
        raise ValueError("source is missing, symlinked or not regular")
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if PRIVATE.stat().st_mode & 0o077:
        raise ValueError("private source directory permissions too broad")


def generate(path: Path) -> str:
    check_destination(path, new=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                 getattr(os, "O_NOFOLLOW", 0) | os.O_CLOEXEC, 0o600)
    digest = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as handle, wave.open(handle, "wb") as out:
            out.setnchannels(2)
            out.setsampwidth(2)
            out.setframerate(RATE)
            for block in pcm_blocks():
                out.writeframesraw(block)
                digest.update(block)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return digest.hexdigest()


def verify(path: Path) -> str:
    check_destination(path, new=False)
    if path.stat().st_size > FRAMES * 4 + 4096:
        raise ValueError("source WAV size exceeds bound")
    with wave.open(str(path), "rb") as inp:
        shape = (inp.getnchannels(), inp.getsampwidth(), inp.getframerate(),
                 inp.getnframes(), inp.getcomptype())
        if shape != (2, 2, RATE, FRAMES, "NONE"):
            raise ValueError("source WAV PCM shape differs from fixture")
        digest = hashlib.sha256()
        for expected in pcm_blocks():
            actual = inp.readframes(len(expected) // 4)
            if actual != expected:
                raise ValueError("source PCM differs from deterministic fixture")
            digest.update(actual)
        if inp.readframes(1):
            raise ValueError("source WAV has extra frames")
    return digest.hexdigest()


def verify_fast(path: Path) -> str:
    """Check the exact offline-verified fixture at live process boundaries."""
    check_destination(path, new=False)
    if path.stat().st_size > FRAMES * 4 + 4096:
        raise ValueError("source WAV size exceeds bound")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != PINNED_WAV_SHA256:
        raise ValueError("live source WAV differs from pinned offline fixture")
    return PINNED_PCM_SHA256


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("generate", "verify"))
    parser.add_argument("wav", type=Path)
    args = parser.parse_args()
    digest = generate(args.wav) if args.action == "generate" else verify(args.wav)
    print(f"{'generated' if args.action == 'generate' else 'verified'} source: "
          f"{SECONDS} s, {SECONDS-2*GUARD} s active, PCM sha256 {digest}")


if __name__ == "__main__":
    main()
