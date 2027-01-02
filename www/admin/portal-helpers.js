/* The helpers and the time-series chart both the admin pages and the status portal use, on window.Portal. The status build puts this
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

  /** target/rel for a link that leaves the site; the portal's portal.js has its own. */
  const out = h => (String(h).startsWith('http') ? ' target="_blank" rel="noopener"' : '');

  // ---- charts ----
  const niceTop = v => { const step = v > 1000 ? 500 : v > 200 ? 100 : v > 50 ? 25 : 10; return Math.max(step, Math.ceil(v / step) * step); };
  const pct = (vals, p) => { const s = vals.slice().sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(s.length * p))]; };

  /**
   * One time-series chart, drawn at the element's real pixel width (so labels stay legible on a phone) and redrawn
   * on resize. opts: {rows, x0, x1, height, unit, axis (a y axis title in place of unit), series:[{key, color, label}], kind:'line'|'bars', step, top, loss, tip, empty}
   *  - line: one series as an area + line, the y scale capped near the 98th percentile; capped hours get a ▲ mark.
   *    Two or more series: a line each in its own colour on one shared scale, with a key above; gap (ms) breaks a
   *    series' line where its samples are further apart than that.
   *  - bars: series stacked per step (first at the bottom); step is the ms one bar covers, an hour by default.
   *  - top: a fixed top for the y scale (100 for a percentage). It replaces the 98th-percentile cap for every series;
   *    a point above it is drawn at the top with a ▲ above it, so pass the cap in the tip text too.
   *  - mark: {at, label}: a dashed horizontal line at that value, labelled at the right (e.g. 100 'full').
   *  - loss: row key whose value > 0 marks the hour with a red tick on the axis (100 % = solid).
   *  - tip(row): HTML for the hover box.
   */
  function chart(el, opts) {
    const draw = () => {
      const W = Math.max(280, el.clientWidth || 600), H = opts.height || 150, narrow = W < 560;
      const pad = { l: narrow ? 34 : 44, r: 8, t: 14, b: 22 };
      const rows = opts.rows.filter(r => ms(r.t) >= opts.x0 && ms(r.t) <= opts.x1);
      const span = Math.max(3600e3, opts.x1 - opts.x0), X = t => pad.l + (ms(t) - opts.x0) / span * (W - pad.l - pad.r);
      const keys = opts.series.map(s => s.key);
      const tot = r => keys.reduce((a, k) => a + (r[k] || 0), 0);
      const vals = rows.flatMap(r => (opts.kind === 'bars' ? [tot(r)] : keys.map(k => r[k]))).filter(v => v != null);
      if (!vals.length) { el.innerHTML = `<p class="note">${esc(opts.empty || 'No data yet.')}</p>`; return; }
      const max = Math.max(...vals), p98 = pct(vals, 0.98);
      const top = opts.top || niceTop(opts.kind === 'line' && max > 1.6 * p98 ? p98 * 1.15 : max);
      const Y = v => pad.t + (1 - Math.min(v, top) / top) * (H - pad.b - pad.t);
      let g = '';
      [0, top / 2, top].forEach(v => {
        g += `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${pad.l - 5}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
      });
      if (opts.mark && opts.mark.at <= top) {
        const my = Y(opts.mark.at);
        g += `<line class="mark" x1="${pad.l}" x2="${W - pad.r}" y1="${my}" y2="${my}"/><text x="${W - pad.r - 2}" y="${my - 3}" text-anchor="end" class="marklabel">${esc(opts.mark.label || opts.mark.at)}</text>`;
      }
      g += opts.axis  // a longer axis title starts at the axis and runs right, where there is room
        ? `<text x="${pad.l}" y="${pad.t - 4}" text-anchor="start" class="unit">${esc(opts.axis)}</text>`
        : `<text x="${pad.l - 5}" y="${pad.t - 4}" text-anchor="end" class="unit">${esc(opts.unit)}</text>`;
      const xAt = t => pad.l + (t - opts.x0) / span * (W - pad.l - pad.r);
      if (span <= 2 * 864e5) {  // a short span (a project page): hour ticks, every 1 to 12 hours to fit
        const hs = [1, 2, 3, 6, 12].find(h => span / (h * 3600e3) <= W / 70) || 12;
        const d = new Date(opts.x0); d.setMinutes(0, 0, 0);
        for (; d.getTime() <= opts.x1; d.setHours(d.getHours() + 1)) {
          const t = d.getTime(); if (t < opts.x0 || d.getHours() % hs) continue;
          g += `<line class="grid" x1="${xAt(t)}" x2="${xAt(t)}" y1="${pad.t}" y2="${H - pad.b}" stroke-dasharray="2 4"/>`;
          g += `<text x="${xAt(t)}" y="${H - 6}" text-anchor="middle">${String(d.getHours()).padStart(2, '0')}:00</text>`;
        }
      } else {
        const dayStep = Math.max(1, Math.ceil(span / 864e5 / (W / 70)));
        for (let d = new Date(opts.x0), i = 0; d.getTime() <= opts.x1; d.setDate(d.getDate() + 1)) {
          d.setHours(0, 0, 0, 0); const t = d.getTime(); if (t < opts.x0) continue;
          g += `<line class="grid" x1="${xAt(t)}" x2="${xAt(t)}" y1="${pad.t}" y2="${H - pad.b}" stroke-dasharray="2 4"/>`;
          if (i++ % dayStep === 0) g += `<text x="${xAt(t)}" y="${H - 6}" text-anchor="middle">${MON[d.getMonth()]} ${d.getDate()}</text>`;
        }
      }
      const step = opts.step || 3600e3, slot = (W - pad.l - pad.r) / (span / step), bw = Math.max(1.5, slot - (step > 3600e3 ? 4 : 1));
      if (opts.kind === 'bars') {
        rows.forEach(r => {
          let base = 0;
          opts.series.forEach((s, i) => {
            const v = r[s.key] || 0; if (v <= 0) return;
            const y = Y(base + v), h = Y(base) - y;
            g += `<rect x="${X(r.t)}" y="${y + (i && h > 3 ? 1 : 0)}" width="${bw}" height="${Math.max(1, h - (i && h > 3 ? 1 : 0))}" rx="1" fill="${s.color}"/>`;
            base += v;
          });
        });
      } else {
        const multi = opts.series.length > 1;
        opts.series.forEach(s => {
          const k = s.key, col = s.color, pts = rows.filter(r => r[k] != null);
          if (!pts.length) return;
          let path = '';
          if (multi) {  // why: series sampled at different rates; each joins its own points, broken only at a gap longer than opts.gap
            pts.forEach((r, i) => { const brk = !i || (opts.gap && ms(r.t) - ms(pts[i - 1].t) > opts.gap); path += (brk ? 'M' : 'L') + X(r.t).toFixed(1) + ',' + Y(r[k]).toFixed(1); });
          } else {
            let up = false;
            rows.forEach(r => { if (r[k] == null) { up = false; return; } path += (up ? 'L' : 'M') + X(r.t).toFixed(1) + ',' + Y(r[k]).toFixed(1); up = true; });
            const area = `M${X(pts[0].t)},${Y(0)} ` + pts.map(r => `L${X(r.t).toFixed(1)},${Y(r[k]).toFixed(1)}`).join('') + ` L${X(pts[pts.length - 1].t)},${Y(0)} Z`;
            g += `<path d="${area}" fill="${col}" opacity=".14"/>`;
          }
          g += `<path d="${path}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/>`;
          pts.filter(r => r[k] > top).forEach(r => { g += `<text x="${X(r.t)}" y="${pad.t + 2}" text-anchor="middle" class="clip">▲</text>`; });
          const last = pts[pts.length - 1];
          g += `<circle cx="${X(last.t)}" cy="${Y(last[k])}" r="4" fill="${col}" stroke="var(--panel)" stroke-width="2"/>`;
        });
      }
      if (opts.loss) rows.forEach(r => { if (r[opts.loss] > 0) g += `<rect x="${X(r.t) - 1}" y="${H - pad.b - 6}" width="2.5" height="6" fill="var(--bad)" opacity="${r[opts.loss] >= 100 ? 1 : 0.6}"/>`; });
      g += `<line class="cross" x1="0" x2="0" y1="${pad.t}" y2="${H - pad.b}" stroke="var(--mute)" stroke-width="1" visibility="hidden"/>`;
      const key = opts.kind === 'line' && opts.series.length > 1
        ? `<div class="ckey">${opts.series.map(s => `<span><i style="background:${s.color}"></i>${esc(s.label || s.key)}</span>`).join('')}</div>` : '';
      el.innerHTML = `${key}<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(opts.label || '')}">${g}</svg><div class="tip" hidden></div>`;
      const svg = el.querySelector('svg'), tip = el.querySelector('.tip'), cross = svg.querySelector('.cross');
      svg.addEventListener('pointermove', e => {
        const r = svg.getBoundingClientRect(), x = (e.clientX - r.left) / r.width * W, t = opts.x0 + (x - pad.l) / (W - pad.l - pad.r) * span;
        let best = null, bd = 1e18; rows.forEach(row => { const d = Math.abs(ms(row.t) + (opts.kind === 'bars' ? step / 2 : 0) - t); if (d < bd) { bd = d; best = row; } });
        if (!best || bd > Math.max(3600e3, step / 2)) { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); return; }
        const px = X(best.t) + (opts.kind === 'bars' ? bw / 2 : 0);
        cross.setAttribute('x1', px); cross.setAttribute('x2', px); cross.setAttribute('visibility', 'visible');
        tip.hidden = false; tip.innerHTML = opts.tip(best);
        tip.style.left = Math.max(100, Math.min(r.width - 100, px / W * r.width)) + 'px'; tip.style.top = '6px';
      });
      svg.addEventListener('pointerleave', () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); });
    };
    draw();
    el.chartWatch?.disconnect();  // a redraw of the same element replaces its watcher
    if (window.ResizeObserver) { let w = el.clientWidth; el.chartWatch = new ResizeObserver(() => { if (Math.abs(el.clientWidth - w) > 8) { w = el.clientWidth; draw(); } }); el.chartWatch.observe(el); }
  }

  window.Portal = { out, chart, esc, blank, short, dayLabel, hm, ms, when, ageText, f1, mb, STALE_MIN, ageMin, stale, live, REPO };
})();
