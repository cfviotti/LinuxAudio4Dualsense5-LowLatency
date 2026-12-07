"""Invented observations only: these tests make no kernel claims."""
import select
import unittest

from guard_model import Watcher, Writer


BAD = select.POLLERR | select.POLLHUP | select.POLLNVAL
GOOD = dict(poll_mask=0, bad_mask=BAD, same_description=True,
            anchor_owned=True, child_owned=True, identity=True, graph=True,
            writer_alive=True)


class ProtocolModelTests(unittest.TestCase):
    def test_disconnect_revoke_and_invalid_fd_latch(self):
        for flag in (select.POLLERR, select.POLLHUP, select.POLLNVAL):
            with self.subTest(flag=flag):
                watch = Watcher()
                self.assertTrue(watch.sample(**GOOD))
                self.assertFalse(watch.sample(**(GOOD | {"poll_mask": flag})))
                self.assertFalse(watch.sample(**GOOD))

    def test_same_path_and_metadata_do_not_fix_old_description(self):
        # Reappearing path and identical stat fields are deliberately not
        # inputs. The saved anchor remains failed after selected removal.
        watch = Watcher()
        self.assertFalse(watch.sample(**(GOOD | {"poll_mask": select.POLLHUP})))
        self.assertFalse(watch.sample(**GOOD))

    def test_child_fd_replaced_with_identical_metadata(self):
        watch = Watcher()
        self.assertFalse(watch.sample(**(GOOD | {"same_description": False})))
        self.assertFalse(watch.sample(**GOOD))

    def test_observation_uncertain_or_loss_stops(self):
        for field in ("same_description", "anchor_owned", "child_owned",
                      "identity", "graph", "writer_alive"):
            for value in (False, None):
                with self.subTest(field=field, value=value):
                    self.assertFalse(Watcher().sample(**(GOOD | {field: value})))
        self.assertFalse(Watcher().sample(**(GOOD | {"poll_mask": -1})))

    def test_poll_and_observer_errors_stop_permanently(self):
        for error in (OSError("poll failed"), RuntimeError("graph failed")):
            with self.subTest(error=type(error).__name__):
                watch = Watcher()
                def read():
                    raise error
                self.assertFalse(watch.observe(read))
                self.assertFalse(watch.observe(lambda: GOOD))

    def test_watcher_loss_expires_permit(self):
        writer = Writer()
        writer.permit(10.0, 0.2, True)
        self.assertTrue(writer.write(10.1, full_write=True))
        self.assertFalse(writer.write(10.2, full_write=True))
        writer.permit(10.21, 0.2, True)
        self.assertFalse(writer.write(10.22, full_write=True))
        late = Writer()
        late.permit(10.0, 0.2, True)
        late.permit(10.21, 0.2, True)
        self.assertFalse(late.write(10.22, full_write=True))

    def test_disconnect_between_sample_and_write_has_window(self):
        watch, writer = Watcher(), Writer()
        writer.permit(1.0, 0.2, watch.sample(**GOOD))
        # A previously granted permit is not instantaneous revocation.
        self.assertTrue(writer.write(1.01, full_write=True))
        writer.permit(1.02, 0.2, watch.sample(**(GOOD | {"poll_mask": select.POLLHUP})))
        self.assertFalse(writer.write(1.03, full_write=True))

    def test_writer_failure_is_terminal(self):
        writer = Writer()
        writer.permit(2.0, 0.2, True)
        self.assertFalse(writer.write(2.01, full_write=False))
        writer.permit(2.02, 0.2, True)
        self.assertFalse(writer.write(2.03, full_write=True))

    def test_invalid_permits_are_terminal(self):
        for duration in (0, -1, 0.501, float("nan")):
            with self.subTest(duration=duration):
                writer = Writer()
                writer.permit(0, duration, True)
                self.assertFalse(writer.write(0, full_write=True))


if __name__ == "__main__":
    unittest.main()
