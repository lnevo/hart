// The page side of tools/agent/ux_measure.py (wiki/projects/ux-eight.md, U-L0): each rule reads the rendered page
// and returns plain numbers; ux_rubric.toml turns them into scores. Evaluated as one expression that defines
// window.__ux, then called as __ux.<rule>(...).
(() => {
  const TARGETS = 'a[href], button, summary, input:not([type="hidden"]), select, [role="tab"], [role="button"]'
  const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), '
    + 'textarea:not([disabled]), summary, iframe, [contenteditable="true"], [tabindex]'
  const PLACEHOLDER = /\b(loading|needs javascript|requires javascript|enable javascript|turn on javascript)\b/i
  const squash = (s) => (s || '').replace(/\s+/g, ' ').trim()
  const root = () => document.querySelector('main') || document.body

  // A box: drawn, not hidden, more than 1 px each way (the sr-only pattern is 1 px), not wholly off the page
  // (the skip link sits above the top until focused).
  const shown = (el) => {
    const r = el.getBoundingClientRect()
    if (r.width <= 1 || r.height <= 1) return false
    const s = getComputedStyle(el)
    if (s.visibility === 'hidden' || s.visibility === 'collapse' || Number(s.opacity) === 0) return false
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

  const taps = () => {
    const els = [...document.querySelectorAll(TARGETS)].filter((el) => shown(el) && !inText(el))
    const boxes = els.map((el) => {
      const r = el.getBoundingClientRect()
      return { l: r.left + scrollX, t: r.top + scrollY, r: r.right + scrollX, b: r.bottom + scrollY, w: r.width, h: r.height }
    })
    const overlaps = new Array(els.length).fill(false)
    for (let i = 0; i < els.length; i++) {
      for (let j = i + 1; j < els.length; j++) {
        const a = boxes[i]
        const b = boxes[j]
        // why: overlap under 0.5 px either way is sub-pixel rounding between neighbours, not a shared tap area
        if (Math.min(a.r, b.r) - Math.max(a.l, b.l) <= 0.5 || Math.min(a.b, b.b) - Math.max(a.t, b.t) <= 0.5) continue
        if (els[i].contains(els[j]) || els[j].contains(els[i])) continue
        overlaps[i] = true
        overlaps[j] = true
      }
    }
    const fails = []
    els.forEach((el, i) => {
      const small = boxes[i].w < 40 || boxes[i].h < 40
      let [x, y] = aim(el)
      if (y < 0 || y > innerHeight || x < 0 || x > innerWidth) {
        el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' })
        ;[x, y] = aim(el)
      }
      const hit = document.elementFromPoint(x, y)
      const covered = !(hit && (hit === el || el.contains(hit)))
      if (small || covered || overlaps[i]) {
        fails.push({ target: label(el), w: Math.round(boxes[i].w), h: Math.round(boxes[i].h), small, covered, overlaps: overlaps[i] })
      }
    })
    scrollTo(0, 0)
    return { targets: els.length, fails }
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
    scrollTo(0, 0)
    return document.documentElement.scrollHeight
  }

  window.__ux = { taps, layout, nav, links, reaction, consistency, keyboard, clarity, scrollThrough }
  return true
})()
