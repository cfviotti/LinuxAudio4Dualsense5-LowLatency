"""Source-only full-vDS host inventory and rollback planning gate.

No command in this module loads a module, changes BlueZ, opens Bluetooth,
routes audio, launches vDS, or starts a Windows capture. Host observations
must be provided by an independently reviewed read-only collector later.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import copy
import hashlib
import importlib.util
from pathlib import Path
import re
from typing import Callable


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "analysis/vds-output-experiment"
TRANSFORM = ROOT / "analysis/vds-pre-mutation-guest/transform.py"
FROZEN_COMPONENT = ROOT / "analysis/windows-b-event-cp-wasapi/frozen_bracket.py"
EXPECTED = {
    "module_usb": "a03a404f2c7315b5cce62624fe00ec0c2f0f50bcc7da3c0ce385161ac09fea1c",
    "module_hcd": "9b443cbf4e67dfb4b22c4926944912a038a283a093779a6fa996e0aab55c1b85",
    "daemon": "f2bb54ca264c5ccc2be9d52752c5537e11d67532fbf5f211ef34661dc025fdc0",
    "early_guard_transform": "75bbdcb9e83e61e59b7801c596ba039534a54c43303ab303f63e6914a4644fb8",
    "release_patch": "3340a54db9d7b2277734fdc94dfbc523a796b899aaeb1d71b652011d3195879d",
    "component_bracket": "f558b6e6506ae76c0a47e5ace89bb21264884ddd0b5511c2fb3b89533f4e6ae7",
}
FILES = {
    "module_usb": BASE / "module/vds_usb_core.c",
    "module_hcd": BASE / "module/vds_hcd_core.c",
    "daemon": BASE / "src/platform/linux/vdsd.cc",
    "early_guard_transform": TRANSFORM,
    "release_patch": ROOT / "analysis/vds-release-race-guest/ownership-candidate.patch",
    "component_bracket": FROZEN_COMPONENT,
}
GUARDED_USB_SHA = "b3db0f4f8226830e8013f18e5e4ddd19b591b513f20c265a3af4c44a31daa526"
OWNED_HCD_SHA = "1496206fb33ec42e3ab153e22ae51aa565d3c17815bcec1a1c53d5054303dc06"
HCD_OLD = ("\tdisconnect = dev->status_flags & VDS_STATUS_CONNECTED;\n"
           "\tdev->opened = false;\n\tspin_unlock_irqrestore(&dev->lock, flags);\n\n"
           "\tif (disconnect)\n\t\tvds_set_connection(dev, false);\n\treturn 0;")
HCD_OWNED = ("\tdisconnect = dev->status_flags & VDS_STATUS_CONNECTED;\n"
           "\tspin_unlock_irqrestore(&dev->lock, flags);\n\n"
           "\t/* Keep the port exclusively owned until this old file's disconnect\n"
           "\t * finishes; otherwise a new opener can connect before we disconnect it.\n"
           "\t * This does not prove USB/Bluetooth downstream work has fully drained. */\n"
           "\tif (disconnect)\n\t\tvds_set_connection(dev, false);\n\n"
           "\tspin_lock_irqsave(&dev->lock, flags);\n"
           "\tdev->opened = false;\n\tspin_unlock_irqrestore(&dev->lock, flags);\n"
           "\treturn 0;")


class SafetyRefusal(RuntimeError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_source_closure(*, read: Callable[[Path], bytes] = Path.read_bytes,
                          load_transform: Callable[[Path], object] | None = None
                          ) -> dict[str, str]:
    """Pin the split guest sources and component boundary, no build or run."""
    for name, path in FILES.items():
        if digest(read(path)) != EXPECTED[name]:
            raise SafetyRefusal("pinned source changed: " + name)
    if load_transform is None:
        def load_transform(path: Path):
            spec = importlib.util.spec_from_file_location("full_vds_early_guard", path)
            if spec is None or spec.loader is None:
                raise SafetyRefusal("early guard transform unavailable")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    transform = load_transform(TRANSFORM)
    usb = transform.usb_core().encode("utf-8")
    if digest(usb) != GUARDED_USB_SHA:
        raise SafetyRefusal("transformed USB input guard changed")
    base_hcd = read(FILES["module_hcd"]).decode("utf-8")
    if base_hcd.count(HCD_OLD) != 1:
        raise SafetyRefusal("HCD release transform anchor changed")
    owned_hcd = base_hcd.replace(HCD_OLD, HCD_OWNED, 1).encode("utf-8")
    if digest(owned_hcd) != OWNED_HCD_SHA:
        raise SafetyRefusal("combined HCD ownership source changed")
    return {"module_usb": digest(usb), "module_hcd": digest(owned_hcd),
            "daemon": EXPECTED["daemon"],
            "component_bracket": EXPECTED["component_bracket"]}


@dataclass(frozen=True, repr=False)
class HostInventory:
    """Private read-only snapshot; never serialize IDs or routes publicly."""
    kernel_release: str
    headers_release: str
    module_loaded: bool
    virtual_port_present: bool
    bluez_active: bool
    bluez_exec: str
    bluez_runtime_overrides: tuple[str, ...]
    connected_devices: tuple[str, ...]
    default_sink: str
    selected_stream_routes: tuple[str, ...]
    active_vds_processes: tuple[int, ...]
    active_other_audio_senders: tuple[int, ...]
    boot_id: str
    connected_device_snapshot_complete: bool
    stream_route_snapshot_complete: bool
    sender_inventory_complete: bool


@dataclass(frozen=True)
class Candidate:
    guarded_usb_sha: str
    owned_hcd_sha: str
    daemon_source_sha: str
    module_binary_sha: str | None
    daemon_binary_sha: str | None
    combined_guest_two_cycles_passed: bool
    module_vermagic: str | None


@dataclass(frozen=True)
class DryRun:
    status: str
    reasons: tuple[str, ...]
    stage2_actions: tuple[str, ...]
    stage2_rollback: tuple[str, ...]
    stage3_actions: tuple[str, ...]
    stage3_rollback: tuple[str, ...]
    inventory: HostInventory = field(repr=False)  # private; no default logging


@dataclass(repr=False)
class FakeResources:
    """Only an in-memory rollback fixture, never bound to host resources."""
    module_owner: str | None
    port_owner: str | None
    override_owner: str | None
    daemon_owner: str | None
    capture_owner: str | None
    sink_owner: str | None
    bluez_exec: str
    default_sink: str
    connected_devices: tuple[str, ...]


@dataclass(frozen=True)
class DryRollback:
    cleanup_confirmed: bool
    unresolved: tuple[str, ...]
    final: FakeResources = field(repr=False)


def rehearse_rollback(plan_result: DryRun, *, fail_after: str | None = None,
                      interference: Callable[[FakeResources], None] | None = None,
                      user_selected_owned_sink: bool = False,
                      initial: FakeResources | None = None) -> DryRollback:
    """Simulate every acquisition/cleanup edge without a host side effect."""
    if plan_result.status != "canary_dry_run_only":
        raise SafetyRefusal("unsafe inventory cannot enter rollback rehearsal")
    source = plan_result.inventory
    baseline = FakeResources(None, None, None, None, None, None, source.bluez_exec,
                             source.default_sink, source.connected_devices)
    state = copy.deepcopy(initial) if initial is not None else copy.deepcopy(baseline)
    if state != baseline:
        raise SafetyRefusal("new cycle requires exact clean baseline")
    own = "invented-one-use-owner"
    ordered = ("module", "port", "override", "bluez", "daemon", "capture")
    bluez_touched = False
    acquired = set()
    sink_created = False
    if fail_after is not None and fail_after not in ordered:
        raise ValueError("unknown simulated failure edge")
    for item in ordered:
        if item == "bluez":
            state.bluez_exec = "owned-runtime-input-disable"
            bluez_touched = True
        else:
            setattr(state, item + "_owner", own)
            acquired.add(item)
        if item == "daemon":
            state.sink_owner = own
            sink_created = True
            if user_selected_owned_sink:
                state.default_sink = "owned-vds-output"
        if item == fail_after:
            break
    if interference is not None:
        interference(state)
    unresolved = []
    for item in reversed(ordered):
        if item == "bluez":
            if bluez_touched and state.bluez_exec == "owned-runtime-input-disable":
                state.bluez_exec = source.bluez_exec
            elif bluez_touched and state.bluez_exec != source.bluez_exec:
                unresolved.append("bluetooth_service_changed_by_other_owner")
            continue
        current = getattr(state, item + "_owner")
        if current == own:
            setattr(state, item + "_owner", None)
        elif current is not None:
            unresolved.append(item + "_owned_by_other")
        elif item in acquired:
            unresolved.append(item + "_disappeared_without_owned_cleanup")
    if state.sink_owner == own:
        if state.default_sink == "owned-vds-output":
            state.default_sink = source.default_sink
        state.sink_owner = None
    elif state.sink_owner is not None:
        unresolved.append("sink_owned_by_other")
    elif sink_created:
        unresolved.append("sink_disappeared_without_owned_cleanup")
    if (state.bluez_exec != source.bluez_exec
            and "bluetooth_service_changed_by_other_owner" not in unresolved):
        unresolved.append("bluetooth_service_changed_by_other_owner")
    if state.connected_devices != source.connected_devices:
        unresolved.append("connected_device_set_changed")
    return DryRollback(not unresolved, tuple(unresolved), copy.deepcopy(state))


def rehearse_two_cycles(plan_result: DryRun, *,
                        failure_cycle: int | None = None,
                        fail_after: str | None = None,
                        interference: Callable[[FakeResources], None] | None = None
                        ) -> tuple[DryRollback, DryRollback]:
    """Two serial invented lifecycles, requiring verified first-cycle cleanup."""
    if failure_cycle not in (None, 1, 2):
        raise ValueError("failure_cycle must be 1 or 2")
    first = rehearse_rollback(plan_result,
        fail_after=fail_after if failure_cycle == 1 else None,
        interference=interference if failure_cycle == 1 else None)
    if not first.cleanup_confirmed:
        raise SafetyRefusal("first cycle cleanup uncertain; second cycle refused")
    second = rehearse_rollback(plan_result, initial=first.final,
        fail_after=fail_after if failure_cycle == 2 else None,
        interference=interference if failure_cycle == 2 else None)
    return first, second


def plan(inventory: HostInventory, candidate: Candidate) -> DryRun:
    """Give a no-op staged plan; never infer ownership of pre-existing items."""
    reasons = []
    if not inventory.boot_id or not inventory.kernel_release:
        reasons.append("host_identity_missing")
    if not (inventory.connected_device_snapshot_complete
            and inventory.stream_route_snapshot_complete
            and inventory.sender_inventory_complete):
        reasons.append("host_read_only_inventory_incomplete")
    if inventory.kernel_release != inventory.headers_release:
        reasons.append("headers_do_not_match_running_kernel")
    if inventory.module_loaded or inventory.virtual_port_present:
        reasons.append("vds_module_or_port_preexisting")
    if not inventory.bluez_active or not inventory.bluez_exec:
        reasons.append("bluetooth_service_baseline_unavailable")
    if inventory.bluez_runtime_overrides or "--noplugin=input" in inventory.bluez_exec:
        reasons.append("bluetooth_override_or_input_disable_preexisting")
    if inventory.active_vds_processes or inventory.active_other_audio_senders:
        reasons.append("audio_writer_preexisting")
    if not inventory.default_sink:
        reasons.append("default_audio_output_unavailable")
    if (candidate.guarded_usb_sha != GUARDED_USB_SHA
            or candidate.owned_hcd_sha != OWNED_HCD_SHA
            or candidate.daemon_source_sha != EXPECTED["daemon"]):
        reasons.append("combined_source_identity_mismatch")
    if (not candidate.module_binary_sha or not candidate.daemon_binary_sha
            or re.fullmatch(r"[0-9a-f]{64}", candidate.module_binary_sha) is None
            or re.fullmatch(r"[0-9a-f]{64}", candidate.daemon_binary_sha) is None
            or not candidate.module_vermagic
            or candidate.module_vermagic.split()[0] != inventory.kernel_release):
        reasons.append("built_module_daemon_or_vermagic_missing")
    if not candidate.combined_guest_two_cycles_passed:
        reasons.append("combined_guest_lifecycle_unproved")
    status = "canary_dry_run_only" if not reasons else "refused"
    return DryRun(status, tuple(reasons),
        ("record exact private source and host snapshot",
         "load only a freshly owned output-only module; do not touch Bluetooth",
         "observe virtual port, sink ancestry and input-altsetting guard"),
        ("stop only owned canary processes and close owned virtual port",
         "verify virtual disconnect and no module references",
         "unload only the module loaded by this owner",
         "verify virtual port absent and original default output unchanged"),
        ("record original BlueZ unit, devices, sink and stream identities privately",
         "create uniquely owned runtime-only override; restart BlueZ under independent watchdog",
         "start one selected Edge full-vDS sender and native B capture"),
        ("stop and reap only owned capture, sender and virtual port",
         "unload only the owned quiescent module",
         "remove only the owned runtime override; restore original BlueZ service",
         "restore default output only if still set to owned vDS sink",
         "verify BlueZ unit, all original devices, ordinary gamepad and audio state"),
        inventory)
