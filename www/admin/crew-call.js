// The sessions of Crew Call (/sessions/), read with the sign-in this page already has. Used by the GM and Transportation pages.
window.HARTCrewCall = (() => {
  const NONE = "not recorded";
  const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const day = iso => new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric" });

  async function load() {
    try {
      const response = await fetch("/sessions/api.php?a=sessions", { cache: "no-store", credentials: "same-origin" });
      if (!response.ok) throw new Error(response.status === 401 ? "sign in again" : "Crew Call answered " + response.status);
      const data = await response.json();
      if (!data || !Array.isArray(data.sessions)) throw new Error("Crew Call sent no sessions");
      const shown = data.sessions.filter(s => s && /^\d{4}-\d{2}-\d{2}$/.test(s.date) && s.status !== "cancelled");
      return { ok: true, sessions: shown.sort((a, b) => a.date.localeCompare(b.date)) };
    } catch (err) {
      return { ok: false, error: "Sessions not read: " + err.message, sessions: [] };
    }
  }

  // A draft is on the calendar, marked, but it is not the next session until it is opened
  const upcoming = (got, now = today()) => got.sessions.filter(s => s.date >= now);
  const next = (got, now) => upcoming(got, now).find(s => s.status !== "draft") || null;
  const label = s => s.title + (s.status === "draft" ? " (draft)" : "");

  function nextText(got, now) {
    if (!got.ok) return NONE;
    const s = next(got, now);
    return s ? day(s.date) + " · " + s.title : "None planned";
  }

  function repliesText(got, now) {
    const s = got.ok ? next(got, now) : null;
    if (!s) return got.ok ? "None planned" : NONE;
    const n = s.summary;
    return n.yes + " yes" + (n.min_crew ? " of " + n.min_crew + " needed" : "") + " · " + n.maybe + " maybe · " + n.no + " no";
  }

  // The weeks of the month that holds iso, Sunday first, with the days of the months beside it that fill them
  function weeks(iso) {
    const first = new Date(iso.slice(0, 7) + "-01T12:00:00Z");
    const at = new Date(first);
    at.setUTCDate(1 - first.getUTCDay());
    const out = [];
    do {
      const week = [];
      for (let i = 0; i < 7; i++) {
        week.push({ iso: at.toISOString().slice(0, 10), out: at.getUTCMonth() !== first.getUTCMonth() });
        at.setUTCDate(at.getUTCDate() + 1);
      }
      out.push(week);
    } while (at.getUTCMonth() === first.getUTCMonth());
    return out;
  }

  return { load, today, day, upcoming, next, label, nextText, repliesText, weeks };
})();
