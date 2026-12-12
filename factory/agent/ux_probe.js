// The page side of factory/agent/ux_measure.py (wiki/projects/ux-eight.md, U-L0): each rule reads the rendered page
// and returns plain numbers; ux_rubric.toml turns them into scores. Evaluated as one expression that defines
// window.__ux, then called as __ux.<rule>(...).
(() => {
  const TARGETS = 'a[href], button, summary, input:not([type="hidden"]), select, [role="tab"], [role="button"]'
  const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), '
    + 'textarea:not([disabled]), summary, iframe, [contenteditable="true"], [tabindex]'
  const PLACEHOLDER = /\b(loading|needs javascript|requires javascript|enable javascript|turn on javascript)\b/i
  const squash = (s) => (s || '').replace(/\s+/g, ' ').trim()
  const root = () => document.querySelector('main') || document.body

  // Inside a closed <details> and not in its own summary: Chrome still gives such an element a box, but a user
  // sees nothing until the details opens.
  const folded = (el) => {
    for (let d = el.parentElement ? el.parentElement.closest('details') : null; d; d = d.parentElement && d.parentElement.closest('details')) {
      if (d.open) continue
      const summary = [...d.children].find((c) => c.tagName === 'SUMMARY')
      if (!(summary && (summary === el || summary.contains(el)))) return true
    }
    return false
  }
  // A box: drawn, not hidden, not folded away, more than 1 px each way (the sr-only pattern is 1 px), not wholly
  // off the page (the skip link sits above the top until focused).
  const shown = (el) => {
    const r = el.getBoundingClientRect()
    if (r.width <= 1 || r.height <= 1) return false
    const s = getComputedStyle(el)
    if (s.visibility === 'hidden' || s.visibility === 'collapse' || Number(s.opacity) === 0) return false
    if (folded(el) || (el.checkVisibility && !el.checkVisibility())) return false
    return r.bottom + scrollY > 0 && r.right + scrollX > 0
  }
  const blockOf = (el) => {
    let p = el.parentElement
    while (p && p !== document.body) {
      const d = getComputedStyle(p).display
      if (!d.startsWith('inline') && d !== 'contents') return p
      p = p.parentElement
    }
    return document.body
  }
  // Running text: a link whose block parent holds 30 or more characters that are not link text.
  const inText = (el) => {
    if (el.tagName !== 'A') return false
    const block = blockOf(el)
    const all = squash(block.innerText).length
    const links = [...block.querySelectorAll('a')].reduce((t, a) => t + squash(a.innerText).length, 0)
    return all - links >= 30
  }
  const label = (el) => {
    const text = squash(el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('title') || '')
    return `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''} "${text.slice(0, 40)}"`
  }

  // The centre to hit-test: of the largest line box, since a link that wraps has a bounding box whose centre can
  // fall between its two lines.
  const aim = (el) => {
    const rects = [...el.getClientRects()].filter((r) => r.width > 0 && r.height > 0)
    const r = rects.reduce((m, q) => (q.width * q.height > m.width * m.height ? q : m), rects[0] || el.getBoundingClientRect())
    return [r.left + r.width / 2, r.top + r.height / 2]
  }

  // The part of the viewport a user can tap at this scroll: below the fixed or sticky bars along the top edge and
  // above those along the bottom. A bar that holds the target, or is narrower than half the viewport, is not one.
  const band = (el, pins) => {
    let top = 0
    let bottom = innerHeight
    for (const p of pins) {
      const r = p.getBoundingClientRect()
      if (p.contains(el) || r.width < innerWidth / 2 || r.height <= 1 || r.height >= innerHeight / 2 || !shown(p)) continue
      if (r.top <= 0.5) top = Math.max(top, r.bottom)
      else if (r.bottom >= innerHeight - 0.5) bottom = Math.min(bottom, r.top)
    }
    return [top, bottom]
  }
  // Scroll the target's aim point into the band, so a bar the page scrolls under does not cover it; returns the aim.
  const reach = (el, pins) => {
    const clear = ([x, y]) => {
      const [top, bottom] = band(el, pins)
      return x >= 0 && x <= innerWidth && y >= top && y <= bottom
    }
    let at = aim(el)
    if (clear(at)) return at
    el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' })
    at = aim(el)
    if (clear(at)) return at
    // why: a target near the end of the page, or taller than the band, can still sit under a bar after centring
    const [top, bottom] = band(el, pins)
    scrollBy({ top: at[1] - (top + bottom) / 2, behavior: 'instant' })
    return aim(el)
  }

  const taps = () => {
    // why: boxes are read in page coordinates, which hold for a sticky bar only at the top of the page
    // why: the scrolls to the top are instant; the site's scroll-behavior: smooth would go on animating through the later rules and
    // contrast, so a text box read at one scroll position was screenshotted at another (UA-8)
    scrollTo({ top: 0, left: 0, behavior: 'instant' })
    const pins = [...document.querySelectorAll('body *')].filter((e) => /^(fixed|sticky)$/.test(getComputedStyle(e).position))
    const els = [...document.querySelectorAll(TARGETS)].filter((el) => shown(el) && !inText(el))
    const pinned = els.map((el) => pins.find((p) => p.contains(el)) || null)
    const boxes = els.map((el) => {
      const r = el.getBoundingClientRect()
      return { l: r.left + scrollX, t: r.top + scrollY, r: r.right + scrollX, b: r.bottom + scrollY, w: r.width, h: r.height }
    })
    const overlaps = new Array(els.length).fill(false)
    // The edge-to-edge distance to the nearest other target (rubric ux-2): 0 when the boxes touch or overlap.
    const gaps = new Array(els.length).fill(Infinity)
    for (let i = 0; i < els.length; i++) {
      for (let j = i + 1; j < els.length; j++) {
        const a = boxes[i]
        const b = boxes[j]
        if (!(els[i].contains(els[j]) || els[j].contains(els[i])) && pinned[i] === pinned[j]) {
          const gap = Math.hypot(Math.max(0, b.l - a.r, a.l - b.r), Math.max(0, b.t - a.b, a.t - b.b))
          gaps[i] = Math.min(gaps[i], gap)
          gaps[j] = Math.min(gaps[j], gap)
        }
        // why: overlap under 0.5 px either way is sub-pixel rounding between neighbours, not a shared tap area
        if (Math.min(a.r, b.r) - Math.max(a.l, b.l) <= 0.5 || Math.min(a.b, b.b) - Math.max(a.t, b.t) <= 0.5) continue
        if (els[i].contains(els[j]) || els[j].contains(els[i])) continue
        // why: a fixed or sticky bar and the page under it move apart as the page scrolls; reach() tests the cover
        if (pinned[i] !== pinned[j]) continue
        overlaps[i] = true
        overlaps[j] = true
      }
    }
    const fails = []
    const all = []
    const tenth = (n) => Math.round(n * 10) / 10
    els.forEach((el, i) => {
      const small = boxes[i].w < 40 || boxes[i].h < 40
      const [x, y] = reach(el, pins)
      const hit = document.elementFromPoint(x, y)
      const covered = !(hit && (hit === el || el.contains(hit)))
      if (small || covered || overlaps[i]) {
        fails.push({ target: label(el), w: Math.round(boxes[i].w), h: Math.round(boxes[i].h), small, covered, overlaps: overlaps[i] })
      }
      const gap = gaps[i] === Infinity ? null : tenth(gaps[i])
      // Rubric ux-3 judges spacing from the boxes: x and y are the box's top left in page coordinates, pin the fixed
      // or sticky bar that holds it (an index into this page's bars, or null), up the nearest target that holds it.
      const pin = pinned[i] ? pins.indexOf(pinned[i]) : null
      let up = null
      for (let j = i - 1; j >= 0 && up === null; j--) if (els[j].contains(el)) up = j
      all.push({
        target: label(el), w: tenth(boxes[i].w), h: tenth(boxes[i].h), covered, overlaps: overlaps[i], gap,
        x: tenth(boxes[i].l), y: tenth(boxes[i].t), pin, up,
      })
    })
    scrollTo({ top: 0, left: 0, behavior: 'instant' })
    return { targets: els.length, fails, all }
  }

  const layout = () => ({ scroll_width: document.documentElement.scrollWidth, viewport: innerWidth })

  const nav = () => {
    const h2 = [...root().querySelectorAll('h2')].filter(shown).length
    const jump = [...document.querySelectorAll('nav[aria-label], .jump')].some(
      (n) => shown(n) && [...n.querySelectorAll('a[href^="#"]')].filter((a) => a.getAttribute('href').length > 1).length >= 2)
    return { h2, jump }
  }

  const links = () => {
    const here = location.href.split('#')[0]
    const out = []
    for (const a of document.querySelectorAll('a[href]')) {
      let u
      try { u = new URL(a.getAttribute('href'), location.href) } catch (e) { continue }
      if (u.origin !== location.origin || !/^https?:$/.test(u.protocol)) continue
      const frag = decodeURIComponent(u.hash.slice(1))
      u.hash = ''
      out.push({ url: u.href, fragment: frag, same: u.href === here })
    }
    const ids = [...document.querySelectorAll('[id]')].map((e) => e.id)
    const names = [...document.querySelectorAll('a[name]')].map((e) => e.getAttribute('name'))
    return { links: out, ids: [...new Set([...ids, ...names])] }
  }

  // How the page took a fragment, for ux_measure.FRAGMENT_RULE: the scroll, whether location.hash still holds it,
  // the chosen elements in document order, and whether a chosen tab names the fragment (NAMES).
  const CHOSEN = ':target, [aria-selected="true"], [aria-pressed="true"], [aria-expanded="true"], '
    + '[aria-current]:not([aria-current="false"]), details[open], dialog[open]'
  // why: only a role="tab" element's own name for its panel; aria-* values ("page", "true", a panel id), class,
  // style and role name a state or a look, so a fragment equal to one says nothing about the link
  const NAMES = (a) => !/^(aria-|class$|style$|role$)/.test(a.name)
  const reaction = (fragment) => {
    let hash = location.hash.slice(1)
    try { hash = decodeURIComponent(hash) } catch (e) { /* a malformed escape: compare it as written */ }
    const chosen = [...document.querySelectorAll(CHOSEN)]
    return {
      ids: links().ids,
      scroll: Math.round(scrollY),
      kept: hash === fragment,
      chosen: chosen.map((el) => [el.tagName.toLowerCase(), ...[...el.attributes].map((a) => `${a.name}=${a.value}`)].join(' ')),
      named: chosen.some((el) => el.getAttribute('role') === 'tab'
        && [...el.attributes].some((a) => NAMES(a) && a.value === fragment)),
    }
  }

  const consistency = () => {
    const meta = (n) => squash((document.querySelector(`meta[name="${n}"]`) || {}).content)
    return {
      description: !!meta('description'),
      viewport: !!meta('viewport'),
      lang: !!squash(document.documentElement.getAttribute('lang')),
      canonical: !!squash((document.querySelector('link[rel="canonical"]') || {}).href),
      h1: document.querySelectorAll('h1').length,
    }
  }

  const reachable = (el) => {
    const focusable = (e) => e.tabIndex >= 0 && !e.disabled && shown(e)
    return focusable(el) || [...el.querySelectorAll(FOCUSABLE)].some(focusable)
  }
  const keyboard = () => {
    const fails = []
    let scrollers = 0
    for (const el of document.querySelectorAll('body *')) {
      const s = getComputedStyle(el)
      const x = /(auto|scroll)/.test(s.overflowX) && el.scrollWidth > el.clientWidth + 1
      const y = /(auto|scroll)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 1
      if (!(x || y) || !shown(el)) continue
      scrollers++
      if (!reachable(el)) fails.push(`scroller ${label(el)}`)
    }
    const lists = [...document.querySelectorAll('[role="tablist"]')].filter(shown)
    for (const list of lists) {
      if (![...list.querySelectorAll('[role="tab"]')].some((t) => t.tabIndex >= 0 && shown(t))) fails.push(`tablist ${label(list)}`)
    }
    return { scrollers, tablists: lists.length, fails }
  }

  const clarity = () => {
    const text = squash(root().innerText)
    const lines = (root().innerText || '').split('\n').map(squash).filter(Boolean)
    const placeholders = lines.filter((l) => PLACEHOLDER.test(l) && l.length < 120)
    const rest = squash(lines.filter((l) => !placeholders.includes(l)).join(' '))
    return { chars: text.length, rest_chars: rest.length, placeholders, h1: document.querySelectorAll('h1').length }
  }

  const scrollThrough = async () => {
    const pause = (ms) => new Promise((ok) => setTimeout(ok, ms))
    for (let i = 0; i < 400 && scrollY + innerHeight < document.documentElement.scrollHeight - 2; i++) {
      scrollBy(0, Math.round(innerHeight * 0.8))
      await pause(250)
    }
    await pause(250)
    // why: the last smooth scrollBy can still be running; an instant scrollTo(0, 0) while it runs is followed by the rest of it
    // and the page ends at the bottom, so the top is set once the position has held for 300 ms, and again until it holds
    const still = async () => {
      for (let held = 0, last = -1, i = 0; held < 3 && i < 100; i++) {
        await pause(100)
        held = scrollY === last ? held + 1 : 0
        last = scrollY
      }
    }
    await still()
    for (let i = 0; i < 5; i++) {
      scrollTo({ top: 0, left: 0, behavior: 'instant' })
      await still()
      if (scrollY === 0) break
    }
    return document.documentElement.scrollHeight
  }

  // Rubric ux-2. The prose a reader meets before the first h2 of main: visible p outside nav, footer and figure,
  // without placeholder lines.
  const opening = () => {
    const main = root()
    const h2 = [...main.querySelectorAll('h2')].find(shown)
    const before = (p) => !h2 || Boolean(p.compareDocumentPosition(h2) & Node.DOCUMENT_POSITION_FOLLOWING)
    const ps = [...main.querySelectorAll('p')].filter((p) => before(p) && shown(p) && !p.closest('nav, footer, figure'))
    const text = squash(ps.map((p) => squash(p.innerText)).filter((t) => !(PLACEHOLDER.test(t) && t.length < 120)).join(' '))
    return { chars: text.length, text: text.slice(0, 2000) }
  }

  // Alt text that tells a reader nothing: empty on an image not marked decorative (role presentation or none,
  // aria-hidden, or inside a link with text of its own), the file name as written (IMG_1234, car_one.jpg), or a generic word. A missing alt is axe's image-alt.
  const GENERIC = /^(image|img|photo|picture|graphic|icon|pic|thumbnail|untitled|alt)( \d+)?$/i
  const FILE = /\.(jpe?g|png|gif|webp|avif|svg|bmp|tiff?)$/i
  const images = () => {
    const bad = []
    const imgs = [...document.querySelectorAll('img')]
    for (const img of imgs) {
      if (!img.hasAttribute('alt')) continue
      const alt = squash(img.getAttribute('alt'))
      // why: an image in a link that has text of its own is named by that text (WCAG H67), so alt="" is right there
      const link = img.closest('a')
      const decorative = /^(presentation|none)$/.test(img.getAttribute('role') || '') || img.getAttribute('aria-hidden') === 'true'
        || Boolean(link && squash(link.textContent))
      const file = (img.getAttribute('src') || '').split(/[?#]/)[0].split('/').pop()
      let stem = file.replace(/\.[^.]*$/, '')
      try { stem = decodeURIComponent(stem) } catch (e) { /* a malformed escape: compare it as written */ }
      let why = ''
      if (!alt) why = decorative ? '' : 'empty'
      else if (FILE.test(alt) || (stem && alt.toLowerCase() === stem.toLowerCase() && /[-_.]|\d{3}/.test(stem))) why = 'file name'
      else if (GENERIC.test(alt)) why = 'generic'
      if (why) bad.push({ src: file, alt, why })
    }
    return { images: imgs.length, bad }
  }

  // Links that leave the site, without their fragment.
  const outbound = () => {
    const out = new Set()
    for (const a of document.querySelectorAll('a[href]')) {
      let u
      try { u = new URL(a.getAttribute('href'), location.href) } catch (e) { continue }
      if (u.origin === location.origin || !/^https?:$/.test(u.protocol)) continue
      u.hash = ''
      out.add(u.href)
    }
    return [...out].sort()
  }

  // Chrome's own paint and layout-shift entries, read before any scroll: LCP, FCP and the sum of layout shifts
  // not caused by input. null when Chrome reported none.
  const vitals = () => new Promise((ok) => {
    let lcp = null
    let cls = null
    const watch = (type, fn) => {
      try { new PerformanceObserver((l) => l.getEntries().forEach(fn)).observe({ type, buffered: true }) } catch (e) { /* not supported */ }
    }
    watch('largest-contentful-paint', (e) => { lcp = e.renderTime || e.loadTime || e.startTime })
    watch('layout-shift', (e) => { if (!e.hadRecentInput) cls = (cls || 0) + e.value })
    const fcp = (performance.getEntriesByName('first-contentful-paint')[0] || {}).startTime
    setTimeout(() => ok({
      lcp_ms: lcp === null ? null : Math.round(lcp),
      cls: Math.round((cls || 0) * 1000) / 1000,
      fcp_ms: fcp === undefined ? null : Math.round(fcp),
    }), 100)
  })

  // For ux_contrast.py: the box of an element's text in page coordinates, its colour and font, with the text of it
  // and its descendants made transparent through the CSSOM until showText().
  const HIDDEN = []
  // Logotypes: the site's wordmark, text that is part of a logo.
  const LOGOTYPE = '.wordmark'
  const PLAIN = (s) => s.backgroundImage === 'none' && s.opacity === '1' && s.filter === 'none' &&
    s.mixBlendMode === 'normal' && (s.backdropFilter || 'none') === 'none' && s.boxShadow === 'none'
  const NO_PSEUDO = (e) => ['::before', '::after'].every((p) => /^(none|normal)$/.test(getComputedStyle(e, p).content))
  const ALPHA = (c) => {
    const m = /^rgba?\([^,]+,[^,]+,[^,)]+(?:,\s*([\d.]+))?\)$/.exec(c)
    return m ? (m[1] === undefined ? 1 : Number(m[1])) : NaN
  }
  // The flat colour behind an element's text, or null when the page could paint anything else in its box: two nodes
  // with the same text colour over the same flat colour have the same pixels behind them, so one verdict serves both.
  // Flat means: not SVG; no descendant that paints (a background, border, outline, shadow, replaced content or a
  // ::before/::after); the element and each ancestor up to the first opaque background colour have no background
  // image, opacity, filter, blend or shadow, and no ancestor up to the root has ::before/::after content or a text
  // decoration; every element at nine points of the box is the element, one of its descendants or ancestors; and
  // the line height leaves no room for the next line's glyphs.
  // elementsFromPoint skips pointer-events:none, the usual way to build a scrim or overlay, so those are listed once
  // per page and checked by their boxes; a page with such a ::before or ::after placed out of flow reuses nothing.
  let QUIET = null
  const quiet = () => {
    if (QUIET) return QUIET
    QUIET = { els: [], pseudo: false }
    for (const e of document.querySelectorAll('*')) {
      if (getComputedStyle(e).pointerEvents === 'none') QUIET.els.push(e)
      for (const p of ['::before', '::after']) {
        const s = getComputedStyle(e, p)
        if (!/^(none|normal)$/.test(s.content) && s.pointerEvents === 'none' && /^(absolute|fixed)$/.test(s.position)) QUIET.pseudo = true
      }
    }
    return QUIET
  }
  const flatBehind = (el, r) => {
    if (el instanceof SVGElement || quiet().pseudo) return null
    for (const q of quiet().els) {
      if (q === el || el.contains(q) || q.contains(el)) continue
      const b = q.getBoundingClientRect()
      if (b.width > 0 && b.height > 0 && b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top) return null
    }
    for (const d of el.querySelectorAll('*')) {
      if (d instanceof SVGElement || /^(IMG|CANVAS|VIDEO|IFRAME|INPUT|SELECT|TEXTAREA|BUTTON|OBJECT|EMBED|PICTURE|HR)$/.test(d.tagName)) return null
      const s = getComputedStyle(d)
      if (!PLAIN(s) || ALPHA(s.backgroundColor) !== 0 || !NO_PSEUDO(d)) return null
      if (['Top', 'Right', 'Bottom', 'Left'].some((k) => s[`border${k}Style`] !== 'none') || s.outlineStyle !== 'none') return null
    }
    const own = getComputedStyle(el)
    if (own.lineHeight !== 'normal' && parseFloat(own.lineHeight) < r.height) return null
    let bg = null
    let back = null
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e)
      if (!NO_PSEUDO(e) || (e !== el && s.textDecorationLine !== 'none')) return null
      if (bg) continue
      if (!PLAIN(s)) return null
      const a = ALPHA(s.backgroundColor)
      if (a === 1) { bg = s.backgroundColor; back = e } else if (a !== 0) return null
    }
    if (!bg) return null
    for (const fx of [0.05, 0.5, 0.95]) {
      for (const fy of [0.1, 0.5, 0.9]) {
        const y = Math.max(r.top, 0) + fy * (Math.min(r.bottom, innerHeight) - Math.max(r.top, 0))
        for (const h of document.elementsFromPoint(r.left + fx * r.width, y)) {
          if (h === back) break
          if (!(h === el || el.contains(h) || h.contains(el))) return null
        }
      }
    }
    return bg
  }
  // known: the keys ux_contrast.py has a verdict for; a node with one of them is returned with its key and nothing hidden
  const textBox = (sel, known = []) => {
    let el
    try { el = document.querySelector(sel) } catch (e) { return { why: 'selector' } }
    if (!el) return { why: 'not found' }
    // why: WCAG 1.4.3 sets no contrast for text that is part of a logo or brand name
    if (el.closest(LOGOTYPE)) return { why: 'logotype' }
    el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' })
    const range = document.createRange()
    range.selectNodeContents(el)
    // why: the bounding box of text that wraps spans whole lines, and the text of its neighbours on them stays shown
    const rects = [...range.getClientRects()].filter((q) => q.width >= 1 && q.height >= 1)
    const r = rects.reduce((m, q) => (q.width * q.height > m.width * m.height ? q : m), rects[0] || range.getBoundingClientRect())
    if (r.width < 1 || r.height < 1 || r.bottom <= 0 || r.top >= innerHeight) return { why: 'no box' }
    // why: a fixed or sticky bar over the text would be drawn in place of its background
    const hit = document.elementFromPoint(r.left + r.width / 2, Math.max(r.top, 0) / 2 + Math.min(r.bottom, innerHeight) / 2)
    if (!hit || !(hit === el || el.contains(hit) || hit.contains(el))) return { why: 'covered' }
    // why: a computed style is live, so it is read before the text is made transparent
    // SVG text is painted by fill (and stroke), so its colour is the fill and only text elements are hidden: the
    // shapes of a drawing are the background behind its labels.
    const s = getComputedStyle(el)
    const svg = el instanceof SVGElement
    const text = { color: svg ? s.fill : s.color, size: parseFloat(s.fontSize), weight: Number(s.fontWeight) || 400 }
    const flat = flatBehind(el, r)
    const key = flat === null ? null : `${text.color} on ${flat}`
    if (key !== null && known.includes(key)) return { ...text, key, flat, known: true }
    for (const e of [el, ...el.querySelectorAll('*')]) {
      if (e instanceof SVGElement && !/^(text|tspan|textPath)$/.test(e.tagName)) continue
      HIDDEN.push([e, e.getAttribute('style')])
      const paint = e instanceof SVGElement ? ['fill', 'stroke'] : ['color', '-webkit-text-fill-color', 'text-decoration-color']
      for (const p of paint) e.style.setProperty(p, 'transparent', 'important')
      e.style.setProperty('text-shadow', 'none', 'important')
    }
    // why: an ancestor's text decoration (a link's underline) is drawn under this text in the ancestor's colour; left
    // in, it reads as background and a link around code or cite scores near 1:1
    for (let a = el.parentElement; a; a = a.parentElement) {
      if (getComputedStyle(a).textDecorationLine === 'none') continue
      HIDDEN.push([a, a.getAttribute('style')])
      a.style.setProperty('text-decoration-color', 'transparent', 'important')
    }
    const top = Math.max(r.top, 0)
    const bottom = Math.min(r.bottom, innerHeight)
    return {
      ...text, key, flat, dpr: devicePixelRatio,
      x: r.left + scrollX, y: top + scrollY, w: r.width, h: bottom - top,
    }
  }
  const showText = () => {
    for (const [e, style] of HIDDEN.splice(0).reverse()) {
      if (style === null) e.removeAttribute('style')
      else e.style.cssText = style
    }
    return true
  }

  window.__ux = {
    taps, layout, nav, links, reaction, consistency, keyboard, clarity, scrollThrough,
    opening, images, outbound, vitals, textBox, showText,
  }
  return true
})()
