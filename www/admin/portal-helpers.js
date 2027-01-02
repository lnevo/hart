/* The portal helpers both the admin pages and the status portal use, on window.Portal. The status build puts this
   file at the head of the portal's shared/portal.js, which adds the rest (factory/status/build.py). */
(function () {
  'use strict';
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const blank = v => v == null || v === '';

  // ---- dates: local "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM[:SS]" strings; '' for a missing value ----
  const short = d => (d ? `${+d.slice(8, 10)} ${MON[+d.slice(5, 7) - 1]}` : '');
  const dayLabel = d => {
    if (!d) return '';
    const [y, m, dd] = d.slice(0, 10).split('-');
    return new Date(+y, m - 1, +dd).toLocaleDateString('en-US', { weekday: 'short' }) + ' ' + short(d);
  };
  const hm = t => (t && t.length > 10 ? t.slice(11, 16) : '');
  const ms = t => new Date(t.length == 10 ? t + 'T00:00' : t).getTime();
  const when = t => (t ? `${dayLabel(t)} ${hm(t)}`.trim() : '');

  // ---- numbers ----
  const f1 = v => (blank(v) ? '—' : (+v).toFixed(+v >= 100 ? 0 : 1));
  const mb = v => (blank(v) ? '—' : +v >= 1024 ? (+v / 1024).toFixed(+v >= 10240 ? 0 : 1) + ' GB' : Math.round(+v) + ' MB');

  // ---- how old the data is ----
  const STALE_MIN = 15;  // the network data changes every 5 min, the rest every minute; past this the Mac has stopped sending
  /** Minutes since `ts`. */
  const ageMin = ts => (Date.now() - ms(ts)) / 60000;
  const ageText = m => (m < 90 ? `${Math.round(m)} min` : m < 48 * 60 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} days`);
  /** Is the sample at `ts` too old to show live status colors? */
  const stale = ts => ageMin(ts) > STALE_MIN;
  /** A status class, or "idle" when the data is stale: an old green must not read as healthy now. */
  const live = (status, ts) => (stale(ts) ? 'idle' : status || 'idle');
  const REPO = 'https://github.com/lnevo/hart';

  window.Portal = { esc, blank, short, dayLabel, hm, ms, when, ageText, f1, mb, STALE_MIN, ageMin, stale, live, REPO };
})();
