# jobkit.py - what the movers (step_runner.py, distance_runner.py, pass_runner.py, move_to.py, stop_test.py) share, run
# inside the Pi's JMRI (Jython 2.7). make_job.py pastes it in front of the runner, after the
# settings, the way it pastes liverule.py; nothing is imported. Needs LOGF (log file path) from
# the settings.
#
# Safety, for every runner that uses it and never to be loosened:
#   * the loco is stopped only with its own throttle at speed 0 (end_job); no e-stop,
#     no track power, no turnouts, no CV or programmer calls
#   * a guard sensor (found by user or system name) that is missing or already ACTIVE stops the
#     run before the loco moves
#   * /tmp/speedrun.active is held by claim() and removed by end_job() only by the run that
#     made it
#
# Names the runner may use: L, NAMES, reg, why, ab, own, hit, claim, scan, check_guards,
# request_throttle, guard_hit, end_job, _guarded, TL, and for route runners route_sensor, last, state, lock, HOOK,
# SL, wait, pause.
# Never runs: the names make_job.py puts in front of this file (its settings), listed for pyflakes
# (ruff's undefined-name rule) so a misspelt name fails the check. job_settings stands for the settings.
if False:
    from job_settings import LOGF, NOT_ROUTE, ORDER
import time, threading, os, java, jmri
f = open(LOGF, "a")
def L(m): f.write("%.3f %s\n" % (time.time(), m)); f.flush()
def _guarded(what, fn):
    """Call fn(); a Java or Python error is logged as "<what> failed <error>" and not raised, so
    the stop sequence in end_job reaches every step. True when fn returned."""
    try: fn(); return True
    except java.lang.Throwable as e: L("%s failed %s" % (what, e))
    except Exception as e: L("%s failed %s" % (what, e))
    return False
# JMRI sensor states: UNKNOWN 1, ACTIVE 2, INACTIVE 4, INCONSISTENT 8
NAMES = {1: "UNKNOWN", 2: "ACTIVE", 4: "INACTIVE", 8: "INCONSISTENT"}
reg = []; why = [""]; ab = threading.Event(); own = [False]; hit = [""]
class TL(jmri.ThrottleListener):
    # gave_up: the caller stopped waiting; a throttle that arrives later is released at once
    def __init__(self): self.t = None; self.ev = threading.Event(); self.err = None; self.gave_up = False; self.lk = threading.Lock()
    def notifyThrottleFound(self, t):
        self.lk.acquire()
        try:
            late = self.gave_up
            if not late: self.t = t; self.ev.set()
        finally:
            self.lk.release()
        if late and _guarded("late release", lambda: t.release(self)): L("late throttle released")
    def notifyFailedThrottleRequest(self, a, r): self.err = "fail %s" % r; self.ev.set()
    def notifyDecisionRequired(self, a, d): self.err = "decision %s" % d; self.ev.set()
    def notifyStealThrottleRequired(self, a): self.err = "steal"; self.ev.set()
def claim():
    """Take /tmp/speedrun.active, or say why not."""
    if os.path.exists("/tmp/speedrun.active"): why[0] = "another runner is active"; return False
    a = open("/tmp/speedrun.active", "w"); a.write(LOGF); a.close(); own[0] = True
    return True
def guard_hit(name):
    """A guard sensor lit: remember the first one and end the run."""
    hit[0] = hit[0] or name
    why[0] = why[0] or ("guard " + name)
    ab.set()
def scan(guard, extra, want, factory):
    """Find sensors by user or system name and listen to them. One listener per bean:
    factory(name, isg, bean) with name = the user name (else the system name), isg = the bean
    is a guard under either name. A bean is listened to when it is a guard, is in extra, or
    want(user name) is true. Returns {given name: bean} for every guard and extra name found."""
    found = {}
    for s in jmri.InstanceManager.sensorManagerInstance().getNamedBeanSet():
        un = s.getUserName() or ""; sn = s.getSystemName()
        isg = (un in guard) or (sn in guard)
        isx = (un in extra) or (sn in extra)
        for n in list(guard) + list(extra):
            if n == un or n == sn: found[n] = s
        if isg or isx or want(un):
            l = factory(un or sn, isg, s); s.addPropertyChangeListener(l); reg.append((s, l))
    return found
def check_guards(guard, found):
    """Every guard found and not lit; logs NO GUARD for an empty list."""
    for g in guard:
        if g not in found: why[0] = "guard sensor not found: " + g; return False
        if found[g].getKnownState() == 2: why[0] = "guard already ACTIVE: " + g; return False
    if not guard: L("NO GUARD")
    return True
def request_throttle(rid):
    """The throttle of roster entry rid, or None (why says so: roster entry or no throttle)."""
    re = jmri.jmrit.roster.Roster.getDefault().getEntryForId(rid)
    if re is None: why[0] = "roster entry not found: " + rid; return None, None
    tl = TL(); jmri.InstanceManager.throttleManagerInstance().requestThrottle(re, tl, False); tl.ev.wait(10)
    tl.lk.acquire()
    try:
        if tl.t is None: tl.gave_up = True
    finally:
        tl.lk.release()
    if tl.t is None:
        L("NO THROTTLE %s" % tl.err); why[0] = why[0] or "no throttle"; return None, tl
    return tl.t, tl
# NOT_ROUTE (a setting of the route runners' jobs: the guard_only blocks of route_blocks.csv): sensors on no route that
# a route runner listens to only as guards (scan always listens to a guard), never as route sensors.
def route_sensor(un):
    """True for a block sensor (user name "BS ...") a route runner listens to: any but NOT_ROUTE."""
    return un.startswith("BS ") and un not in NOT_ROUTE
# Route sensor listener, shared by the three runners that measure along a route (step_runner,
# distance_runner, pass_runner); each sets HOOK[0] = fn(name, epoch) for a sensor that just
# went ACTIVE (it runs under `lock`, so it must not take it). Needs ORDER (the route's sensors).
last = [time.time()]      # epoch of the last route sensor lighting (the stall timer)
state = {}; lock = threading.Lock(); HOOK = [None]
class SL(java.beans.PropertyChangeListener):
    # n: the name the route and the log use (the user name when there is one); isg: this bean
    # is a guard, whichever name the guard was given by
    def __init__(self, n, isg): self.n = n; self.isg = isg
    def propertyChange(self, e):
        if e.getPropertyName() != "KnownState": return
        st = e.getNewValue(); now = time.time()
        lock.acquire()   # the log order is the order events were fed; a STEP line cannot interleave
        try:
            L("SENS %s %s" % (self.n, NAMES.get(st, "STATE%s" % st)))
            # only a route sensor lighting counts as progress for the stall timer
            if st == 2 and self.n in ORDER: last[0] = now
            if self.isg and st == 2: guard_hit(self.n)
            if st == 2 and state.get(self.n) != 2 and HOOK[0] is not None: HOOK[0](self.n, now)
            state[self.n] = st   # every state counts, so UNKNOWN between two ACTIVEs is a new ACTIVE
        finally:
            lock.release()
def wait(cond, stall):
    """Poll until cond() is true. Returns "ok", "abort" (guard, kill flag) or "stall" (no route
    sensor lit for stall seconds)."""
    while not cond():
        if ab.is_set(): return "abort"
        if os.path.exists("/tmp/speedrun.kill"): why[0] = "killed"; return "abort"
        if time.time() - last[0] > stall: return "stall"
        time.sleep(0.1)
    return "ok"
def pause(secs, stall):
    """wait() for secs seconds."""
    t1 = time.time() + secs
    return wait(lambda: time.time() >= t1, stall)
def _hold(secs):
    """Sleep secs, but False at once on a guard abort or the kill flag (why says which)."""
    t1 = time.time() + secs
    while time.time() < t1:
        if ab.is_set(): return False
        if os.path.exists("/tmp/speedrun.kill"): why[0] = "killed"; return False
        time.sleep(0.1)
    return True
def set_direction(t, fwd):
    """Set the direction and check that it holds. On the CS-105 (JMRI OlcbThrottle) the train
    node reports its current speed and direction a moment after the throttle is handed over,
    and that report overwrites the throttle's direction; a direction set straight away is lost
    and the loco runs the way it last ran (seen on CSX 2121 and CSX 2738). So wait
    for that report, then set it and require two reads 1 s apart to agree, up to 3 tries.
    False (why says so) if it never holds, or on a guard abort or the kill flag."""
    if not _hold(DIR_SETTLE_S): return False
    want = "forward" if fwd else "reverse"
    for i in range(3):
        t.setIsForward(fwd)
        if not _hold(1.0): return False
        ok = bool(t.getIsForward()) == bool(fwd)
        if ok:
            if not _hold(1.0): return False
            ok = bool(t.getIsForward()) == bool(fwd)
        if ok:
            L("DIR %s held" % want); return True
        L("DIR %s lost, try %d" % (want, i + 1))
    why[0] = why[0] or "direction %s did not hold" % want
    return False
DIR_SETTLE_S = 3.0
def end_job(t, tl, funcs):
    """The end of every run: STOP line, 1. speed 0 on the loco's own throttle, 2. every
    function off except F0 (left as it is), 3. throttle released, then listeners removed, marker removed, END.
    F0 (lights) stays on: a loco with little draw at rest (CSX 2738, no sound) reads free with
    its lights off, and the block it stands in goes dark."""
    L("STOP " + why[0])
    if t is not None:
        if _guarded("speed 0", lambda: t.setSpeedSetting(0.0)): L("speed 0")
        for fn in funcs:
            if fn == 0: L("F0 not switched off"); continue
            if _guarded("F%d off" % fn, lambda: getattr(t, "setF%d" % fn)(False)): L("F%d off" % fn)
        if _guarded("release", lambda: t.release(tl)): L("throttle released")
    for s, l in reg:
        _guarded("listener removal", lambda: s.removePropertyChangeListener(l))
    if own[0]:
        # a marker left behind makes the next runner refuse ("another runner is active")
        try: os.remove("/tmp/speedrun.active")
        except OSError as e: L("marker removal failed %s" % e)
    L("END")
