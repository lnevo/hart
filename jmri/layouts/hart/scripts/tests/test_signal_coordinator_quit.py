"""signal_coordinator.py: hold, wait, then act on quit, Disable and Enable (docs/ctc/HART_DIGICON_SYSTEM.md)."""

from __future__ import annotations

import types
import unittest

import jmri_fake as jf
from sigcoord_fixture import H, T0, SequencesBase, _Sleeps, _Space


class Sequences(SequencesBase):
    """Hold, wait, then act: the Enable, Disable and quit releases, and the bulk SML set."""

    # --- quit ----------------------------------------------------------------------------

    def test_quit_holds_waits_then_unhelds_and_disables(self) -> None:
        self.own()
        self.c._on_jmri_shutdown()
        self.assertEqual(_Sleeps.log, [(self.sc["HOLD_WAIT_MS"], (True, [], []))])
        self.assertEqual(
            self.sent(), [("track/signalhead/432", "Unheld", True), ("track/bridge/sml_mode", "disabled", True)]
        )
        self.assertEqual(self.bulk, [(False, True)])  # pairs off while still held
        self.assertFalse(self.mast.held)
        c = self.c
        self.assertEqual((c._global_enabled, c._enabling_originator, c._claim), (False, False, None))
        self.assertEqual((c._busy, c._releasing, c._shutting_down, c._shutdown_released), (False, False, True, True))

    def test_hold_wait_is_three_seconds(self) -> None:
        self.assertEqual(self.sc["HOLD_WAIT_MS"], 3000)

    def test_quit_skips_when_digicon_is_not_enabled(self) -> None:
        self.enroll()
        self.logic.enabled["Mast 8RA"] = False
        self.c._on_jmri_shutdown()
        self.assertEqual((self.sent(), _Sleeps.log, self.bulk), ([], [], []))
        self.assertTrue(self.c._shutdown_released)
        self.assertIn("shutdown skip (SML not enabled)", self.out.getvalue())

    def test_quit_skips_while_another_agent_is_taking_digicon(self) -> None:
        self.own()
        self.c._abort_in_progress = True
        self.c._on_jmri_shutdown()
        self.assertEqual((self.sent(), _Sleeps.log, self.bulk), ([], [], []))
        self.assertTrue(self.c._shutdown_released)

    def test_quit_runs_once_for_the_window_and_the_shutdown_task(self) -> None:
        self.own()
        self.c._on_jmri_shutdown()
        n = len(self.sent())
        self.c._on_jmri_shutdown()
        self.assertEqual((len(self.sent()), len(_Sleeps.log)), (n, 1))

    def test_a_quit_release_failing_after_disabled_is_printed_and_not_repeated(self) -> None:
        self.own()

        def boom(on):
            raise RuntimeError("layout hung")

        self.c._set_all_digicon_sml_destinations = boom
        self.c._on_jmri_shutdown()
        self.assertIn("shutdown task failed: layout hung", self.out.getvalue())
        # disabled went out before the uncheck failed: the release is done.
        self.assertEqual((self.c._busy, self.c._releasing, self.c._shutdown_released), (False, False, True))
        self.assertFalse(self.mast.held)
        before = list(self.sent())
        self.assertEqual(before[-1], ("track/bridge/sml_mode", "disabled", True))
        self.c._on_jmri_shutdown()  # the second caller (window close or ShutDownTask)
        self.assertEqual(self.sent(), before)
        self.assertEqual(len(_Sleeps.log), 1)

    def test_a_quit_release_failing_before_disabled_can_be_retried(self) -> None:
        self.own()
        publish_unheld = self.c._publish_unheld

        def boom(head):
            raise RuntimeError("mqtt gone")

        self.c._publish_unheld = boom
        self.c._on_jmri_shutdown()
        self.assertIn("shutdown task failed: mqtt gone", self.out.getvalue())
        self.assertFalse(self.c._shutdown_released)
        self.assertEqual(self.sent(), [])
        self.c._publish_unheld = publish_unheld
        self.c._on_jmri_shutdown()
        self.assertTrue(self.c._shutdown_released)
        self.assertEqual(
            self.sent(), [("track/signalhead/432", "Unheld", True), ("track/bridge/sml_mode", "disabled", True)]
        )

    def test_no_head_set_after_disabled_on_quit_even_when_the_uncheck_fails(self) -> None:
        self.own()
        self.c._claim = (T0, False)
        c, head = self.c, self.head

        class Event:
            propertyName, source = "Appearance", head

        def repaint(appearance):
            head.appearance = appearance
            c.propertyChange(Event())

        def bulk(on):
            repaint(H.YELLOW)  # the uncheck fires listeners on the layout thread
            return False  # and fails: pairs still on

        c._set_all_digicon_sml_destinations = bulk
        set_held = self.mast.setHeld

        def held(value):
            set_held(value)
            if not value:
                repaint(H.GREEN)  # unholding repaints the head

        self.mast.setHeld = held
        c._on_jmri_shutdown()
        sent = self.sent()
        after = sent[sent.index(("track/bridge/sml_mode", "disabled", True)) + 1 :]
        self.assertEqual([x for x in after if x[0] == "track/signalhead/432"], [])
        self.assertEqual((c._global_enabled, c._claim), (False, None))

    def test_quit_release_goes_on_when_a_mast_cannot_hold(self) -> None:
        self.own()

        def broken(value):
            raise RuntimeError("no hold")

        self.mast.setHeld = broken
        self.c._on_jmri_shutdown()
        self.assertEqual(self.sent()[-1], ("track/bridge/sml_mode", "disabled", True))

    def test_shutdown_task_call_and_run_both_ask_the_controller(self) -> None:
        c = self.c
        task = self.sc["DigiconSmlQuitTask"]("Digicon SML quit")
        task._controller = c
        calls = []
        c._on_jmri_shutdown = lambda: calls.append(1)
        self.assertTrue(task.call())
        task.run()
        self.assertEqual(calls, [1, 1])

        def boom():
            raise RuntimeError("gone")

        c._on_jmri_shutdown = boom
        self.assertTrue(task.call())  # a failing release never stops JMRI quitting
        task.run()
        self.assertIn("ShutDownTask call failed: gone", self.out.getvalue())
        self.assertIn("ShutDownTask run failed: gone", self.out.getvalue())

    def test_shutdown_task_without_its_own_controller_uses_the_global(self) -> None:
        calls = []
        self.sc["controller"] = types.SimpleNamespace(_on_jmri_shutdown=lambda: calls.append(1))
        task = self.sc["DigiconSmlQuitTask"]("Digicon SML quit")
        task.call()
        self.assertEqual(calls, [1])

    def test_registering_the_task_and_the_window_hook(self) -> None:
        self.layout.button_space = _Space()
        self.c._register_shutdown_task()
        self.assertEqual(self.layout.shutdown.tasks, [self.c._shutdown_task])
        self.assertIs(self.c._shutdown_task._controller, self.c)
        self.assertEqual(len(self.layout.button_space.frame.listeners), 1)
        self.assertIs(self.c._close_frame, self.layout.button_space.frame)

    def test_window_closing_starts_the_quit_worker_without_sleeping_inline(self) -> None:
        self.own()
        self.layout.button_space = _Space()
        self.c._add_quit_window_hook()
        jf.Thread.started.clear()
        self.layout.button_space.frame.listeners[0].windowClosing(None)
        self.assertEqual(len(jf.Thread.started), 1)
        self.assertEqual((_Sleeps.log, self.sent()), ([], []))
        jf.run_threads()
        self.assertEqual(len(_Sleeps.log), 1)
        self.assertEqual(self.sent()[-1], ("track/bridge/sml_mode", "disabled", True))

    def test_no_main_window_means_no_close_hook(self) -> None:
        self.layout.button_space = None
        self.c._add_quit_window_hook()
        self.assertIsNone(self.c._close_frame)
        self.assertIn("no main frame", self.out.getvalue())

    # --- Disable --------------------------------------------------------------------------

    def test_disable_holds_waits_pairs_off_unhelds_then_publishes_disabled(self) -> None:
        self.own()
        self.run_disable(True)
        self.assertEqual(_Sleeps.log, [(self.sc["HOLD_WAIT_MS"], (True, [], []))])
        self.assertEqual(self.bulk, [(False, True)])
        self.assertEqual(
            self.sent(), [("track/signalhead/432", "Unheld", True), ("track/bridge/sml_mode", "disabled", True)]
        )
        self.assertFalse(self.mast.held)
        self.assertFalse(self.c._global_enabled)
        self.assertEqual((self.c._busy, self.c._releasing), (False, False))

    def test_disable_without_release_sends_no_unheld(self) -> None:
        self.own()
        self.run_disable(False)
        self.assertEqual(self.sent(), [("track/bridge/sml_mode", "disabled", True)])

    def test_disable_aborted_in_the_hold_sends_nothing(self) -> None:
        self.own()
        c = self.c
        self.hold_probe(lambda: setattr(c, "_abort_gen", c._abort_gen + 1))
        self.run_disable(True)
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.bulk, [(False, True)])  # pairs still go off, then the abort is seen
        self.assertFalse(self.mast.held)
        self.assertIn("aborted during Disable", self.out.getvalue())

    def test_disable_is_ignored_while_a_worker_runs(self) -> None:
        self.own()
        self.c._busy = True
        self.c._enter_disabled(release=True)
        self.assertEqual(jf.Thread.started, [])

    # --- Enable ---------------------------------------------------------------------------

    def test_enable_holds_waits_pairs_on_then_publishes_enabled(self) -> None:
        self.run_enable()
        self.assertEqual(_Sleeps.log[0][0], self.sc["HOLD_WAIT_MS"])
        self.assertTrue(_Sleeps.log[0][1][0])  # held during the wait
        self.assertEqual(self.bulk, [(True, True)])  # pairs go on while still held
        self.assertFalse(self.mast.held)
        self.assertTrue(self.c._global_enabled)
        self.assertIn(("track/bridge/sml_mode", "enabled", True), self.sent())
        self.assertEqual((self.c._busy, self.c._enabling_originator), (False, False))

    def test_enable_loses_to_a_claim_dropped_in_the_hold(self) -> None:
        c = self.c
        self.hold_probe(lambda: setattr(c, "_claim", None))
        self.run_enable()
        self.assertEqual(self.bulk, [])
        self.assertFalse(c._global_enabled)
        self.assertFalse(self.mast.held)
        self.assertNotIn(("track/bridge/sml_mode", "enabled", True), self.sent())

    def test_enable_aborted_in_the_hold_leaves_the_pairs(self) -> None:
        c = self.c
        self.hold_probe(lambda: setattr(c, "_abort_gen", c._abort_gen + 1))
        self.run_enable()
        self.assertEqual(self.bulk, [])
        self.assertFalse(c._global_enabled)
        self.assertFalse(c._enabling_originator)
        self.assertFalse(self.mast.held)

    def test_enable_taken_over_while_the_pairs_go_on_puts_them_off(self) -> None:
        c = self.c
        record = c._set_all_digicon_sml_destinations

        def bulk(on):
            if on:
                c._abort_gen += 1
            return record(on)

        c._set_all_digicon_sml_destinations = bulk
        self.run_enable()
        self.assertEqual([on for on, _ in self.bulk], [True, False])
        self.assertFalse(self.mast.held)
        self.assertNotIn(("track/bridge/sml_mode", "enabled", True), self.sent())

    def test_enable_does_nothing_while_busy_or_shutting_down(self) -> None:
        self.enroll()
        for attr in ("_busy", "_shutting_down"):
            setattr(self.c, attr, True)
            self.c._enter_enabled(force=True, from_boot=True)
            setattr(self.c, attr, False)
        self.assertEqual((jf.Thread.started, self.sent(), _Sleeps.log), ([], [], []))

    def test_enable_resume_without_its_claim_takes_nothing(self) -> None:
        self.enroll()
        self.c._enter_enabled(force=True, from_boot=True, resume=True)
        self.assertEqual(jf.Thread.started, [])
        self.assertIn("enabling lost to another host", self.out.getvalue())

    def test_enable_after_a_shutdown_began_is_skipped_in_the_worker(self) -> None:
        self.enroll()
        self.c._enter_enabled(force=True, from_boot=True)
        self.c._shutting_down = True
        jf.run_threads()
        self.assertEqual((_Sleeps.log, self.bulk), ([], []))


if __name__ == "__main__":
    unittest.main()
