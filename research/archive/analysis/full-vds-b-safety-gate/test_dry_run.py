"""Generated inventories only; never calls systemctl, Bluetooth or audio."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("full_vds_dry_run", HERE / "dry_run.py")
dry = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = dry
spec.loader.exec_module(dry)


def inventory(**changes):
    fields = dict(kernel_release="invented-kernel", headers_release="invented-kernel",
        module_loaded=False, virtual_port_present=False,
        bluez_active=True, bluez_exec="/usr/lib/bluetooth/bluetoothd",
        bluez_runtime_overrides=(), connected_devices=("fabricated-device-A",),
        default_sink="fabricated-ordinary-output",
        selected_stream_routes=("fabricated-stream-to-ordinary-output",),
        active_vds_processes=(), active_other_audio_senders=(),
        boot_id="fabricated-boot", connected_device_snapshot_complete=True,
        stream_route_snapshot_complete=True, sender_inventory_complete=True)
    fields.update(changes)
    return dry.HostInventory(**fields)


def candidate(**changes):
    fields = dict(guarded_usb_sha=dry.GUARDED_USB_SHA,
        owned_hcd_sha=dry.OWNED_HCD_SHA,
        daemon_source_sha=dry.EXPECTED["daemon"],
        module_binary_sha="a" * 64, daemon_binary_sha="b" * 64,
        combined_guest_two_cycles_passed=True, module_vermagic="invented-kernel")
    fields.update(changes)
    return dry.Candidate(**fields)


class DryRunControls(unittest.TestCase):
    def test_pristine_generated_inventory_has_only_noop_canary_plan(self):
        private = inventory()
        result = dry.plan(private, candidate())
        self.assertEqual(result.status, "canary_dry_run_only")
        self.assertEqual(result.reasons, ())
        self.assertIs(result.inventory, private)
        self.assertIn("unload only the module loaded by this owner",
                      result.stage2_rollback)
        self.assertIn("restore default output only if still set to owned vDS sink",
                      result.stage3_rollback)
        self.assertNotIn("fabricated-device-A", repr(private))
        self.assertNotIn("fabricated-device-A", repr(result))

    def test_existing_module_port_override_and_writer_refuse_owned_cleanup(self):
        result = dry.plan(inventory(module_loaded=True, virtual_port_present=True,
            bluez_runtime_overrides=("preexisting-override",),
            active_vds_processes=(1234,), active_other_audio_senders=(5678,)),
            candidate())
        self.assertEqual(result.status, "refused")
        self.assertIn("vds_module_or_port_preexisting", result.reasons)
        self.assertIn("bluetooth_override_or_input_disable_preexisting", result.reasons)
        self.assertIn("audio_writer_preexisting", result.reasons)
        self.assertNotIn("unload any existing vDS module", result.stage2_rollback)

    def test_missing_inventory_and_changed_host_baseline_refuse(self):
        result = dry.plan(inventory(headers_release="other-kernel",
            connected_device_snapshot_complete=False,
            stream_route_snapshot_complete=False,
            sender_inventory_complete=False,
            default_sink="", bluez_active=False), candidate())
        self.assertEqual(result.status, "refused")
        self.assertIn("host_read_only_inventory_incomplete", result.reasons)
        self.assertIn("headers_do_not_match_running_kernel", result.reasons)
        self.assertIn("default_audio_output_unavailable", result.reasons)
        self.assertIn("bluetooth_service_baseline_unavailable", result.reasons)

    def test_split_or_unbuilt_candidate_refuses_canary(self):
        for option, expected in (
            (dict(owned_hcd_sha="c" * 64), "combined_source_identity_mismatch"),
            (dict(module_binary_sha=None), "built_module_daemon_or_vermagic_missing"),
            (dict(module_vermagic="other-kernel"), "built_module_daemon_or_vermagic_missing"),
            (dict(combined_guest_two_cycles_passed=False), "combined_guest_lifecycle_unproved"),
        ):
            with self.subTest(option=option):
                result = dry.plan(inventory(), candidate(**option))
                self.assertEqual(result.status, "refused")
                self.assertIn(expected, result.reasons)

    def test_real_modinfo_vermagic_format_is_accepted_by_planner(self):
        result = dry.plan(inventory(), candidate(
            module_vermagic="invented-kernel SMP preempt mod_unload "))
        self.assertEqual(result.status, "canary_dry_run_only")
        rejected = dry.plan(inventory(), candidate(
            module_vermagic="invented-kernel-older SMP preempt mod_unload"))
        self.assertIn("built_module_daemon_or_vermagic_missing", rejected.reasons)

    def test_source_closure_fails_on_mutation_or_duplicate_release_anchor(self):
        base = {key: (key + "-synthetic").encode() for key in dry.FILES}
        base["module_hcd"] = ("prefix\n" + dry.HCD_OLD + "\nsuffix").encode()
        expected = {key: dry.digest(value) for key, value in base.items()}
        guarded = "generated early guard"
        combined = base["module_hcd"].decode().replace(dry.HCD_OLD,
                                                        dry.HCD_OWNED, 1).encode()
        def read(path):
            name = next(name for name, item in dry.FILES.items() if item == path)
            return base[name]
        transform = lambda _path: SimpleNamespace(usb_core=lambda: guarded)
        with (patch.object(dry, "EXPECTED", expected),
              patch.object(dry, "GUARDED_USB_SHA", dry.digest(guarded.encode())),
              patch.object(dry, "OWNED_HCD_SHA", dry.digest(combined))):
            found = dry.verify_source_closure(read=read, load_transform=transform)
            self.assertEqual(found["module_hcd"], dry.digest(combined))
            base["daemon"] = b"altered"
            with self.assertRaisesRegex(dry.SafetyRefusal, "daemon"):
                dry.verify_source_closure(read=read, load_transform=transform)
            base["daemon"] = b"daemon-synthetic"
            base["module_hcd"] += dry.HCD_OLD.encode()
            expected["module_hcd"] = dry.digest(base["module_hcd"])
            with self.assertRaisesRegex(dry.SafetyRefusal, "anchor"):
                dry.verify_source_closure(read=read, load_transform=transform)

    def test_every_generated_acquisition_failure_rolls_back_only_owned_state(self):
        preflight = dry.plan(inventory(), candidate())
        for edge in ("module", "port", "override", "bluez", "daemon", "capture"):
            with self.subTest(edge=edge):
                result = dry.rehearse_rollback(preflight, fail_after=edge,
                                                user_selected_owned_sink=True)
                self.assertTrue(result.cleanup_confirmed)
                self.assertEqual(result.final.bluez_exec,
                                 preflight.inventory.bluez_exec)
                self.assertEqual(result.final.default_sink,
                                 preflight.inventory.default_sink)
                self.assertIsNone(result.final.module_owner)
                self.assertIsNone(result.final.override_owner)

    def test_foreign_takeover_is_not_removed_or_marked_clean(self):
        preflight = dry.plan(inventory(), candidate())
        def takeover(state):
            state.override_owner = "foreign-owner"
            state.module_owner = "foreign-owner"
            state.connected_devices = ("changed-device-set",)
        result = dry.rehearse_rollback(preflight, interference=takeover)
        self.assertFalse(result.cleanup_confirmed)
        self.assertEqual(result.final.override_owner, "foreign-owner")
        self.assertEqual(result.final.module_owner, "foreign-owner")
        self.assertIn("connected_device_set_changed", result.unresolved)

    def test_later_manual_sink_selection_is_preserved(self):
        preflight = dry.plan(inventory(), candidate())
        def user_change(state):
            state.default_sink = "manual-other-output"
        result = dry.rehearse_rollback(preflight,
            user_selected_owned_sink=True, interference=user_change)
        self.assertTrue(result.cleanup_confirmed)
        self.assertEqual(result.final.default_sink, "manual-other-output")

    def test_no_restore_of_unowned_same_label_before_sink_exists(self):
        preflight = dry.plan(inventory(), candidate())
        def foreign_same_label(state):
            state.default_sink = "owned-vds-output"
        result = dry.rehearse_rollback(preflight, fail_after="module",
                                       interference=foreign_same_label)
        self.assertTrue(result.cleanup_confirmed)
        self.assertEqual(result.final.default_sink, "owned-vds-output")

    def test_foreign_bluez_change_before_our_override_is_not_restored(self):
        preflight = dry.plan(inventory(), candidate())
        def foreign_change(state):
            state.bluez_exec = "foreign-service-args"
        result = dry.rehearse_rollback(preflight, fail_after="port",
                                       interference=foreign_change)
        self.assertFalse(result.cleanup_confirmed)
        self.assertEqual(result.final.bluez_exec, "foreign-service-args")

    def test_owned_module_disappearing_before_cleanup_is_uncertain(self):
        preflight = dry.plan(inventory(), candidate())
        result = dry.rehearse_rollback(preflight, fail_after="module",
            interference=lambda state: setattr(state, "module_owner", None))
        self.assertFalse(result.cleanup_confirmed)
        self.assertIn("module_disappeared_without_owned_cleanup", result.unresolved)

    def test_refused_host_never_enters_rehearsal(self):
        rejected = dry.plan(inventory(module_loaded=True), candidate())
        with self.assertRaises(dry.SafetyRefusal):
            dry.rehearse_rollback(rejected)

    def test_two_invented_cycles_require_exact_first_cleanup(self):
        preflight = dry.plan(inventory(), candidate())
        first, second = dry.rehearse_two_cycles(preflight)
        self.assertTrue(first.cleanup_confirmed and second.cleanup_confirmed)
        self.assertEqual(first.final, second.final)
        for edge in ("module", "port", "override", "bluez", "daemon", "capture"):
            with self.subTest(edge=edge):
                _, failed_second = dry.rehearse_two_cycles(preflight,
                    failure_cycle=2, fail_after=edge)
                self.assertTrue(failed_second.cleanup_confirmed)
        with self.assertRaisesRegex(dry.SafetyRefusal, "first cycle cleanup uncertain"):
            dry.rehearse_two_cycles(preflight, failure_cycle=1,
                fail_after="module",
                interference=lambda state: setattr(state, "module_owner", "foreign"))

    def test_second_cycle_refuses_changed_starting_state(self):
        preflight = dry.plan(inventory(), candidate())
        first = dry.rehearse_rollback(preflight)
        first.final.default_sink = "manual-output"
        with self.assertRaisesRegex(dry.SafetyRefusal, "exact clean baseline"):
            dry.rehearse_rollback(preflight, initial=first.final)


if __name__ == "__main__":
    unittest.main()
