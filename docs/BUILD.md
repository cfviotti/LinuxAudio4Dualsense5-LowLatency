# Build the Steam Deck release

Use a clean x86-64 Linux checkout of the commit you intend to package.
To use the same build inputs as GitHub Actions, build and run the
[container recipe](../lowlatency/release.Dockerfile) from that checkout.
It fixes the Ubuntu base image by digest and uses Ubuntu's signed
November 12, 2026 package snapshot for the compiler and dependencies.
[Ubuntu Snapshot Service](https://snapshot.ubuntu.com/)

```sh
docker build --platform linux/amd64 -f lowlatency/release.Dockerfile -t edge-lowlatency-builder lowlatency
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD:/work" -w /work \
  edge-lowlatency-builder python3 -B lowlatency/build_release.py dist/package
```

The container command assumes an ordinary clone with its Git objects in
the mounted directory. Compiler and Python versions from the container
are recorded in `BUILD.json`. The package snapshot and image are needed
when building the container. The source build itself works offline once
the container is available.

To use native build tools, install Python 3.12 or later, Git, GCC, Make,
pkg-config, binutils, and the PipeWire, Opus and zlib development headers.
Install the headers and libraries where the local tools find their system
packages. The release builder clears inherited Make flags and compiler,
linker and pkg-config search-path overrides. From the checkout, run the
same builder directly.

```sh
python3 -B lowlatency/build_release.py dist/package
```

The command compiles the reference FE24 sender, the two lab senders,
and the native probe. It writes an archive and its SHA-256 checksum.
Run it with a fresh destination for each build. The command reads the
committed Git files and their modes, compiles from that snapshot and puts source and
research files from the same snapshot in the download. The native probe's
C source and Makefile are in the extracted `harness/` directory. The
requested output directory appears when the archive and checksum are ready.

| Release file | What it records |
|---|---|
| `MANIFEST.json` | Source commit, commit timestamp, and SHA-256 for every payload file. |
| `BUILD.json` | Git source tree ID, compiler version and target, build tool and pkg-config module versions, Make targets, and the libraries and GLIBC symbol versions recorded in each ELF. |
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
  dist/package/dualsense-edge-lowlatency-x86_64.tar.gz --revision HEAD \
  > dist/package/verification.json
```

The verifier checks the adjacent checksum, internal file list and hashes,
the binaries' executable segments and glibc interpreter, and both receipts.
It compares archived source to the
expected Git snapshot and uses `readelf` on temporary copies of the binaries
to check their linked libraries and glibc requirements. It also checks that
the build receipt records the compiler, expected Make targets, tool and
dependency versions. The JSON output
records the source commit, source tree, archive hash, manifest hash,
build receipt hash, packaged FE24 sender and probe executable hashes, verified
research method and Windows recorder input hashes, and the number of binaries checked. GitHub includes
that receipt alongside the review download. Compare independent builds to
establish that the executable bytes can be reproduced. The metadata cannot prove
that a downloaded executable was compiled from those source files.

Once independent builds match byte for byte, keep the candidate archive,
its checksum, the two verification receipts and the source revision.
The temporary checkout trees are useful while investigating a mismatch.

Run `python3 -B install.py check` from the extracted package to compare
the playback binaries' recorded glibc requirement with the target Deck
and check the libraries listed in their build receipt. The installer
reports native probe and other recorder dependencies separately. A
successful check describes host readiness. Hardware playback is part of
release qualification.

For release validation, install the candidate on a clean SteamOS system
with the normal user account. Collect the OS and Steam versions, package
and sender hashes, the input and output routes, scanning policy and
recorder settings in the measurement receipt. Qualify the exact archive
that will be uploaded. [Release checklist](RELEASE-CHECKLIST.md)

## Transfer a candidate from GitHub Actions

A local build and an Actions build are both usable as review candidates.
GitHub starts with Actions disabled on a new fork. Once Actions is enabled
and the reviewed branch is present on the fork, dispatch by workflow file
and explicit branch. GitHub discovers manual workflows on the default
branch. The fork's upstream `main` has the same filename and a manual
entry point alongside its tag publisher. Review the workflow on the
candidate branch first, then compare the completed run's head commit
with the commit you intend to package.

```sh
gh workflow run release.yml --repo cfviotti/LinuxAudio4Dualsense5-LowLatency --ref low-latency
```

[Fork workflow on main](https://github.com/cfviotti/LinuxAudio4Dualsense5-LowLatency/blob/main/.github/workflows/release.yml)
· [GitHub CLI workflow dispatch](https://cli.github.com/manual/gh_workflow_run)
· [GitHub manual workflow requirements](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)
· [Workflows on forks](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflows-in-forked-repositories)

Keep the extracted review artifact's player archive, checksum and
`verification.json` together. Run the archive verification against the
candidate commit and use those same files for installation, measurements
and release. The review workflow produces an artifact for download. A
reviewer can also regenerate `verification.json` from the release archive
and the tagged source using the verification command above.
