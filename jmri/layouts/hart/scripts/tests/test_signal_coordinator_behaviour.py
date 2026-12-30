"""signal_coordinator.py behaviour (jmri/scripts), run against an in-memory JMRI (jmri_fake).

Covers the decisions that reach the field: when the Digicon hand-off sends a head SET or
Unheld, when a field report repaints a head and mast, and how sml_mode messages are
answered. The MQTT adapter only records; nothing reaches a broker.
"""

from __future__ import annotations

import sys
import types
import unittest

import jmri_fake as jf
from sigcoord_fixture import CLAIM, SCRIPT, SML, T0, CoordinatorBase, FakeLogic, H, _QueuedSwing, _Space


class Coordinator(CoordinatorBase):
    # --- topic names and LCOS signal ids --------------------------------------------

    def test_topic_leaf_is_packed_digits(self) -> None:
        f = self.sc["_topic_suffix"]
        self.assertEqual(f("IH432"), "432")
        self.assertEqual(f("ih1047"), "1047")
        self.assertEqual(f("IH9990x"), "IH9990x")

    def test_lcos_signal_ids(self) -> None:
        f = self.sc["_packed_is_lcos_signal"]
        self.assertTrue(f("432"))  # node 4, signal UID 32
        self.assertTrue(f("1047"))  # node 10 (octal-legal), UID 47
        self.assertFalse(f("431"))  # UID 31 is below the signal range
        self.assertFalse(f("448"))  # UID 48 is a crossing
        self.assertFalse(f("832"))  # node 8 is not octal
        self.assertFalse(f("x32"))
        self.assertTrue(self.sc["_is_lcos_ih_sys"]("IH432"))
        self.assertFalse(self.sc["_is_lcos_ih_sys"]("IH9990"))

    def test_heads_named_on_a_mast(self) -> None:
        mast = jf.FakeMast("IF$shsm:aar-1946:two-searchlight(IH440)(IH441)")
        self.assertEqual(self.sc["_head_names_on_mast"](mast), ["IH440", "IH441"])

    def test_appearance_names(self) -> None:
        # JMRI's names are the standard; the LCOS firmware's FlashRed tokens are accepted too.
        f = self.sc["_appearance_constant"]
        self.assertEqual(f("Flashing Red"), H.FLASHRED)
        self.assertEqual(f("Flashing Lunar"), H.FLASHLUNAR)
        self.assertEqual(f("FlashRed"), H.FLASHRED)
        self.assertEqual(f("flashyellow"), H.FLASHYELLOW)
        self.assertEqual(f("off"), H.DARK)
        self.assertIsNone(f("Purple"))

    def test_flashing_set_uses_the_jmri_name(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.head.appearance = H.FLASHRED
        self.c._publish_head_set(self.head)
        self.assertEqual(self.sent(), [("track/signalhead/432", "Flashing Red", True)])

    def test_field_report_in_jmri_spelling_paints_the_head(self) -> None:
        self.enroll()
        self.c.notifyMqttMessage("track/signalmast/432", "Flashing Yellow")
        self.assertEqual(self.head.appearance, H.FLASHYELLOW)

    def test_loading_without_mqtt_sends_nothing(self) -> None:
        self.assertIsNone(self.sc["controller"].mqtt)
        self.assertEqual(self.layout.adapter.published, [])

    # --- enrolment from field reports -----------------------------------------------

    def test_signalmast_report_enrols_the_head(self) -> None:
        self.c.notifyMqttMessage("track/signalmast/432", "Stop")
        self.assertIn("IH432", self.c.mqtt_wanted)

    def test_channel_relative_topic_enrols_too(self) -> None:
        self.c.notifyMqttMessage("signalmast/432", "Stop")
        self.assertIn("IH432", self.c.mqtt_wanted)

    def test_signalhead_topics_never_enrol(self) -> None:
        self.c.notifyMqttMessage("track/signalhead/432", "Green")
        self.assertEqual(self.c.mqtt_wanted, set())

    def test_non_signal_ids_and_missing_beans_are_skipped(self) -> None:
        self.c.notifyMqttMessage("track/signalmast/431", "Stop")
        self.c.notifyMqttMessage("track/signalmast/433", "Stop")  # LCOS id, but no IH433 bean
        self.assertEqual(self.c.mqtt_wanted, set())

    # --- field reports repaint head and mast when the field owns them ---------------

    def test_field_report_paints_head_and_mast(self) -> None:
        self.enroll()
        self.c.notifyMqttMessage("track/signalmast/432", "Approach;Held")
        self.assertEqual(self.head.appearance, H.YELLOW)
        self.assertEqual(self.mast.aspect, "Approach")
        self.assertTrue(self.mast.held)
        self.c.notifyMqttMessage("track/signalmast/432", "clear;unheld")
        self.assertEqual((self.head.appearance, self.mast.aspect, self.mast.held), (H.GREEN, "Clear", False))
        self.assertEqual(self.sent(), [])

    def test_field_report_ignored_while_digicon_owns(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.c.notifyMqttMessage("track/signalmast/432", "Approach")
        self.assertEqual(self.head.appearance, H.GREEN)
        self.assertEqual(self.mast.aspect, "Stop")

    # --- Digicon SET and Unheld -----------------------------------------------------

    def test_set_only_when_digicon_owns(self) -> None:
        self.enroll()
        self.c._publish_head_set(self.head)
        self.assertEqual(self.sent(), [])  # global SML Disabled: the field owns
        self.own_by_sml()
        self.c._publish_head_set(self.head)
        self.assertEqual(self.sent(), [("track/signalhead/432", "Green", True)])

    def test_unchanged_set_is_not_repeated_unless_forced(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.c._publish_head_set(self.head)
        self.c._publish_head_set(self.head)
        self.assertEqual(len(self.sent()), 1)
        self.c._publish_head_set(self.head, force=True)
        self.assertEqual(len(self.sent()), 2)

    def test_unenrolled_head_is_never_set(self) -> None:
        self.own_by_sml()
        self.c._publish_head_set(self.head)
        self.assertEqual(self.sent(), [])

    def test_unchecking_a_destination_unhelds_once(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.logic.enabled["Mast 8RA"] = False
        self.c._on_sml_property(self.logic)
        self.c._on_sml_property(self.logic)
        self.assertEqual(self.sent(), [("track/signalhead/432", "Unheld", True)])
        self.c._publish_head_set(self.head)  # field owns this source now
        self.assertEqual(len(self.sent()), 1)

    def test_unheld_is_sent_once_per_head(self) -> None:
        self.enroll()
        self.c._publish_unheld(self.head)
        self.c._publish_unheld(self.head)
        self.assertEqual(self.sent(), [("track/signalhead/432", "Unheld", True)])

    def test_rechecking_a_destination_sets_again(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.logic.enabled["Mast 8RA"] = False
        self.c._on_sml_property(self.logic)
        self.logic.enabled["Mast 8RA"] = True
        self.c._on_sml_property(self.logic)
        self.assertEqual(self.sent()[-1], ("track/signalhead/432", "Green", True))

    def test_appearance_change_sets_through_the_listener(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.head.appearance = H.RED

        class Event:
            propertyName, source = "Appearance", self.head

        self.c.propertyChange(Event())
        self.assertEqual(self.sent(), [("track/signalhead/432", "Red", True)])

    # --- sml_mode ---------------------------------------------------------------------

    def test_query_is_answered_only_while_owning(self) -> None:
        self.c._host = "rpi-jmri"
        self.c.notifyMqttMessage("track/bridge/sml_mode", "query")
        self.assertEqual(self.sent(), [])
        self.c._global_enabled = True
        self.c._claim = (T0, False)
        self.c.notifyMqttMessage("track/bridge/sml_mode", "query")
        self.assertEqual(
            self.sent(),
            [("track/bridge/sml_mode", "enabled", True), ("track/bridge/sml_claim", "enabled rpi-jmri %d" % T0, True)],
        )

    def test_enable_probe_query_is_not_retained(self) -> None:
        # A retained "query" would replace the retained mode on the broker and replay to every
        # later subscriber. JMRI's two-argument publish retains, so the flag must be False.
        self.c._retained_mode = None
        self.assertEqual(self.c._probe_and_confirm_override(), "ok")
        self.assertEqual(self.sent(), [("track/bridge/sml_mode", "query", False)])
        self.assertFalse(self.c._probe_active)

    def test_own_probe_is_not_answered(self) -> None:
        self.c._global_enabled = True
        self.c._probe_active = True
        self.c._retained_mode = "enabled"
        self.c.notifyMqttMessage("bridge/sml_mode", "query")
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.c._retained_mode, "enabled")

    def test_another_agents_enabling_aborts_without_unheld(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
        jf.run_threads()
        self.assertEqual(
            self.sent(), [("track/bridge/sml_mode", "aborting", True), ("track/bridge/sml_mode", "aborted", True)]
        )
        self.assertEqual(self.bulk, [False])
        self.assertFalse(self.c._global_enabled)

    def test_own_enabling_does_not_abort(self) -> None:
        self.c._host = "rpi-jmri"
        self.c._stamp_claim()
        jf.Thread.started.clear()
        self.c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
        self.c.notifyMqttMessage("track/bridge/sml_claim", "enabling rpi-jmri %d" % self.c._claim[0])
        self.assertEqual(jf.Thread.started, [])  # no abort worker
        self.assertEqual(self.bulk, [])
        self.assertTrue(self.c._enabling_originator)
        self.assertEqual(self.sent(), [])

    # --- abort runs off the MQTT callback thread ---------------------------------------

    def test_abort_does_not_wait_on_the_mqtt_thread(self) -> None:
        # The bulk uncheck waits on the layout thread; on JMRI's one MQTT callback thread that
        # wait stalls every inbound message, so the abort work goes to a worker thread.
        self.enroll()
        self.own_by_sml()
        jf.Thread.started.clear()
        self.c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.bulk, [])
        self.assertEqual(len(jf.Thread.started), 1)
        self.assertFalse(self.c._global_enabled)  # stops SET at once
        # A second enabling or a query while the abort is queued: no second abort, no ACK.
        self.c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
        self.c.notifyMqttMessage("track/bridge/sml_mode", "query")
        self.assertEqual(len(jf.Thread.started), 1)
        self.assertEqual(self.sent(), [])
        jf.run_threads()
        self.assertEqual(
            self.sent(), [("track/bridge/sml_mode", "aborting", True), ("track/bridge/sml_mode", "aborted", True)]
        )
        self.assertEqual(self.bulk, [False])

    # --- abort during a running Disable or Enable worker -------------------------------

    def test_abort_during_disable_keeps_the_controller_busy(self) -> None:
        self.enroll()
        self.own_by_sml()
        jf.Thread.started.clear()
        self.c._enter_disabled(release=True)
        disable_worker = jf.Thread.started.pop(0)
        self.c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
        jf.run_threads()  # the abort finishes while the Disable worker is still in its Hold
        self.c._on_toggle()  # operator click: must wait for the Disable worker
        self.assertEqual(jf.Thread.started, [])
        self.adapter.published.clear()
        disable_worker.runnable.run()
        # Another agent owns Digicon now: no Unheld of its heads, no disabled over its enabling.
        self.assertEqual(self.sent(), [])
        self.assertFalse(self.mast.held)
        self.c._on_toggle()
        self.assertEqual(len(jf.Thread.started), 1)  # free again once the worker ends

    def test_abort_during_enable_probe_does_not_take(self) -> None:
        self.enroll()
        c = self.c

        def probe():
            c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
            jf.run_threads()
            return "ok"

        c._probe_and_confirm_override = probe
        jf.Thread.started.clear()
        c._enter_enabled(force=False, from_boot=False)
        jf.run_threads()
        self.assertNotIn(("track/bridge/sml_mode", "enabled", True), self.sent())
        self.assertNotIn(True, self.bulk)
        self.assertFalse(c._global_enabled)
        self.assertFalse(c._enabling_originator)
        self.assertFalse(self.mast.held)

    def test_abort_during_override_dialog_sends_no_enabling(self) -> None:
        self.enroll()
        c = self.c

        def probe():
            c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
            jf.run_threads()
            return "force"  # the operator answers Yes after the other agent began taking

        c._probe_and_confirm_override = probe
        jf.Thread.started.clear()
        c._enter_enabled(force=False, from_boot=False)
        jf.run_threads()
        self.assertNotIn(("track/bridge/sml_mode", "enabling", True), self.sent())
        self.assertFalse(c._enabling_originator)
        self.assertFalse(c._should_ack_sml_alive())

    def test_abort_while_unheld_goes_out_stops_the_disable(self) -> None:
        self.enroll()
        self.own_by_sml()
        c = self.c
        record = self.adapter.publish

        def publish(topic, payload, retain=True):
            record(topic, payload, retain)
            if payload == "Unheld":
                c._abort_gen += 1  # another agent's enabling lands mid-burst

        self.adapter.publish = publish
        jf.Thread.started.clear()
        c._enter_disabled(release=True)
        jf.run_threads()
        self.assertEqual(self.sent(), [("track/signalhead/432", "Unheld", True)])

    def test_quit_release_stands_down_after_an_abort_in_its_hold(self) -> None:
        self.enroll()
        self.own_by_sml()
        c = self.c

        class AbortingThread(jf.Thread):
            @staticmethod
            def sleep(ms):
                c._abort_gen += 1

        self.sc["Thread"] = AbortingThread
        c._on_jmri_shutdown()
        self.assertEqual(self.sent(), [])
        self.assertFalse(self.mast.held)

    def test_abort_leaves_the_button_to_a_running_worker(self) -> None:
        labels = []
        self.c._set_button_label = lambda: labels.append(1)
        self.c._busy = True  # a Disable worker is in its Hold
        self.c.notifyMqttMessage("track/bridge/sml_mode", "enabling")
        jf.run_threads()
        self.assertEqual(labels, [])

    # --- stale retained enabled -----------------------------------------------------------

    def test_bridge_release_with_a_probe_query_between(self) -> None:
        taken = self.take_calls()
        self.logic.enabled["Mast 8RA"] = False
        for mode in ("enabled", "query", "disabling", "query", "disabled"):
            self.c.notifyMqttMessage("track/bridge/sml_mode", mode)
        self.assertEqual(taken, [(True, True)])

    def take_calls(self):
        taken = []
        self.c._enter_enabled = lambda force, from_boot: taken.append((force, from_boot))
        return taken

    def test_bridge_release_of_a_stale_enabled_lets_an_idle_host_take(self) -> None:
        # Power cut: both hosts boot, read the stale retained enabled and stay Disabled. The
        # bridge finds no owner (query, then disabling, then disabled); an idle host takes.
        taken = self.take_calls()
        self.logic.enabled["Mast 8RA"] = False  # boot held the dests off
        for mode in ("enabled", "query", "disabling", "disabled"):
            self.c.notifyMqttMessage("track/bridge/sml_mode", mode)
        self.assertEqual(taken, [(True, True)])
        self.assertEqual(self.sent(), [])

    def test_operator_disable_elsewhere_is_not_taken_over(self) -> None:
        taken = self.take_calls()
        self.logic.enabled["Mast 8RA"] = False
        for mode in ("enabled", "disabled"):
            self.c.notifyMqttMessage("track/bridge/sml_mode", mode)
        self.assertEqual(taken, [])

    def test_bridge_release_while_busy_or_booting_is_left_alone(self) -> None:
        taken = self.take_calls()
        self.logic.enabled["Mast 8RA"] = False
        for attr in ("_busy", "_boot_pending", "_shutting_down", "_enabling_originator"):
            setattr(self.c, attr, True)
            self.c.notifyMqttMessage("track/bridge/sml_mode", "disabling")
            self.c.notifyMqttMessage("track/bridge/sml_mode", "disabled")
            setattr(self.c, attr, False)
        self.assertEqual(taken, [])

    # --- second run of the script -------------------------------------------------------

    def load_running(self):
        """Load the script with MQTT and a main window, as Start Up does."""
        self.layout.memo = jf.FakeMemo(self.layout.adapter)
        if self.layout.button_space is None:
            self.layout.button_space = _Space()
        self.env = jf.load_script(SCRIPT, self.layout)
        return self.env["controller"]

    def test_second_run_detaches_the_first(self) -> None:
        first = self.load_running()
        second = self.load_running()
        self.assertIsNot(first, second)
        space = self.layout.button_space
        self.assertNotIn(first, self.mast.listeners)
        self.assertIn(second, self.mast.listeners)
        gone = {t for t, l in self.layout.adapter.unsubscribed if l is first}
        self.assertEqual(
            gone, {"track/bridge/sml_mode", "track/bridge/sml_claim", "track/signalmast/#", "track/signalhead/#"}
        )
        self.assertFalse([t for t, l in self.layout.adapter.unsubscribed if l is second])
        self.assertEqual([t._controller for t in self.layout.shutdown.tasks], [second])
        self.assertEqual(len(space.frame.listeners), 1)
        # The one visible button drives the new instance.
        self.assertEqual(space.components, [second._button])
        clicks = []
        second._on_toggle = lambda: clicks.append(1)
        space.components[0].click()
        self.assertEqual(clicks, [1])
        # The old instance no longer acts on a quit.
        self.assertTrue(first._shutdown_released)

    def test_button_left_by_an_older_run_is_replaced(self) -> None:
        # A run without the detach step left its button on the strip.
        space = _Space()
        stale = jf.FakeButton("SML Enabled")
        space.add(stale)
        self.layout.button_space = space
        c = self.load_running()
        self.assertEqual(space.components, [c._button])

    def test_detached_controllers_button_retry_does_nothing(self) -> None:
        space = _Space()
        self.layout.button_space = space
        self.c._button = jf.FakeButton("SML Disabled")
        self.c._shutting_down = True  # what _detach_controller sets
        jf.Thread.started.clear()
        self.c._add_toggle_button(attempt=1)
        jf.run_threads()
        self.assertEqual(space.components, [])

    def test_quit_task_releases_its_own_controller(self) -> None:
        c = self.load_running()
        task = self.layout.shutdown.tasks[0]
        calls = []
        c._on_jmri_shutdown = lambda: calls.append(1)
        self.env["controller"] = None  # the script's global may name a later run's controller
        task.call()
        self.assertEqual(calls, [1])

    # --- Swing thread ----------------------------------------------------------------------

    def test_window_close_releases_off_the_swing_thread(self) -> None:
        self.enroll()
        self.own_by_sml()
        self.layout.button_space = _Space()
        self.c._add_quit_window_hook()
        jf.Thread.started.clear()
        self.c._set_all_digicon_sml_destinations = lambda on: True
        self.layout.button_space.frame.listeners[0].windowClosing(None)
        self.assertEqual(self.sent(), [])  # the 3 s Hold does not run on the Swing thread
        self.assertEqual(len(jf.Thread.started), 1)
        jf.run_threads()
        self.assertEqual(self.sent()[-1], ("track/bridge/sml_mode", "disabled", True))
        n = len(self.sent())
        self.c._on_jmri_shutdown()  # the ShutDownTask after it: already released
        self.assertEqual(len(self.sent()), n)

    def test_button_is_changed_only_on_the_swing_thread(self) -> None:
        self.sc["SwingUtilities"] = _QueuedSwing
        self.addCleanup(_QueuedSwing.queue.clear)
        for start in (
            lambda: self.c._enter_enabled(force=True, from_boot=True),
            lambda: self.c._enter_disabled(release=False),
        ):
            self.c._busy = False
            self.c._button = jf.FakeButton("SML Disabled")
            start()
            self.assertTrue(self.c._button.enabled)  # not touched from this thread
            _QueuedSwing.drain()
            self.assertFalse(self.c._button.enabled)

    # --- boot -------------------------------------------------------------------------

    def boot(self, retained):
        taken = []
        self.c._enter_enabled = lambda force, from_boot: taken.append((force, from_boot))
        self.c._retained_mode = retained
        jf.Thread.started.clear()
        self.c._schedule_boot_check()
        jf.run_threads()
        return taken

    def test_boot_takes_digicon_when_nobody_owns_it(self) -> None:
        for mode in (None, "disabled", "query", "disabling"):
            self.assertEqual(self.boot(mode), [(True, True)], mode)

    def test_boot_stays_disabled_when_another_agent_owns_it(self) -> None:
        for mode in ("enabled", "enabling", "aborting", "aborted"):
            self.assertEqual(self.boot(mode), [], mode)
            self.assertFalse(self.c._global_enabled)
        self.assertEqual(self.sent(), [])

    def test_boot_check_skipped_while_shutting_down(self) -> None:
        self.c._shutting_down = True
        self.assertEqual(self.boot(None), [])

    # --- re-run on the owning host -------------------------------------------------------

    def test_rerun_on_the_owning_host_keeps_digicon_quietly(self) -> None:
        # A re-run while this host owns Digicon finds the dests on. It keeps ownership with the
        # same claim: no stored-Enabled popup, no enabling, no Hold.
        layout_logic = FakeLogic(self.mast, "Mast 8RA")
        layout_logic.enabled["Mast 8RA"] = False  # stored Disabled; the first run takes
        real = self.layout.instance
        manager = types.SimpleNamespace(getSignalMastLogicList=lambda: [layout_logic])
        self.layout.instance = lambda cls: (
            manager if getattr(cls, "__name__", "") == "SignalMastLogicManager" else real(cls)
        )
        first = self.load_running()
        jf.run_threads()
        first._claim = (T0, False)
        first._global_enabled = True
        layout_logic.enabled["Mast 8RA"] = True  # the earlier run left the dests on
        self.layout.adapter.published.clear()
        second = self.load_running()
        jf.run_threads()
        self.assertTrue(second._global_enabled)
        self.assertEqual(second._claim, (T0, False))
        self.assertEqual(second._host, first._host)
        sent = [p for t, p, r in self.layout.adapter.published if t in (SML, CLAIM)]
        self.assertEqual(sent, [])
        self.assertFalse(self.mast.held)

    def test_rerun_on_an_idle_host_boots_as_before(self) -> None:
        first = self.load_running()  # still in its boot read: not owning
        self.assertIsNone(self.sc["_owned_claim"](first))
        self.assertIsNone(self.sc["_owned_claim"](object()))  # a controller from an older copy


class Routing(CoordinatorBase):
    """Which handler a topic reaches, the Signals lamp sensor and the stored-Enabled warning."""

    def test_sml_mode_and_claim_topics_full_and_channel_relative(self) -> None:
        calls: list[tuple[str, str]] = []
        self.c._on_sml_mode = lambda m: calls.append(("mode", m))
        self.c._on_sml_claim = lambda m: calls.append(("claim", m))
        for topic in ("track/bridge/sml_mode", "bridge/sml_mode", "sml_mode"):
            self.c.notifyMqttMessage(topic, " enabled ")
        for topic in ("track/bridge/sml_claim", "bridge/sml_claim"):
            self.c.notifyMqttMessage(topic, "pi 1")
        self.assertEqual(calls, [("mode", "enabled")] * 3 + [("claim", "pi 1")] * 2)

    def test_signals_lamp_sensor_follows_global_enabled(self) -> None:
        sensor = self.layout.sensors.add(jf.FakeSensor(self.sc["SML_MODE_SENSOR"]))
        for enabled, state in ((True, jf.Sensor.ACTIVE), (False, jf.Sensor.INACTIVE)):
            self.c._global_enabled = enabled
            self.c._sync_sml_mode_sensor()
            self.assertEqual(sensor.state, state)

    def test_a_panel_stored_enabled_warns_with_its_sources(self) -> None:
        shown: list[str] = []
        swing = sys.modules["jmri.util.swing"]
        self.addCleanup(setattr, swing, "JmriJOptionPane", swing.JmriJOptionPane)
        swing.JmriJOptionPane = types.SimpleNamespace(
            WARNING_MESSAGE=2, showMessageDialog=lambda parent, msg, title, kind: shown.append(msg)
        )
        self.assertTrue(self.c._warn_if_stored_sml_enabled())
        self.assertIn("1 destination(s) on 1 source(s)", shown[0])
        self.assertIn("Mast 6LB", shown[0])
        self.logic.setDisabled(self.logic.dests[0])
        self.assertFalse(self.c._warn_if_stored_sml_enabled())
        self.assertEqual(len(shown), 1)

    def test_disabling_then_disabled_is_a_bridge_release(self) -> None:
        self.c._bridge_release_pending = False
        self.assertFalse(self.c._note_sml_mode("disabling"))
        self.assertTrue(self.c._bridge_release_pending)
        self.assertTrue(self.c._note_sml_mode("disabled"))
        self.assertFalse(self.c._bridge_release_pending)

    def test_the_probe_query_keeps_the_retained_mode(self) -> None:
        self.c._probe_active = True
        for word in ("enabled", "query", "bogus"):
            self.c._note_sml_mode(word)
            self.assertEqual(self.c._retained_mode, "enabled")

    def test_an_unreadable_logic_makes_the_field_own_its_mast(self) -> None:
        def gone() -> None:
            raise RuntimeError("list gone")

        self.logic.getDestinationList = lambda: types.SimpleNamespace(isEmpty=lambda: False, iterator=gone)
        self.c._global_enabled = True
        self.c._source_field_owned = {}
        self.assertTrue(self.c._field_owns_mast(self.mast))


if __name__ == "__main__":
    unittest.main()
