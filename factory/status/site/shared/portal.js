/* Shared by the portal's two pages (Status, Network), served from <portal>/shared/. Pages read helpers from
   window.Portal and keep no local copies; the status build puts
   www/admin/portal-helpers.js (dates, numbers, data age) at the head of this file.
   Built and deployed by factory/status/build.py (ADR-040 amendment of 2026-11-30). */
(function () {
  'use strict';
  const { esc, when, ageText, STALE_MIN, ageMin } = window.Portal;  // from portal-helpers.js, above
  const $ = s => document.querySelector(s);

  // ---- where the portal lives ----
  // portal.js is served from <portal>/shared/, so the portal's root is one folder up from this script.
  const ROOT = new URL('..', document.currentScript.src).href;
  /** Fill `el` with the age line; add a warning band when the data is old. */
  function freshness(el, ts, what) {
    const m = ageMin(ts), line = `${esc(what)} from <b class="mono">${esc(when(ts))}</b> (${ageText(m)} ago). The page reloads its data every minute.`;
    el.innerHTML = m > STALE_MIN
      ? `<div class="stale" role="status"><b>Old data: ${ageText(m)}.</b> ${line} Status colors are greyed out. The Mac may be asleep, or its cron job stopped.</div>`
      : line;
  }

  // ---- links between portal pages ----
  /** The portal's own pages. LAN-only links (the Orbi) come from the data. */
  const PAGES = [['home', 'Status', ''], ['net', 'Network', 'net/']];
  // Signs out of the site's passkey login and comes back here, which starts a new sign-in; the site's client asks
  // for the passkey on every sign-in (ADR-045), so this lands on the portal only after the passkey.
  const SIGN_OUT = '/oauth2/sign_out?rd=' + encodeURIComponent('/status/');
  /** target/rel for a link that leaves the page. */
  const out = h => (String(h).startsWith('http') && !String(h).startsWith(ROOT) ? ' target="_blank" rel="noopener"' : '');

  const icon = (cls, paths) => `<svg class="nav-icon ${cls}" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false">${paths}</svg>`;
  /** Draw the masthead into `el`; `current` is 'home' or 'net'. The name leads to the home page of the site the
   *  portal is read on, and the alert bell shows the network's alerts only. */
  function bar(el, current) {
    el.innerHTML = `<a class="emblem" href="/"><img width="48" height="48" alt="HART" src="${esc(ROOT)}shared/emblem.webp"></a>` +
      '<a class="hq-brand" href="/">HART<span>Status</span></a>' +
      '<div class="routes" role="navigation" aria-label="Status">' + PAGES.map(([id, title, path]) =>
        `<a href="${esc(ROOT + path)}"${id === current ? ' aria-current="page"' : ''}>${esc(title)}</a>`).join('') +
      `<a href="${esc(SIGN_OUT)}">Sign out</a></div>` +
      '<div class="nav hart-site"><div class="alert-bell-wrap"><button type="button" class="bell alert-bell-btn" id="alert-bell-btn" aria-expanded="false" aria-controls="alert-bell-panel" aria-label="Alerts, 0 unacknowledged"><svg class="bell-icon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true" focusable="false"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg><span class="bell-count" id="alert-bell-count">0</span></button>' +
      '<div class="alert-panel" id="alert-bell-panel" role="region" aria-label="Active alerts" hidden><div class="alert-panel-head"><strong>Alerts</strong><span class="alert-panel-meta" id="alert-panel-meta">0 unacknowledged</span></div><div class="alert-panel-list" id="alert-panel-list"></div><div class="alert-panel-foot" id="alert-panel-foot" hidden><button type="button" class="alert-reset-btn" id="alert-panel-reset">Reset acknowledgements</button></div></div></div>' +
      '<button type="button" class="theme-toggle" id="theme" aria-pressed="false" aria-label="Dark mode">' +
      icon('theme-icon-sun', '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4"/>') +
      icon('theme-icon-moon', '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>') + '</button></div>';
    theme(el.querySelector('#theme'));
    if (window.HARTAlerts) window.HARTAlerts.mount({ network: ROOT + 'data/netdata.json', href: ROOT + 'net/#alerts' });
  }

  /** The day/night button, on the site's own light or dark choice (theme.js). */
  function theme(button) {
    const T = window.HARTTheme, root = document.documentElement;
    if (!T) return;
    const paint = () => {
      const dark = T.effective() === 'dark';
      root.classList.toggle('night', dark);
      root.setAttribute('data-theme', dark ? 'dark' : 'light');
      button.setAttribute('aria-pressed', String(dark));
      button.title = dark ? 'Dark colors on. Switch to light.' : 'Light colors on. Switch to dark.';
    };
    button.addEventListener('click', () => T.set(T.effective() === 'dark' ? 'light' : 'dark'));
    T.onChange(paint);
    paint();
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

  Object.assign(window.Portal, { $, ROOT, freshness, out, bar, data, every, fail, sections });
})();
