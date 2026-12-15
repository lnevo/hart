/* Shared by every portal page (Home, Work, Network), served from <portal>/shared/. Pages read helpers from
   window.Portal and keep no local copies. Built and deployed by factory/status/build.py (ADR-040 amendment of 2026-11-30). */
(function () {
  'use strict';
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const $ = s => document.querySelector(s);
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
  const niceTop = v => { const step = v > 1000 ? 500 : v > 200 ? 100 : v > 50 ? 25 : 10; return Math.max(step, Math.ceil(v / step) * step); };
  const pct = (vals, p) => { const s = vals.slice().sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(s.length * p))]; };

  // ---- where the portal lives, and how old its data is ----
  // portal.js is served from <portal>/shared/, so the portal's root is one folder up from this script.
  const ROOT = new URL('..', document.currentScript.src).href;
  const STALE_MIN = 15;  // the network data changes every 5 min, the rest every minute; past this the Mac has stopped sending
  /** Minutes since `ts`. */
  const ageMin = ts => (Date.now() - ms(ts)) / 60000;
  const ageText = m => (m < 90 ? `${Math.round(m)} min` : m < 48 * 60 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} days`);
  /** Is the sample at `ts` too old to show live status colors? */
  const stale = ts => ageMin(ts) > STALE_MIN;
  /** A status class, or "idle" when the data is stale: an old green must not read as healthy now. */
  const live = (status, ts) => (stale(ts) ? 'idle' : status || 'idle');
  /** Fill `el` with the age line; add a warning band when the data is old. */
  function freshness(el, ts, what) {
    const m = ageMin(ts), line = `${esc(what)} from <b class="mono">${esc(when(ts))}</b> (${ageText(m)} ago). The page reloads its data every minute.`;
    el.innerHTML = m > STALE_MIN
      ? `<div class="stale" role="status"><b>Old data: ${ageText(m)}.</b> ${line} Status colors are greyed out. The Mac may be asleep, or its cron job stopped.</div>`
      : line;
  }

  // ---- links between portal pages ----
  /** The portal's own pages, then the outside links. LAN-only links (the Orbi, JMRI) come from the data. */
  const PAGES = [['home', 'Home', ''], ['work', 'Projects', 'work/'], ['net', 'Network', 'net/']];
  const page = id => ROOT + (PAGES.find(p => p[0] === id) || ['', '', ''])[2];
  const SITE = 'https://www.hartrailroad.com/', REPO = 'https://github.com/lnevo/hart';
  // Signs out of the site's passkey login and comes back here, which starts a new sign-in; the site's client asks
  // for the passkey on every sign-in (ADR-045), so this lands on the portal only after the passkey.
  // The HART title leads to the site's admin landing page, behind the same passkey login (owner, 2026-12-12).
  const ADMIN = SITE + 'admin/';
  const SIGN_OUT = '/oauth2/sign_out?rd=' + encodeURIComponent('/status/');
  /** target/rel for a link that leaves the page. */
  const out = h => (String(h).startsWith('http') && !String(h).startsWith(ROOT) ? ' target="_blank" rel="noopener"' : '');

  /** Draw the portal bar into `el`; `current` is 'home', 'work' or 'net' and is marked, still linking to its page
   *  so a sub-page such as work/project.html leads back to the section. */
  function bar(el, current) {
    el.innerHTML = `<a href="${ADMIN}" class="brand" title="Admin"><b>HART</b></a>` + PAGES.map(([id, title]) =>
      `<a href="${esc(page(id))}"${id === current ? ' aria-current="page"' : ''}>${esc(title)}</a>`).join('') +
      `<a href="${SITE}"${out(SITE)} class="ext">HART site</a><a href="${REPO}"${out(REPO)} class="ext">HART repo</a>` +
      `<a href="${esc(SIGN_OUT)}" class="out">Sign out</a>`;
  }

  // ---- data and errors ----
  /** Fetch <portal>/data/<name>.json, never from a cache. */
  async function data(name) {
    // why: once the login cookie has run out, the server redirects to the sign-in, which a fetch cannot follow
    const r = await fetch(`${ROOT}data/${name}.json`, { cache: 'no-store', redirect: 'manual' });
    if (r.type === 'opaqueredirect') throw new Error('Signed out: reload the page to sign in again');
    if (!r.ok) throw new Error(`data/${name}.json: ${r.status} ${r.statusText}`);
    return r.json();
  }
  /** Call `draw` now and every minute; a failed load keeps the last drawing and reports through `onError`. */
  function every(draw, onError, minutes = 1) {
    const run = () => draw().catch(onError);
    run();
    setInterval(run, minutes * 60000);
  }

  /** Replace `el` with a visible error: what failed, why, and what to do. */
  function fail(el, what, err) {
    if (!el) return;
    const why = err && err.message ? err.message : String(err);
    el.innerHTML = `<div class="fail" role="alert"><b>${esc(what)} could not be shown.</b><span class="note">${esc(why)}. ` +
      'The page tries again in a minute.</span></div>';
    console.error(what, err);
  }

  /**
   * Render each section on its own: one that throws shows its error box and the rest still draw.
   * sections: [{id, title, render(data)}]; nav: element to fill with jump links, in the same order.
   */
  function sections(list, D, nav) {
    if (nav) nav.innerHTML = list.filter(s => s.title).map(s => `<a href="#${esc(s.id)}">${esc(s.title)}</a>`).join('');
    list.forEach(s => {
      try { s.render(D); } catch (e) { fail(document.getElementById(s.id), s.title || s.id, e); }
    });
  }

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
   *  - refs: [{at, color, label, right}]: a dashed horizontal line per entry in its colour, labelled at its left end;
   *    right: true reads `at` against the line option's right axis (bars only). Left-axis ones count toward the y scale.
   *  - vmark: {t, label}: a dashed vertical line at time t (a date or ISO time), labelled at the top, left of the line.
   *  - loss: row key whose value > 0 marks the hour with a red tick on the axis (100 % = solid).
   *  - line: {key, color, label, top (100), unit ('%')}, bars only: that row key drawn as a line over the bars against a
   *    right axis from 0 to top, its tick labels in the line's colour; a null value leaves a gap.
   *    line.labels: print each point's value (with line.unit) over it, thinned from the latest day back; line.fade: bar fill-opacity;
   *    line.label titles the right axis; line.text is the colour of the axis, its title and the % labels (default line.color).
   *    line.lift: the tallest bar reaches about 60% of the plot and the line's 0–top range sits in the band above it,
   *    clear of the bars and their labels.
   *  - barLabel(row): bars only: text printed over each bar's top, centred (e.g. '12/3'); on a phone it is turned to read upward.
   *  - tip(row): HTML for the hover box.
   *  - values(v): one series only; the text drawn over each point (say v + '%').
   */
  function chart(el, opts) {
    const draw = () => {
      const W = Math.max(280, el.clientWidth || 600), H = opts.height || 150, narrow = W < 560;
      const pad = { l: narrow ? 34 : 44, r: opts.line ? (narrow ? 32 : 38) : 8, t: opts.values ? 30 : opts.barLabel ? (narrow ? 44 : 28) : opts.line ? 26 : 14, b: 22 };  // why: values need room above a 100 % point
      const rows = opts.rows.filter(r => ms(r.t) >= opts.x0 && ms(r.t) <= opts.x1);
      const span = Math.max(3600e3, opts.x1 - opts.x0), X = t => pad.l + (ms(t) - opts.x0) / span * (W - pad.l - pad.r);
      const keys = opts.series.map(s => s.key);
      const tot = r => keys.reduce((a, k) => a + (r[k] || 0), 0);
      const refs = opts.refs || [];
      const vals = rows.flatMap(r => (opts.kind === 'bars' ? [tot(r)] : keys.map(k => r[k]))).concat(refs.filter(f => !f.right).map(f => f.at)).filter(v => v != null);
      if (!vals.length) { el.innerHTML = `<p class="note">${esc(opts.empty || 'No data yet.')}</p>`; return; }
      const max = Math.max(...vals), p98 = pct(vals, 0.98);
      const top = opts.top || niceTop(opts.kind === 'line' && max > 1.6 * p98 ? p98 * 1.15 : max);
      // why: a lifted line stays above the tallest bar and the label on it; both used to share the full plot height
      const lift = opts.kind === 'bars' && opts.line && opts.line.lift, plotH = H - pad.t - pad.b;
      const labelRise = narrow ? 34 : 16, pointDrop = 8, bandGap = 6, overhead = labelRise + pointDrop + bandGap;
      let barSpan = plotH, lineSpan = plotH;
      if (lift) {
        barSpan = Math.round(plotH * 0.6);
        lineSpan = plotH - barSpan - overhead;
        if (lineSpan < 44) { lineSpan = 44; barSpan = Math.max(1, plotH - lineSpan - overhead); }
      }
      const yBarTop = lift ? H - pad.b - barSpan : pad.t, yLineZero = lift ? pad.t + lineSpan : H - pad.b;
      const Y = v => yBarTop + (1 - Math.min(v, top) / top) * (H - pad.b - yBarTop);
      const ltop = (opts.line && opts.line.top) || 100;
      const Y2 = v => yLineZero + (pad.t - yLineZero) * (Math.min(v, ltop) / ltop);
      let g = '';
      [0, top / 2, top].forEach(v => {
        g += `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${pad.l - 5}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
      });
      if (opts.mark && opts.mark.at <= top) {
        const my = Y(opts.mark.at);
        g += `<line class="mark" x1="${pad.l}" x2="${W - pad.r}" y1="${my}" y2="${my}"/><text x="${W - pad.r - 2}" y="${my - 3}" text-anchor="end" class="marklabel">${esc(opts.mark.label || opts.mark.at)}</text>`;
      }
      refs.filter(f => f.at != null).forEach(f => {  // baselines (none when its window had no data): dashed, in the series' colour; a right-axis one is placed by the line option's scale
        const fy = f.right && opts.line ? Y2(f.at) : Y(f.at);
        g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${fy}" y2="${fy}" stroke="${f.color}" stroke-width="1.5" stroke-dasharray="5 4" opacity=".8"/>`;
        if (f.label) g += `<text x="${pad.l + 3}" y="${fy - 3}" class="marklabel" style="fill:${f.color}">${esc(f.label)}</text>`;
      });
      if (opts.vmark && ms(opts.vmark.t) >= opts.x0 && ms(opts.vmark.t) <= opts.x1) {
        const vx = pad.l + (ms(opts.vmark.t) - opts.x0) / span * (W - pad.l - pad.r);
        g += `<line class="mark" x1="${vx}" x2="${vx}" y1="${pad.t}" y2="${H - pad.b}"/><text x="${vx - 3}" y="${pad.t + 10}" text-anchor="end" class="marklabel">${esc(opts.vmark.label || '')}</text>`;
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
            g += `<rect x="${X(r.t)}" y="${y + (i && h > 3 ? 1 : 0)}" width="${bw}" height="${Math.max(1, h - (i && h > 3 ? 1 : 0))}" rx="1" fill="${s.color}"${opts.line && opts.line.fade ? ` fill-opacity="${opts.line.fade}"` : ''}/>`;
            base += v;
          });
          if (opts.barLabel && base > 0) {  // a phone's bars are too narrow for the text side by side: it reads upward from the bar instead
            const bx = (X(r.t) + bw / 2).toFixed(1), by = Y(base) - 4;
            g += narrow ? `<text transform="translate(${(+bx + 3).toFixed(1)},${by}) rotate(-90)" class="barlab sm">${esc(opts.barLabel(r))}</text>`
              : `<text x="${bx}" y="${by}" text-anchor="middle" class="barlab">${esc(opts.barLabel(r))}</text>`;
          }
        });
        if (opts.line) {  // a second series on its own right axis, drawn over the bars at each bar's centre; a null value is a gap
          const L = opts.line, col = L.color, tc = L.text || col;
          [0, ltop / 2, ltop].forEach(v => { g += `<text x="${W - pad.r + 5}" y="${Y2(v) + 4}" text-anchor="start" style="fill:${tc}">${v}</text>`; });
          g += `<text x="${W - 2}" y="${pad.t - 9}" text-anchor="end" class="linetitle" style="fill:${tc}">${esc(L.label || L.unit || '')}</text>`;
          let path = '', up = false; const pts = rows.filter(r => r[L.key] != null);
          rows.forEach(r => { if (r[L.key] == null) { up = false; return; } path += (up ? 'L' : 'M') + (X(r.t) + bw / 2).toFixed(1) + ',' + Y2(r[L.key]).toFixed(1); up = true; });
          g += `<path d="${path}" fill="none" stroke="${col}" stroke-width="2.5" stroke-linejoin="round"/>`;
          pts.forEach(r => { g += `<circle cx="${(X(r.t) + bw / 2).toFixed(1)}" cy="${Y2(r[L.key]).toFixed(1)}" r="4" fill="${col}" stroke="var(--panel)" stroke-width="1.5"/>`; });
          if (L.labels) {  // each point's value in the line's colour with a halo; walk back from the latest day and skip labels closer than 40 px to the last one kept
            let keepX = 1e9;
            pts.slice().reverse().forEach(r => {
              const x = X(r.t) + bw / 2, y = Y2(r[L.key]);
              if (keepX - x < 40 && keepX !== 1e9) return;
              keepX = x;
              g += `<text x="${x.toFixed(1)}" y="${(y < pad.t + 16 ? y + 19 : y - 8).toFixed(1)}" text-anchor="middle" class="linelab" style="fill:${tc}">${esc(r[L.key] + (L.unit || ''))}</text>`;
            });
          }
        }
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
          if (opts.values && !multi) {  // the value over each point, e.g. a day's clean-merge %; thinned when points crowd (a phone)
            let lastX = -1e9;
            pts.forEach((r, i) => {
              const x = X(r.t), y = Y(Math.min(r[k], top));
              g += `<circle cx="${x}" cy="${y}" r="2.5" fill="${col}"/>`;
              if (x - lastX < 34 && i < pts.length - 1) return;
              g += `<text x="${x}" y="${y - 9}" text-anchor="middle" class="val">${esc(opts.values(r[k]))}</text>`; lastX = x;
            });
          }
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
    if (window.ResizeObserver) { let w = el.clientWidth; new ResizeObserver(() => { if (Math.abs(el.clientWidth - w) > 8) { w = el.clientWidth; draw(); } }).observe(el); }
  }

  window.Portal = { $, esc, short, dayLabel, hm, ms, when, ageText, f1, mb, ROOT, page, SITE, REPO, stale, live, freshness, out, bar, data, every, fail, sections, chart };
})();
