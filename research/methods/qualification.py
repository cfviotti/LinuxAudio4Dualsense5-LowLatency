"""Check the captured part of the documented FE24 release qualification."""

import re

from score import RATE, scored


DURATION = 480
SETTLE = 2
WINDOW_MS = 500
SCAN_STATES = {"ordinary": (True, "off", False), "held": (False, "held", True)}


def archive_identity(verification):
    if not isinstance(verification, dict):
        raise ValueError("Use the JSON receipt from verify_release.py.")
    keys = {"source_revision": 40, "archive_sha256": 64, "manifest_sha256": 64,
            "sender_sha256": 64, "probe_sha256": 64}
    identity = {key: verification.get(key) for key in keys}
    if any(not isinstance(value, str) or not re.fullmatch(rf"[a-f0-9]{{{keys[key]}}}", value)
           for key, value in identity.items()):
        raise ValueError("Use an archive verification receipt with source, archive, manifest, sender and probe digests.")
    return identity


def matches_binary(build, identity, name, digest_key):
    if not isinstance(build, dict) or not isinstance(package := build.get("package"), dict):
        return False
    return (build.get("binary") == name and build.get("package_digest_match") is True
            and build.get("executable_sha256") == identity[digest_key]
            and package.get("executable_sha256") == identity[digest_key]
            and package.get("manifest_sha256") == identity["manifest_sha256"]
            and package.get("source_revision") == identity["source_revision"])


def fe24_launch(context, identity, *, scan="ordinary"):
    sender = context.get("sender")
    page_scan, state, requested = SCAN_STATES[scan]
    if (not isinstance(sender, dict) or context.get("page_scan") is not page_scan
            or context.get("scan_experiment_state") != state or context.get("scan_experiment_requested") is not requested):
        return None
    settings = sender.get("settings")
    if not isinstance(settings, dict):
        return None
    launch, stream = sender.get("launch"), sender.get("stream_started_monotonic_ms")
    prime = sender.get("reprime_completed")
    if (sender.get("mode") != "final" or settings.get("fe") != 24 or settings.get("codec") != "low_delay"
            or settings.get("compact_prefix8") != "32"
            or sender.get("frames") != 512 or sender.get("requested_frames") != 512
            or sender.get("report_id") != 0x34 or sender.get("startup_primed") is not True
            or not isinstance(launch, str) or not launch or type(stream) is not int or stream <= 0
            or type(prime) is not int or prime <= 0):
        return None
    if not matches_binary(sender.get("build"), identity, "sender-bin", "sender_sha256"):
        return None
    return launch, stream, prime


def capture_contexts(capture):
    changes = capture.get("capture_context")
    if capture.get("capture_context_truncated") is not False or not isinstance(changes, list):
        return {}
    contexts = {}
    previous = 0
    for expected, row in enumerate(changes, 1):
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] != expected:
            return {}
        frame = row.get("observed_after_adc_frame")
        if type(frame) is not int or frame < previous:
            return {}
        contexts[expected] = row
        previous = frame
    return contexts


def scored_windows(rows, first):
    if first is None:
        return
    for row in rows:
        anchor = row.get("anchor")
        if not isinstance(anchor, dict):
            continue
        end = anchor.get("adc_frame_end")
        width = row.get("window_frames")
        if (type(end) is int and type(width) is int and width > 0
                and first <= end - width and end <= first + DURATION * RATE):
            yield row


def window_context(contexts, row):
    context_id = row.get("capture_context_id")
    width = row["window_frames"]
    if (row.get("capture_context_boundary") is True or type(context_id) is not int
            or context_id not in contexts or width != WINDOW_MS * RATE // 1000):
        return None
    end = row["anchor"]["adc_frame_end"]
    current = contexts[context_id]
    following = contexts.get(context_id + 1)
    if current["observed_after_adc_frame"] > end - width:
        return None
    if following is not None and end > following["observed_after_adc_frame"]:
        return None
    return current


def scored_contexts(contexts, selected):
    observed = [window_context(contexts, row) for row in selected]
    if any(context is None for context in observed):
        return []
    ids = {context["id"] for context in observed}
    return [contexts[context_id] for context_id in range(min(ids), max(ids) + 1)] if ids else []


def complete_event_evidence(row):
    comparison = row.get("gap_comparison")
    if not isinstance(comparison, dict):
        return False
    window_ms = row["window_frames"] * 1000 / RATE
    for branch in ("edge_events", "deck_events"):
        events = comparison.get(branch)
        if not isinstance(events, list):
            return False
        for event in events:
            if not isinstance(event, dict):
                return False
            offset, duration = event.get("offset_ms"), event.get("duration_ms")
            if not (event.get("kind") in ("mute", "replay", "skip")
                    and type(offset) in (int, float) and type(duration) in (int, float)
                    and 0 <= offset < window_ms and 0 < duration <= window_ms - offset):
                return False
            if branch == "edge_events" and event.get("classification") not in ("edge_only", "source_overlap", "unknown"):
                return False
    return True


def qualify(capture, verification, *, expected_probe, expected_recorder, scan="ordinary"):
    if scan not in SCAN_STATES:
        raise ValueError("Choose ordinary scanning or a confirmed page-scan hold.")
    identity = archive_identity(verification)
    rows = capture.get("windows") if isinstance(capture, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Use a Harness window export.")
    contexts = capture_contexts(capture)

    def start_ready(row):
        context = window_context(contexts, row)
        return context is not None and fe24_launch(context, identity, scan=scan) is not None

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
    probe_build = capture.get("probe_build")
    if not matches_binary(probe_build, identity, "continuous-probe", "probe_sha256"):
        issues.append("The running probe executable must match the verified release archive.")
    recorder_source = capture.get("recorder_source_sha256")
    if recorder_source != expected_recorder:
        issues.append("The recorded Windows source digest must match the recorder generated from the verified release archive.")

    if summary.get("settling_window_found") is not True:
        issues.append("The first confirmed paired window must start within two seconds of the first anchor.")
    selected = list(scored_windows(rows, summary.get("first_adc_frame")))
    ends = [row["anchor"]["adc_frame_end"] for row in selected]
    hop_frames = WINDOW_MS * RATE // 2000
    if any(right - left != hop_frames for left, right in zip(ends, ends[1:])):
        issues.append("The scored span is missing an expected 250 ms detector step.")
    contexts = scored_contexts(contexts, selected)
    launches = {fe24_launch(context, identity, scan=scan) for context in contexts}
    if len(launches) != 1 or None in launches:
        condition = "ordinary scan-on readback" if scan == "ordinary" else "confirmed page-scan hold readback"
        issues.append(f"Every scored window needs {condition} and the same confirmed FE24 launch, stream and re-prime, with compact byte 8 at 32.")

    if not summary["full_matched_coverage"] or summary.get("unanchored_windows"):
        issues.append("The export lacks 480 continuous seconds of verified paired waveform coverage.")
    p90 = summary.get("added_ms", {}).get("p90")
    if p90 is None or p90 >= 11:
        issues.append("Expected Edge-minus-Deck p90 below 11 ms.")
    if any(summary.get(key) != 0 for key in ("edge_only_clusters", "unresolved_event_windows", "malformed_edge_events")):
        issues.append("The waveform screen did not confirm zero detected or unresolved Edge events.")
    if selected and not all(complete_event_evidence(row) for row in selected):
        issues.append("Some scored windows lack complete, classified branch event evidence.")

    return {"checks_met": not issues, "issues": issues, "archive": identity, "scan": scan,
            "page_scan_timing_before_probe": capture.get("page_scan_timing"),
            "probe_source_geometry": capture.get("source_geometry"),
            "probe_build": probe_build, "recorder_source_sha256": recorder_source,
            "expected_recorder_source_sha256": expected_recorder,
            "capture_context_ids": [context["id"] for context in contexts], "score": summary}


def public_summary(verdict):
    """Project a computed qualification verdict into a shareable report."""
    score = verdict["score"]
    fields = ("settle_s", "startup_windows_excluded_from_latency", "first_content_before_first_anchor",
              "single_domain", "coverage_s", "scored_s", "timed_s", "full_matched_coverage", "full_timed_coverage",
              "matched_windows", "paired_windows", "deck_ms", "edge_ms", "added_ms", "uncertainty_ms",
              "edge_only_clusters", "unresolved_event_windows", "malformed_edge_events",
              "percentile_scope", "event_scope")
    timing = verdict["page_scan_timing_before_probe"]
    slots = ("interval_slots", "window_slots")
    scan_timing = None
    if isinstance(timing, dict) and all(type(timing.get(key)) is int and 0 < timing[key] <= 65535 for key in slots):
        scan_timing = {key: timing[key] for key in slots}
    recorder_source = verdict["expected_recorder_source_sha256"]
    return {"schema": 1, "scope": "FE24 headphone endurance capture", "target_s": DURATION,
            "scan": verdict["scan"],
            "checks_met": verdict["checks_met"], "issues": verdict["issues"], "archive": verdict["archive"],
            "page_scan_timing_before_probe": scan_timing, "expected_recorder_source_sha256": recorder_source,
            "recorder_source_matches": verdict["recorder_source_sha256"] == recorder_source,
            "score": {key: score[key] for key in fields if key in score}}
