"""Check the captured part of the documented FE24 release qualification."""

import re

from score import RATE, scored


DURATION = 480
SETTLE = 2
WINDOW_MS = 500


def archive_identity(verification):
    if not isinstance(verification, dict):
        raise ValueError("Use the JSON receipt from verify_release.py.")
    keys = {"source_revision": 40, "archive_sha256": 64, "manifest_sha256": 64, "sender_sha256": 64}
    identity = {key: verification.get(key) for key in keys}
    if any(not isinstance(value, str) or not re.fullmatch(rf"[a-f0-9]{{{keys[key]}}}", value)
           for key, value in identity.items()):
        raise ValueError("Use an archive verification receipt with source, archive, manifest and sender digests.")
    return identity


def fe24_launch(context, identity):
    sender = context.get("sender")
    if (not isinstance(sender, dict) or context.get("page_scan") is not True
            or context.get("scan_experiment_state") != "off" or context.get("scan_experiment_requested") is not False):
        return None
    settings = sender.get("settings")
    build = sender.get("build")
    if not isinstance(settings, dict) or not isinstance(build, dict):
        return None
    package = build.get("package")
    if not isinstance(package, dict):
        return None
    launch, stream = sender.get("launch"), sender.get("stream_started_monotonic_ms")
    if (sender.get("mode") != "final" or settings.get("fe") != 24 or settings.get("codec") != "low_delay"
            or sender.get("frames") != 512 or sender.get("requested_frames") != 512
            or sender.get("report_id") != 0x34 or sender.get("startup_primed") is not True
            or not isinstance(launch, str) or not launch or type(stream) is not int or stream <= 0):
        return None
    if (build.get("binary") != "sender-bin" or build.get("package_digest_match") is not True
            or build.get("executable_sha256") != identity["sender_sha256"]
            or package.get("executable_sha256") != identity["sender_sha256"]
            or package.get("manifest_sha256") != identity["manifest_sha256"]
            or package.get("source_revision") != identity["source_revision"]):
        return None
    return launch, stream


def capture_contexts(capture):
    changes = capture.get("capture_context")
    if (capture.get("capture_context_truncated") is not False or not isinstance(changes, list)
            or not all(isinstance(row, dict) and type(row.get("id")) is int for row in changes)):
        return {}
    contexts = {row["id"]: row for row in changes}
    if len(contexts) != len(changes) or sorted(contexts) != list(range(1, len(contexts) + 1)):
        return {}
    return contexts


def scored_contexts(contexts, rows, first):
    if first is None:
        return []
    ids = set()
    for row in rows:
        anchor = row.get("anchor")
        if not isinstance(anchor, dict):
            continue
        end = anchor.get("adc_frame_end")
        width = row.get("window_frames")
        if (type(end) is int and type(width) is int
                and first <= end - width and end <= first + DURATION * RATE):
            context_id = row.get("capture_context_id")
            if (row.get("capture_context_boundary") is True or type(context_id) is not int
                    or context_id not in contexts or width != WINDOW_MS * RATE // 1000):
                return []
            observed_after = contexts[context_id].get("observed_after_adc_frame")
            if type(observed_after) is not int or not 0 <= observed_after <= end - width:
                return []
            ids.add(context_id)
    return [contexts[context_id] for context_id in range(min(ids), max(ids) + 1)] if ids else []


def qualify(capture, verification, expected_probe):
    identity = archive_identity(verification)
    rows = capture.get("windows") if isinstance(capture, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Use a Harness window export.")
    contexts = capture_contexts(capture)

    def start_ready(row):
        context_id = row.get("capture_context_id")
        if type(context_id) is not int or context_id not in contexts or row.get("capture_context_boundary") is True:
            return False
        first = row["anchor"]["adc_frame_end"] - row["window_frames"]
        observed_after = contexts[context_id].get("observed_after_adc_frame")
        return (type(observed_after) is int and 0 <= observed_after <= first
                and row["window_frames"] == WINDOW_MS * RATE // 1000
                and fe24_launch(contexts[context_id], identity) is not None)

    try:
        summary = scored(rows, settle_s=SETTLE, duration_s=DURATION, start_ready=start_ready)
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("The Harness window export is malformed.") from error
    issues = []
    config = capture.get("capture_settings")
    if capture.get("sweep_arm") is not None:
        issues.append("Use a Harness capture of the saved player profile for release qualification.")
    if (not isinstance(config, dict) or capture.get("route") != "Bluetooth" or capture.get("state") != "idle"
            or capture.get("recorder_mode") != "wasapi_shared" or capture.get("input_sample_rate") not in (44100, 48000)
            or capture.get("analysis_rate") != RATE or config.get("probe") != "program"
            or config.get("level_db") != -30 or config.get("window_ms") != WINDOW_MS
            or capture.get("source_pcm_sha256") != expected_probe):
        issues.append("Expected a finished Program capture at −30 dBFS using Bluetooth, WASAPI and 500 ms windows.")

    if summary.get("settling_window_found") is not True:
        issues.append("The first confirmed paired window must start within two seconds of the first anchor.")
    contexts = scored_contexts(contexts, rows, summary.get("first_adc_frame"))
    launches = {fe24_launch(context, identity) for context in contexts}
    if len(launches) != 1 or None in launches:
        issues.append("The scored interval needs one confirmed FE24 sender launch matching the archive and scan-on readback.")

    if not summary["full_matched_coverage"] or summary.get("unanchored_windows"):
        issues.append("The export lacks 480 continuous seconds of verified paired waveform coverage.")
    p90 = summary.get("added_ms", {}).get("p90")
    if p90 is None or p90 >= 11:
        issues.append("Expected Edge-minus-Deck p90 below 11 ms.")
    if any(summary.get(key) != 0 for key in ("edge_only_clusters", "unresolved_event_windows", "malformed_edge_events")):
        issues.append("The waveform screen did not confirm zero detected or unresolved Edge events.")

    return {"checks_met": not issues, "issues": issues, "archive": identity,
            "page_scan_timing_before_probe": capture.get("page_scan_timing"),
            "probe_source_geometry": capture.get("source_geometry"),
            "capture_context_ids": [context["id"] for context in contexts], "score": summary}
