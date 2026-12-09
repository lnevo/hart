"""signal_coordinator.py on two hosts racing for Digicon over one broker (docs/ctc/HART_DIGICON_SYSTEM.md)."""

from __future__ import annotations

import contextlib
import io
import unittest

import jmri_fake as jf
from sigcoord_fixture import CLAIM, SCRIPT, SML, T0, FakeLogic


class _Broker:
    """One broker for sml_mode and sml_claim: every host gets every message, in one order.

    A publish is queued; `deliver()` hands each message to every host (the publisher too,
    as a broker echoes to a subscribed client) and keeps the last retained one per topic.
    One order across both topics is what mosquitto does for one client's publishes. A
    sleeping thread lets time pass and delivers what is queued, unless `hold` is set:
    claims made while held are "at once". Nothing here touches a network.
    """

    def __init__(self):
        self.queue, self.log, self.hosts = [], [], []
        self.retained = {}
        self.hold = False
        self.now = T0  # real time; each host adds its own clock skew
        self._delivering = False

    def adapter(self):
        broker = self

        class _Adapter(jf.RecordingAdapter):
            def publish(self, topic, payload, retain=True):
                super().publish(topic, payload, retain)
                if topic in (SML, CLAIM):
                    broker.queue.append((topic, payload, retain))

        return _Adapter()

    def bridge(self, *payloads):
        """The LCOS bridge publishes each payload; each is delivered before the next."""
        for p in payloads:
            self.queue.append((SML, p, p != "query"))
            self.deliver()

    def deliver(self):
        if self._delivering:
            return
        self._delivering = True
        try:
            while self.queue:
                topic, payload, retain = self.queue.pop(0)
                self.log.append(payload)
                if retain:
                    self.retained[topic] = payload
                for host in list(self.hosts):
                    host.notifyMqttMessage(topic, payload)
        finally:
            self._delivering = False

    def sleep(self, ms):
        # While held, the claims are "at once": no delivery and no time passes.
        if not self.hold:
            self.now += ms
            self.deliver()


class TwoHosts(unittest.TestCase):
    """The Pi and Windows each run the coordinator against one shared broker."""

    def setUp(self) -> None:
        import __main__

        saved = getattr(__main__, "digicon_sml_controller", None)

        def restore():
            if saved is not None:
                __main__.digicon_sml_controller = saved

        self.addCleanup(restore)
        self.layout = jf.Layout(mqtt=False)
        self.sc = jf.load_script(SCRIPT, self.layout)
        stack = contextlib.ExitStack()
        stack.enter_context(jf.running(self.layout))
        self.addCleanup(stack.close)
        self.broker = _Broker()
        broker = self.broker

        class BrokerThread(jf.Thread):
            @staticmethod
            def sleep(ms):
                broker.sleep(ms)

            def start(self):
                # An abort takes milliseconds on a host, well inside another host's Hold.
                if type(self.runnable).__name__ == "_Abort":
                    self.runnable.run()
                else:
                    jf.Thread.start(self)

        self.sc["Thread"] = BrokerThread
        jf.Thread.started.clear()
        self.pi = self.host("rpi-jmri")
        self.win = self.host("desk-pc1")

    def host(self, name, skew_ms=0):
        c = self.sc["DigiconMqttSml"]()
        c._host = name
        c._skew_ms = skew_ms
        c._now_ms = lambda: self.broker.now + c._skew_ms
        c.mqtt = self.broker.adapter()
        mast = jf.FakeMast("IF$shsm:basic:one-searchlight(IH432)", "Mast 6LB")
        logic = FakeLogic(mast, "Mast 8RA")
        logic.enabled["Mast 8RA"] = False  # stored Disabled, as the tables are
        c._masts = [mast]
        c._head_to_mast = {"IH432": mast}
        c._sml_by_mast = {mast: logic}
        c._smls = [logic]
        c._set_button_label = lambda: None

        def bulk(on):
            for d in logic.enabled:
                logic.enabled[d] = on
            return True

        c._set_all_digicon_sml_destinations = bulk
        c.logic, c.mast_bean = logic, mast
        self.broker.hosts.append(c)
        return c

    # helpers -----------------------------------------------------------------------------

    def run_named(self, *names):
        """Run the queued threads whose runnable class is named (not threads they start)."""
        for t in [t for t in jf.Thread.started if type(t.runnable).__name__ in names]:
            jf.Thread.started.remove(t)
            t.runnable.run()

    def settle(self):
        self.broker.hold = False
        for _ in range(50):
            self.broker.deliver()
            if not jf.Thread.started and not self.broker.queue:
                return
            jf.Thread.started.pop(0).runnable.run()
        self.fail("hosts did not settle")

    def boot(self, *hosts):
        for c in hosts:
            c._boot_hold_sml_off()
            c._schedule_boot_check()

    def owners(self):
        return [c for c in (self.pi, self.win) if c._global_enabled]

    def assert_one_owner(self, who):
        self.assertEqual([c._host for c in self.owners()], [who._host])
        other = self.win if who is self.pi else self.pi
        self.assertTrue(all(who.logic.enabled.values()))
        self.assertFalse(any(other.logic.enabled.values()))
        self.assertFalse(other._enabling_originator)
        self.assertIsNone(other._claim)
        self.assertFalse(other.mast_bean.held)
        self.assertFalse(who.mast_bean.held)
        self.assertEqual(self.broker.retained[SML], "enabled")
        self.assertEqual(self.broker.retained[CLAIM].split()[:2], ["enabled", who._host])

    def stale(self, c, claim):
        """What a host reads at subscribe: the bare retained word, then the claim."""
        c.notifyMqttMessage(SML, claim.split()[0])
        c.notifyMqttMessage(CLAIM, claim)

    def claims_at_once(self, *hosts):
        """Boot the hosts so each claims before it hears the other."""
        self.broker.hold = True
        self.boot(*hosts)
        self.run_named("_Boot")
        self.assertEqual(sum(1 for t, p, _ in self.broker.queue if t == CLAIM), len(hosts))
        self.settle()

    # payload -------------------------------------------------------------------------------

    def test_enabling_and_enabled_carry_host_and_stamp(self) -> None:
        self.boot(self.pi)
        self.settle()
        stamp = T0 + 1000  # after the boot read wait
        self.assertIn("enabling rpi-jmri %d" % stamp, self.broker.log)
        self.assertEqual(self.broker.retained[CLAIM], "enabled rpi-jmri %d" % stamp)
        self.assertEqual(self.broker.retained[SML], "enabled")

    def test_sml_mode_payloads_stay_the_bridge_words(self) -> None:
        # The LCOS bridge compares the whole sml_mode payload; it never sees sml_claim.
        self.claims_at_once(self.pi, self.win)
        for c in (self.pi, self.win):
            for t, p, r in c.mqtt.published:
                if t == SML:
                    self.assertIn(p, ("enabling", "enabled", "aborting", "aborted", "disabling", "disabled", "query"))
        # The bare word goes out before the claim, so an idle host stands back first.
        pi = [(t, p.split()[0]) for t, p, r in self.pi.mqtt.published]
        self.assertEqual(pi[:2], [(SML, "enabling"), (CLAIM, "enabling")])

    def test_parse_old_and_new_payloads(self) -> None:
        parse = self.sc["_parse_claim"]
        self.assertEqual(parse("enabled"), ("enabled", None, None, False))
        self.assertEqual(parse(" Enabled "), ("enabled", None, None, False))
        self.assertEqual(parse("enabling rpi-jmri 5 force"), ("enabling", "rpi-jmri", 5, True))
        self.assertEqual(parse("enabled RPi-JMRI 5"), ("enabled", "rpi-jmri", 5, False))
        self.assertEqual(parse("enabled rpi-jmri x"), ("enabled", None, None, False))
        self.assertEqual(parse(""), ("", None, None, False))

    def test_host_token(self) -> None:
        tok = self.sc["_host_token"]
        self.assertEqual(tok("RPi-JMRI.local"), "rpi-jmri")
        self.assertEqual(tok("DESK PC1"), "desk-pc1")
        self.assertEqual(tok(""), "unknown")
        self.assertEqual(tok(None), "unknown")

    # simultaneous boot -----------------------------------------------------------------------

    def test_simultaneous_boot_tie_goes_to_the_first_host_name(self) -> None:
        self.claims_at_once(self.pi, self.win)
        self.assert_one_owner(self.win)  # same millisecond: "desk-pc1" < "rpi-jmri"

    def test_simultaneous_boot_earlier_stamp_wins(self) -> None:
        self.pi._skew_ms = -3  # the Pi's clock reads 3 ms earlier
        self.claims_at_once(self.win, self.pi)
        self.assert_one_owner(self.pi)

    def test_loser_cancels_its_hold_without_turning_pairs_on(self) -> None:
        # #704: another host's enabling during this host's Hold stops the hand-off.
        self.claims_at_once(self.pi, self.win)
        pi_sent = [p.split()[0] for t, p, r in self.pi.mqtt.published if t == SML]
        self.assertEqual(pi_sent, ["enabling"])  # no enabled, no aborting
        self.assertEqual(self.pi.logic.enabled, {"Mast 8RA": False})

    def test_own_announced_echo_is_not_a_rival(self) -> None:
        # #704 known gap: once announced, a later enabling was taken as this host's echo.
        self.boot(self.pi)
        self.run_named("_Boot")
        self.broker.deliver()  # own echo: keep taking
        self.assertIsNotNone(self.pi._claim)
        self.win._skew_ms = -50  # a rival claim with an earlier stamp, before enabled
        self.win._enter_enabled(force=True, from_boot=True)
        self.settle()
        self.assert_one_owner(self.win)

    # skewed clocks -----------------------------------------------------------------------------

    def test_skewed_clocks_still_give_one_owner(self) -> None:
        for skew in (-120000, -5000, -1, 0, 1, 5000, 120000):
            with self.subTest(skew=skew):
                self.setUp()
                self.pi._skew_ms = skew
                self.claims_at_once(self.pi, self.win)
                self.assert_one_owner(self.pi if skew < 0 else self.win)

    def test_owner_yields_to_an_earlier_stamp_that_came_late(self) -> None:
        # The Windows clock runs 10 s behind; it claims after the Pi already owns (its probe
        # missed the ACK). Its stamp is earlier, so the Pi stands down: still one owner.
        self.boot(self.pi)
        self.settle()
        self.assert_one_owner(self.pi)
        self.win._skew_ms = -10000
        self.win._probe_and_confirm_override = lambda: "ok"
        self.win._enter_enabled(force=False, from_boot=False)
        self.settle()
        self.assert_one_owner(self.win)

    def test_owner_keeps_against_a_later_stamp_and_says_so(self) -> None:
        self.boot(self.pi)
        self.settle()
        self.win._probe_and_confirm_override = lambda: "ok"
        self.win._enter_enabled(force=False, from_boot=False)
        self.settle()
        self.assert_one_owner(self.pi)
        self.assertEqual(self.broker.log[-1].split()[:2], ["enabled", "rpi-jmri"])

    def test_force_override_still_takes_over(self) -> None:
        self.boot(self.pi)
        self.settle()
        self.win._probe_and_confirm_override = lambda: "force"
        self.win._enter_enabled(force=False, from_boot=False)
        self.settle()
        self.assert_one_owner(self.win)
        self.assertIn("enabling desk-pc1 %d force" % self.win._claim[0], self.broker.log)
        self.assertIn("aborted", self.broker.log)

    # one host late ---------------------------------------------------------------------------------

    def test_late_host_sees_enabled_and_stays_disabled(self) -> None:
        self.boot(self.pi)
        self.settle()
        self.stale(self.win, self.broker.retained[CLAIM])  # the retained values at subscribe
        self.boot(self.win)
        self.settle()
        self.assert_one_owner(self.pi)

    def test_late_host_during_the_claim_stays_disabled(self) -> None:
        self.boot(self.pi)
        self.run_named("_Boot")  # the Pi claimed; its Hold has not run yet
        self.broker.deliver()
        self.boot(self.win)
        self.settle()
        self.assert_one_owner(self.pi)

    def test_claim_heard_between_boot_read_and_claim(self) -> None:
        # Windows' boot thread reads the mode and claims as one step under the claim lock, so
        # a Pi claim landing then is either heard first (no claim) or compared after.
        self.boot(self.pi, self.win)
        self.run_named("_Boot")
        self.settle()
        self.assertEqual(len(self.owners()), 1)

    # bridge release ------------------------------------------------------------------------------

    def test_bridge_release_with_both_hosts_idle_gives_one_owner(self) -> None:
        # Power cut: both boot on the stale retained enabled; nobody answers the bridge.
        for c in (self.pi, self.win):
            self.stale(c, "enabled rpi-jmri %d" % (T0 - 60000))
        self.boot(self.win)
        self.settle()
        self.assertEqual(self.owners(), [])
        self.broker.bridge("query", "disabling", "disabled")
        self.settle()
        self.assert_one_owner(self.win)  # both claimed at the same ms on "disabled"

    def test_bridge_query_during_the_race(self) -> None:
        self.broker.hold = True
        self.boot(self.pi, self.win)
        self.run_named("_Boot")
        self.broker.queue.append((SML, "query", False))
        self.settle()
        self.assert_one_owner(self.win)

    # old retained payloads ------------------------------------------------------------------------

    def test_old_retained_enabled_keeps_both_hosts_disabled_until_the_bridge_releases(self) -> None:
        for c in (self.pi, self.win):
            c.notifyMqttMessage(SML, "enabled")  # retained from before the deploy
        self.assertEqual(self.pi._retained_mode, "enabled")
        self.boot(self.pi, self.win)
        self.settle()
        self.assertEqual(self.owners(), [])
        self.broker.bridge("query", "disabling", "disabled")
        self.settle()
        self.assertEqual(len(self.owners()), 1)

    def test_old_retained_enabling_is_not_a_rival_for_a_claimant(self) -> None:
        self.boot(self.pi)
        self.run_named("_Boot")
        self.pi.notifyMqttMessage(SML, "enabling")  # no host: from before the deploy
        self.pi.notifyMqttMessage(SML, "enabled")
        self.settle()
        self.assert_one_owner(self.pi)

    def test_own_stale_enabled_lets_this_host_take_at_boot(self) -> None:
        # The Pi died while owning; its own retained enabled is not another host's.
        self.stale(self.pi, "enabled rpi-jmri %d" % (T0 - 60000))
        self.boot(self.pi)
        self.settle()
        self.assert_one_owner(self.pi)

    def test_other_hosts_stale_enabled_keeps_boot_disabled(self) -> None:
        self.stale(self.pi, "enabled desk-pc1 %d" % (T0 - 60000))
        self.boot(self.pi)
        self.settle()
        self.assertEqual(self.owners(), [])

    # stored-Enabled tables -----------------------------------------------------------------------

    def test_stored_dests_claim_beats_a_stale_retained_claim(self) -> None:
        c = self.pi
        c.logic.enabled["Mast 8RA"] = True
        c._stamp_claim(force=True)  # start() stamps before subscribe
        self.stale(c, "enabling desk-pc1 %d" % (T0 - 1000))  # stale, not forced
        self.assertIsNotNone(c._claim)
        c._announce_enabling("stored dests", force=True)
        c._schedule_enabled_after_enabling()
        self.settle()
        self.assert_one_owner(c)

    def test_two_stored_dests_boots_give_one_owner(self) -> None:
        self.win._skew_ms = -1
        for c in (self.pi, self.win):
            c.logic.enabled["Mast 8RA"] = True
            c._announce_enabling("stored dests", force=True)
            c._schedule_enabled_after_enabling()
        self.settle()
        self.assert_one_owner(self.win)

    def test_forced_owner_is_ranked_the_same_on_both_hosts(self) -> None:
        # Review: the owner ranked itself as forced while its enabled dropped " force", so
        # the other host saw a larger key and both kept taking.
        self.boot(self.pi)
        self.settle()
        self.win._probe_and_confirm_override = lambda: "force"
        self.win._enter_enabled(force=False, from_boot=False)
        self.settle()
        self.assert_one_owner(self.win)
        self.assertTrue(self.broker.retained[CLAIM].endswith(" force"))
        self.pi._skew_ms = -5000  # a normal take with an earlier stamp, probe missed
        self.pi._probe_and_confirm_override = lambda: "ok"
        n = len(self.broker.log)
        self.pi._enter_enabled(force=False, from_boot=False)
        self.settle()
        self.assert_one_owner(self.win)
        self.assertLess(len(self.broker.log) - n, 10)  # no endless re-announce

    def test_no_enabled_without_a_claim(self) -> None:
        self.pi._publish_mode("enabled")
        self.assertEqual(self.pi.mqtt.published, [])

    def test_quit_release_failure_clears_releasing(self) -> None:
        self.boot(self.pi)
        self.settle()

        def boom(on):
            raise RuntimeError("layout")

        self.pi._set_all_digicon_sml_destinations = boom
        with self.assertRaises(RuntimeError):
            self.pi._release_on_quit()
        self.assertFalse(self.pi._releasing)

    def test_owner_disabling_yields_to_a_later_claim(self) -> None:
        self.boot(self.pi)
        self.settle()
        self.pi._enter_disabled(release=True)
        disable = jf.Thread.started.pop(0)
        self.win._probe_and_confirm_override = lambda: "ok"
        self.win._enter_enabled(force=False, from_boot=False)
        self.broker.hold = True
        self.run_named("_Run")  # Windows claims (its Hold sleeps without delivery)
        self.broker.hold = False
        disable.runnable.run()  # the Pi's Disable hears the claim during its Hold
        self.settle()
        self.assertEqual([c._host for c in self.owners()], ["desk-pc1"])
        self.assertNotEqual(self.broker.retained[SML], "disabled")

    # a bulk set that fails ---------------------------------------------------------------------

    def uncheck_fails(self, c):
        """The host's uncheck times out: its pairs stay on and the bulk set says False."""
        on_only = c._set_all_digicon_sml_destinations
        c._set_all_digicon_sml_destinations = lambda on: on_only(on) if on else False

    def test_failed_disable_keeps_one_owner(self) -> None:
        self.boot(self.pi)
        self.settle()
        self.stale(self.win, self.broker.retained[CLAIM])
        self.boot(self.win)
        self.settle()
        self.uncheck_fails(self.pi)
        self.pi._enter_disabled(release=True)
        self.settle()
        self.assert_one_owner(self.pi)
        self.assertNotIn("disabled", self.broker.log)

    def test_rival_claim_during_a_failed_disable_gets_no_enabled_back(self) -> None:
        self.boot(self.pi)
        self.settle()
        pi = self.pi
        ok_bulk = pi._set_all_digicon_sml_destinations
        calls = []

        def bulk(on):
            calls.append(on)
            if len(calls) == 1:
                return False  # the Disable's uncheck times out, pairs still on
            result = ok_bulk(on)
            if on and calls.count(True) == 1:
                # Windows force-claims while the Pi puts its pairs back on.
                pi.notifyMqttMessage(SML, "enabling")
                pi.notifyMqttMessage(CLAIM, "enabling desk-pc1 %d force" % T0)
            return result

        pi._set_all_digicon_sml_destinations = bulk
        n = len(pi.mqtt.published)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pi._enter_disabled(release=True)
            self.settle()
        self.assertIn("taken over during the failed Disable -- pairs off", out.getvalue())
        self.assertFalse(pi._global_enabled)
        self.assertIsNone(pi._claim)
        self.assertFalse(any(pi.logic.enabled.values()))
        self.assertFalse(pi.mast_bean.held)
        later = [p for t, p, r in pi.mqtt.published[n:] if t == SML]
        self.assertNotIn("enabled", later)
        self.assertIn("aborted", later)


if __name__ == "__main__":
    unittest.main()
