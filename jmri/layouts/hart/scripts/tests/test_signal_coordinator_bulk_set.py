"""signal_coordinator.py: the bulk SML set and the failures that must still release (docs/ctc/HART_DIGICON_SYSTEM.md)."""

from __future__ import annotations

import unittest

from sigcoord_fixture import T0, FakeLogic, SequencesBase, _Dest, _Latch, _List, _Sleeps


class Sequences(SequencesBase):
    # --- bulk SML set ----------------------------------------------------------------------

    def test_bulk_set_flips_only_the_pairs_that_differ(self) -> None:
        logic = self.two_dests()
        self.c._shutting_down = True  # runs on this thread, no layout hop
        self.real_bulk(False)
        self.assertEqual(logic.enabled, {"Mast 8RA": False, "Mast 9RA": False})
        self.assertIn("SML pairs disabled (1)", self.out.getvalue())
        self.real_bulk(True)
        self.assertEqual(logic.enabled, {"Mast 8RA": True, "Mast 9RA": True})
        self.assertIn("SML pairs enabled (2)", self.out.getvalue())
        self.real_bulk(True)
        self.assertIn("SML pairs enabled (0)", self.out.getvalue())

    def test_bulk_set_skips_a_source_or_pair_that_fails(self) -> None:
        good = self.two_dests()

        class Broken:
            def getDestinationList(self):
                raise RuntimeError("no list")

        class NoDests:
            def getDestinationList(self):
                return None

        class Empty:
            def getDestinationList(self):
                return _List([])

        bad_pair = FakeLogic(self.mast, "Mast 1RA", "Mast 2RA")

        def refuse(dest):
            raise RuntimeError("one pair")

        bad_pair.setDisabled = refuse
        self.c._smls = [Broken(), NoDests(), Empty(), bad_pair, good]
        self.c._shutting_down = True
        self.real_bulk(False)
        self.assertEqual(good.enabled, {"Mast 8RA": False, "Mast 9RA": False})
        self.assertIn("getDestinationList: no list", self.out.getvalue())
        self.assertIn("one pair", self.out.getvalue())

    def test_bulk_set_without_the_java_classes_runs_on_the_calling_thread(self) -> None:
        logic = self.two_dests()
        self.real_bulk(False)
        self.assertEqual(logic.enabled, {"Mast 8RA": False, "Mast 9RA": False})
        self.assertIn("SML bulk set fallback", self.out.getvalue())

    def test_bulk_set_on_the_layout_thread_runs_inline(self) -> None:
        ran = self.fake_layout_thread(on_layout=True)
        logic = self.two_dests()
        self.real_bulk(False)
        self.assertEqual((ran, logic.enabled["Mast 8RA"]), ([], False))

    def test_bulk_set_hops_to_the_layout_thread_and_waits_30_seconds(self) -> None:
        ran = self.fake_layout_thread(on_layout=False)
        logic = self.two_dests()
        self.real_bulk(False)
        self.assertEqual((ran, logic.enabled["Mast 8RA"]), ([1], False))
        self.assertEqual(_Latch.made[0].waited, (30, "s"))
        self.assertNotIn("timed out", self.out.getvalue())

    def test_bulk_set_reports_a_timeout_and_does_not_run_it_twice(self) -> None:
        queued = []
        self.fake_layout_thread(
            on_layout=False, times_out=True, run_on_layout=queued.append
        )  # the layout thread is stuck
        logic = self.two_dests()
        self.real_bulk(False)
        self.assertIn("SML bulk set timed out on layout thread", self.out.getvalue())
        self.assertEqual(logic.enabled["Mast 8RA"], True)  # nothing ran on this thread
        self.assertEqual(len(queued), 1)

    def test_bulk_set_falls_back_when_the_hop_fails_before_running(self) -> None:
        def refuse(action):
            raise RuntimeError("no layout thread")

        self.fake_layout_thread(on_layout=False, run_on_layout=refuse)
        logic = self.two_dests()
        self.real_bulk(False)
        self.assertEqual(logic.enabled["Mast 8RA"], False)
        self.assertIn("SML bulk set fallback: no layout thread", self.out.getvalue())

    def test_bulk_set_does_not_repeat_work_that_already_ran(self) -> None:
        def run_then_fail(action):
            action.run()
            raise RuntimeError("late")

        self.fake_layout_thread(on_layout=False, run_on_layout=run_then_fail)
        logic = self.two_dests()
        self.real_bulk(False)
        self.assertEqual(self.out.getvalue().count("SML pairs disabled"), 1)
        self.assertIn("SML bulk set fallback: late", self.out.getvalue())
        self.assertEqual(logic.enabled["Mast 8RA"], False)

    # --- failures that must still unhold the masts and release ---------------------------------

    def test_quit_release_unholds_and_resets_when_the_bulk_set_raises(self) -> None:
        self.own()

        def boom(on):
            raise RuntimeError("layout hung")

        self.c._set_all_digicon_sml_destinations = boom
        self.c._on_jmri_shutdown()
        self.assertFalse(self.mast.held)
        self.assertEqual((self.c._global_enabled, self.c._claim), (False, None))

    def test_disable_that_raises_unholds_and_stays_the_owner(self) -> None:
        self.own()
        self.c._claim = (T0, False)

        def boom(on):
            raise RuntimeError("attach failed")

        self.c._set_all_digicon_sml_destinations = boom
        self.run_disable(True)
        self.assertFalse(self.mast.held)
        self.assertTrue(self.c._global_enabled)
        self.assertEqual(self.c._claim, (T0, False))
        self.assertNotIn(("track/bridge/sml_mode", "disabled", True), self.sent())
        self.assertIn("Disable FAILED", self.out.getvalue())

    def test_disable_aborted_in_the_hold_stays_silent_even_when_the_bulk_set_raises(self) -> None:
        self.own()
        c = self.c

        def boom(on):
            raise RuntimeError("attach failed")

        c._set_all_digicon_sml_destinations = boom
        self.hold_probe(lambda: setattr(c, "_abort_gen", c._abort_gen + 1))
        self.run_disable(True)
        self.assertEqual(self.sent(), [])
        self.assertFalse(self.mast.held)

    def test_timed_out_bulk_set_does_nothing_when_the_layout_thread_gets_to_it(self) -> None:
        # After the 30 s wait gives up, the queued work must not re-check pairs later.
        queued = []
        self.fake_layout_thread(on_layout=False, times_out=True, run_on_layout=queued.append)
        logic = self.two_dests()
        self.real_bulk(False)
        logic.enabled["Mast 8RA"] = True  # another host took Digicon since
        for action in queued:
            action.run()  # the layout thread gets to it late
        self.assertTrue(logic.enabled["Mast 8RA"])

    # --- never two owners: a bulk set that does not fully succeed ---------------------------

    def test_disable_timeout_stays_owner_and_says_enabled_again(self) -> None:
        self.own()
        self.c._claim = (T0, False)
        self.fail_bulk(False)  # the uncheck timed out: pairs may still be on
        self.run_disable(True)
        self.assertEqual(self.bulk, [(False, True), (True, True)])  # best-effort back on
        self.assertTrue(self.logic.enabled["Mast 8RA"])
        self.assertFalse(self.mast.held)
        c = self.c
        self.assertEqual((c._global_enabled, c._claim), (True, (T0, False)))
        self.assertEqual(
            self.sent(),
            [
                ("track/bridge/sml_mode", "enabled", True),
                ("track/bridge/sml_claim", "enabled %s %d" % (c._host, T0), True),
            ],
        )
        self.assertIn("Disable FAILED", self.out.getvalue())
        self.assertEqual((c._busy, c._releasing), (False, False))

    def test_disable_timeout_aborted_in_the_hold_stays_silent(self) -> None:
        self.own()
        c = self.c
        self.fail_bulk(False)
        self.hold_probe(lambda: setattr(c, "_abort_gen", c._abort_gen + 1))
        self.run_disable(True)
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.bulk, [(False, True)])  # no re-enable over the other agent
        self.assertFalse(self.mast.held)

    def test_enable_timeout_backs_out_and_releases_the_claim(self) -> None:
        self.fail_bulk(True)  # check-on timed out, uncheck works
        self.run_enable()
        self.assertEqual([on for on, _ in self.bulk], [True, False])
        self.assertFalse(self.logic.enabled["Mast 8RA"])
        self.assertFalse(self.mast.held)
        c = self.c
        self.assertEqual((c._global_enabled, c._enabling_originator, c._claim), (False, False, None))
        modes = [p for t, p, r in self.sent() if t == "track/bridge/sml_mode"]
        self.assertNotIn("enabled", modes)
        self.assertEqual(modes[-1], "disabled")
        self.assertIn(("track/signalhead/432", "Unheld", True), self.sent())
        self.assertIn("Enable FAILED", self.out.getvalue())

    def test_enable_timeout_that_cannot_back_out_stays_the_one_owner(self) -> None:
        self.fail_bulk(True, False)
        self.run_enable()
        c = self.c
        self.assertTrue(c._global_enabled)
        self.assertIsNotNone(c._claim)
        self.assertFalse(self.mast.held)
        modes = [p for t, p, r in self.sent() if t == "track/bridge/sml_mode"]
        self.assertEqual(modes[-1], "enabled")
        self.assertNotIn("disabled", modes)
        self.assertIn("turning them off FAILED", self.out.getvalue())

    def test_quit_with_a_failed_uncheck_still_releases_and_says_so(self) -> None:
        self.own()
        self.c._claim = (T0, False)
        self.fail_bulk(False)
        self.c._on_jmri_shutdown()
        # JMRI is exiting: Unheld and disabled still go out, the masts are unheld.
        self.assertEqual(
            self.sent(), [("track/signalhead/432", "Unheld", True), ("track/bridge/sml_mode", "disabled", True)]
        )
        self.assertFalse(self.mast.held)
        self.assertEqual(len(_Sleeps.log), 1)  # one Hold wait, no retry to slow the quit
        self.assertTrue(self.c._shutdown_released)
        self.assertEqual((self.c._global_enabled, self.c._claim), (False, None))
        self.assertIn("shutdown FAILED to turn all SML pairs off (still on: Mast 6LB -> Mast 8RA)", self.out.getvalue())

    def test_quit_sends_unheld_and_disabled_before_the_pairs_go_off(self) -> None:
        # A layout hang in the uncheck cannot skip the release.
        self.own()
        c = self.c
        ok_bulk = c._set_all_digicon_sml_destinations
        sent_at_bulk = []
        c._set_all_digicon_sml_destinations = lambda on: sent_at_bulk.append(self.sent()) or ok_bulk(on)
        c._on_jmri_shutdown()
        self.assertEqual(
            sent_at_bulk, [[("track/signalhead/432", "Unheld", True), ("track/bridge/sml_mode", "disabled", True)]]
        )

    def test_quit_snapshot_error_does_not_cancel_the_release(self) -> None:
        self.own()

        def broken():
            raise RuntimeError("snapshot")

        self.c._snapshot_mast_sml_state = broken
        self.c._on_jmri_shutdown()
        self.assertTrue(self.c._shutdown_released)
        self.assertFalse(self.mast.held)
        self.assertFalse(self.c._global_enabled)
        self.assertIn("shutdown snapshot failed: snapshot", self.out.getvalue())

    def test_failed_disable_taken_over_during_the_re_enable_puts_pairs_off(self) -> None:
        self.own()
        c = self.c
        c._claim = (T0, False)
        ok_bulk = c._set_all_digicon_sml_destinations
        calls = []

        def bulk(on):
            calls.append(on)
            if len(calls) == 1:
                return False  # the Disable's uncheck times out
            result = ok_bulk(on)
            if on:
                c._abort_gen += 1  # a rival claim wins while the pairs go back on
            return result

        c._set_all_digicon_sml_destinations = bulk
        self.run_disable(True)
        self.assertEqual(calls, [False, True, False])
        self.assertFalse(self.logic.enabled["Mast 8RA"])
        self.assertFalse(self.mast.held)
        self.assertNotIn(("track/bridge/sml_mode", "enabled", True), self.sent())
        self.assertIn("taken over during the failed Disable", self.out.getvalue())

    def test_failed_disable_owning_with_pairs_off_unhelds_those_heads(self) -> None:
        self.own()
        self.c._claim = (T0, False)
        self.partial_bulk()
        self.run_disable(True)
        sent = self.sent()
        self.assertIn(("track/signalhead/432", "Unheld", True), sent)
        self.assertLess(
            sent.index(("track/signalhead/432", "Unheld", True)), sent.index(("track/bridge/sml_mode", "enabled", True))
        )
        self.assertTrue(self.c._global_enabled)
        self.assertIn("Unheld their heads: Mast 6LB", self.out.getvalue())

    def test_failed_enable_that_stays_owner_unhelds_heads_of_masts_left_off(self) -> None:
        self.partial_bulk()
        self.run_enable()
        sent = self.sent()
        self.assertIn(("track/signalhead/432", "Unheld", True), sent)
        self.assertEqual([p for t, p, r in sent if t == "track/bridge/sml_mode"][-1], "enabled")
        self.assertIn("Unheld their heads: Mast 6LB", self.out.getvalue())

    def test_abort_with_a_failed_uncheck_says_which_pairs_and_retries_once(self) -> None:
        c = self.c
        ok_bulk = c._set_all_digicon_sml_destinations
        calls = []

        def bulk(on):
            calls.append(on)
            return False if len(calls) == 1 else ok_bulk(on)

        c._set_all_digicon_sml_destinations = bulk
        self.own()
        c._abort_in_progress = True
        c._run_abort()
        self.assertEqual(calls, [False, False])
        self.assertIn(
            "abort FAILED to turn all SML pairs off (still on: Mast 6LB -> Mast 8RA) -- retrying once",
            self.out.getvalue(),
        )
        modes = [p for t, p, r in self.sent() if t == "track/bridge/sml_mode"]
        self.assertEqual(modes, ["aborting", "aborted"])

    def test_abort_whose_retry_fails_still_yields(self) -> None:
        self.c._set_all_digicon_sml_destinations = lambda on: False
        self.own()
        self.c._abort_in_progress = True
        self.c._run_abort()
        self.assertIn("abort retry FAILED -- SML pairs still on: Mast 6LB -> Mast 8RA", self.out.getvalue())
        self.assertEqual([p for t, p, r in self.sent() if t == "track/bridge/sml_mode"], ["aborting", "aborted"])

    # --- bulk set result and cancel -----------------------------------------------------------

    def test_bulk_set_returns_true_only_when_every_pair_changed(self) -> None:
        logic = self.two_dests()
        self.c._shutting_down = True
        self.assertIs(self.real_bulk(False), True)

        def refuse(dest):
            raise RuntimeError("one pair")

        logic.setEnabled = refuse
        self.assertIs(self.real_bulk(True), False)
        logic.setEnabled = lambda dest: None  # says yes, changes nothing
        self.assertIs(self.real_bulk(True), False)
        self.assertIn("did not change", self.out.getvalue())

    def test_bulk_set_skips_a_dest_removed_at_flip_time(self) -> None:
        logic = self.two_dests()
        self.c._shutting_down = True

        def removed(dest):
            logic.dests = [d for d in logic.dests if d is not dest]
            raise RuntimeError("no such destination")

        logic.setEnabled = removed
        self.assertIs(self.real_bulk(True), True)
        self.assertIn("SML pair Mast 9RA gone -- skipped", self.out.getvalue())

    def test_fallback_after_queueing_waits_a_second_for_the_running_copy(self) -> None:
        queued = []
        self.fake_layout_thread(on_layout=False, run_on_layout=queued.append)
        _Latch.raise_on = 30  # the 30 s wait is interrupted after the work was queued
        logic = self.two_dests()
        self.assertIs(self.real_bulk(False), True)
        self.assertEqual(_Latch.made[0].waited, (1, "s"))
        self.assertEqual(logic.enabled, {"Mast 8RA": False, "Mast 9RA": False})
        logic.enabled["Mast 8RA"] = True
        queued[0].run()  # cancelled: changes nothing
        self.assertTrue(logic.enabled["Mast 8RA"])

    def test_abort_after_a_failed_uncheck_retries_once_even_after_a_timeout(self) -> None:
        c = self.c
        calls = []

        def bulk(on):
            calls.append(on)
            return False

        c._set_all_digicon_sml_destinations = bulk
        self.own()
        c._abort_in_progress = True
        c._run_abort()
        self.assertEqual(calls, [False, False])
        self.assertIn("abort retry FAILED", self.out.getvalue())
        self.assertEqual([p for t, p, r in self.sent() if t == "track/bridge/sml_mode"], ["aborting", "aborted"])

    def test_bulk_set_counts_only_verified_flips(self) -> None:
        logic = self.two_dests()
        self.c._shutting_down = True
        logic.setEnabled = lambda dest: None
        self.real_bulk(True)
        self.assertIn("SML pairs enabled (0) -- not all", self.out.getvalue())

    def test_bulk_set_walks_a_copy_of_the_destinations(self) -> None:
        logic = self.two_dests()
        logic.enabled["Mast 8RA"] = False
        self.c._shutting_down = True
        set_enabled = logic.setEnabled

        def add_one(dest):
            set_enabled(dest)
            if "Mast 7RA" not in logic.enabled:
                logic.dests.append(_Dest("Mast 7RA"))  # discovery adds a pair meanwhile
                logic.enabled["Mast 7RA"] = False

        logic.setEnabled = add_one
        self.assertIs(self.real_bulk(True), True)
        self.assertFalse(logic.enabled["Mast 7RA"])  # not in this run

    def test_bulk_set_timeout_returns_false(self) -> None:
        self.fake_layout_thread(on_layout=False, times_out=True, run_on_layout=lambda a: None)
        self.two_dests()
        self.assertIs(self.real_bulk(False), False)

    def test_bulk_set_on_the_layout_thread_returns_its_result(self) -> None:
        self.fake_layout_thread(on_layout=True)
        self.two_dests()
        self.assertIs(self.real_bulk(False), True)
        self.fake_layout_thread(on_layout=False)
        self.assertIs(self.real_bulk(True), True)

    def test_cancel_stops_a_bulk_set_that_is_already_running(self) -> None:
        # The layout thread is part-way through when the 30 s wait gives up.
        import threading

        logic = FakeLogic(self.mast, "Mast 1RA", "Mast 2RA", "Mast 3RA")
        self.c._smls = [logic]
        in_flight, go = threading.Event(), threading.Event()
        set_disabled = logic.setDisabled

        def slow(dest):
            set_disabled(dest)
            in_flight.set()
            go.wait(5)

        logic.setDisabled = slow
        workers = []

        def on_layout(action):
            t = threading.Thread(target=action.run)
            workers.append(t)
            t.start()
            in_flight.wait(5)  # the first pair is being flipped

        self.fake_layout_thread(on_layout=False, times_out=True, run_on_layout=on_layout)
        self.assertIs(self.real_bulk(False), False)
        go.set()
        workers[0].join(5)
        self.assertEqual(logic.enabled, {"Mast 1RA": False, "Mast 2RA": True, "Mast 3RA": True})
        self.assertIn("SML bulk set cancelled after 1 pair(s)", self.out.getvalue())

    def test_fallback_cancels_the_queued_copy_before_running_here(self) -> None:
        queued = []

        def queue_then_fail(action):
            queued.append(action)
            raise RuntimeError("await interrupted")

        self.fake_layout_thread(on_layout=False, run_on_layout=queue_then_fail)
        logic = self.two_dests()
        self.assertIs(self.real_bulk(False), True)  # ran here instead
        self.assertIsNone(_Latch.made[0].waited)  # never queued: no wait
        self.assertEqual(logic.enabled, {"Mast 8RA": False, "Mast 9RA": False})
        logic.enabled["Mast 8RA"] = True  # changed since, e.g. another Enable
        queued[0].run()  # the layout thread gets to the queued copy late
        self.assertTrue(logic.enabled["Mast 8RA"])
        self.assertEqual(self.out.getvalue().count("SML pairs disabled"), 1)


if __name__ == "__main__":
    unittest.main()
