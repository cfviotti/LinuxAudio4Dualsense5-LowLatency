# Build the Steam Deck release

Use a clean x86-64 Linux checkout of the commit you intend to package.
The build uses Python 3.12 or later, Git, GCC, Make, pkg-config, binutils, and the
PipeWire, Opus, and zlib development headers. The GitHub workflow
installs these on Ubuntu 24.04 and runs the same command as a local build.

```sh
python3 -B lowlatency/build_release.py dist/package
```

The command compiles the reference FE24 sender, the two lab senders,
and the native probe. It writes an archive and its SHA-256 checksum.
Run it with a fresh destination for each build. The command snapshots
the Git commit once, compiles from that snapshot and puts source and
research files from the same snapshot in the download. The native probe's
C source and Makefile are in the extracted `harness/` directory. The
requested output directory appears when the archive and checksum are ready.

| Release file | What it records |
|---|---|
| `MANIFEST.json` | Source commit, commit timestamp, and SHA-256 for every payload file. |
| `BUILD.json` | Git source tree ID, compiler version and target, pkg-config dependency versions, Make targets, and the libraries and GLIBC symbol versions recorded in each ELF. |
| `dualsense-edge-lowlatency.service` | The exact systemd unit that belongs to this package. The installer preserves the earlier unit when it rolls back. |
| `dualsense-edge-lowlatency-x86_64.tar.gz.sha256` | Checksum of the entire downloadable archive. |

The archive fixes its ordering, timestamps, ownership and permissions
for identical build inputs. Compiler and library versions can affect
the executable hashes. Use the build receipt to compare environments.
The [FE24 source record](../lowlatency/sender/README.md) lists the
historical binary hash. Compare it with the packaged hash before using
the historical latency figures to describe a release build.

## Verify a package against its source

From a checkout of the intended release commit or tag, with its source
available locally, run the read-only archive check. The example assumes a
local build at the current commit. For a download, point to the downloaded
archive and give the trusted release tag or full commit explicitly.

```sh
python3 -B lowlatency/verify_release.py \
  dist/package/dualsense-edge-lowlatency-x86_64.tar.gz --revision HEAD
```

The verifier checks the adjacent checksum, internal file list and hashes,
binary file headers, and both receipts. It compares archived source to the
expected Git snapshot and uses `readelf` on temporary copies of the binaries
to check their linked libraries and glibc requirements. The JSON output
records the source commit, source tree, archive hash and number of binaries
checked. GitHub includes that receipt alongside the review download.
Compare independent builds to establish
that the executable bytes can be reproduced. The metadata cannot prove
that a downloaded executable was compiled from those source files.

Run `python3 -B install.py check` from the extracted package to compare
the playback binaries' recorded glibc requirement with the target Deck
and check the local playback dependencies. A successful check describes
host readiness. Hardware playback is part of release qualification.

For release validation, install the candidate on a clean SteamOS system
with the normal user account. Collect the OS and Steam versions, package
and sender hashes, the input and output routes, scanning policy and
recorder settings in the measurement receipt. Qualify the exact archive
that will be uploaded. [Release checklist](RELEASE-CHECKLIST.md)
