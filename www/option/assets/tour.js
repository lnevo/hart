/* Standalone, dependency-free interactions. All photographs and text are in the HTML. */
(() => {
  'use strict';
  const one = (q, root = document) => root.querySelector(q);
  const all = (q, root = document) => [...root.querySelectorAll(q)];
  const scenes = all('.scene');
  const title = scene => one('h2', scene).textContent;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const chooser = one('.chooser');
  const navLinks = all('.scene-list a[href^="#"]');
  const hero = one('.hero-art');
  const thumbnailButtons = all('[data-hero]');
  const progress = one('.meter');
  const viewer = one('.viewer');
  const canvas = one('.canvas');
  const stage = one('.stage');
  const shareBox = one('.share-box');
  let currentScene, activeViewer, activeMode, zoom = 1, drag, heroVersion = 0;
  if (!('showModal' in viewer)) {
    document.body.classList.add('no-js');
    return;
  }

  function scrollInfo() {
    const distance = document.documentElement.scrollHeight - innerHeight;
    progress.style.setProperty('--progress', Math.min(1, Math.max(0, scrollY / Math.max(1, distance))));
    const line = Math.min(innerHeight * 0.42, 380);
    currentScene = scenes.find(section => {
      const r = section.getBoundingClientRect();
      return r.top <= line && r.bottom > line;
    });
    for (const link of navLinks) {
      if (link.hash === '#' + currentScene?.id) link.setAttribute('aria-current', 'true');
      else link.removeAttribute('aria-current');
    }
  }
  let queued = false;
  function scheduleScroll() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { scrollInfo(); queued = false; });
  }
  scrollInfo();
  window.addEventListener('scroll', scheduleScroll, {passive:true});
  window.addEventListener('resize', scheduleScroll);
  document.addEventListener('click', event => {
    if (!chooser.contains(event.target) || event.target.closest('.scene-list a')) chooser.open = false;
  });
  document.addEventListener('focusin', event => {
    if (!chooser.contains(event.target)) chooser.open = false;
  });
  document.addEventListener('keydown', event => {
    if (chooser.open && event.key === 'Escape') {
      chooser.open = false;
      one('summary', chooser).focus();
    }
  });
  // No automatic carousel. Choose a cover without losing the current scroll position.
  for (const button of thumbnailButtons) button.addEventListener('click', async () => {
    const version = ++heroVersion;
    const ref = one('#' + button.dataset.hero + ' .concept img');
    const next = new Image();
    next.src = ref.src;
    next.alt = ref.alt;
    next.dataset.cover = button.dataset.hero;
    try { await next.decode(); } catch { if (!next.naturalWidth) return; }
    if (version !== heroVersion) return;
    const previous = all('img', hero);
    for (const pick of thumbnailButtons) pick.setAttribute('aria-pressed', String(pick === button));
    if (motion.matches || !next.animate) { hero.replaceChildren(next); return; }
    hero.append(next);
    const fade = next.animate([{opacity:0},{opacity:1}], {duration:540, easing:'ease-out'});
    fade.onfinish = () => previous.forEach(img => img.remove());
  });

  function updateSplit(range, host) {
    const value = Number(range.value);
    host.style.setProperty('--pos', value + '%');
    range.setAttribute('aria-valuetext', value + '% track plan, ' + (100 - value) + '% scenery');
    const left = one('.plan .tag',host), right = one('.concept .tag',host);
    if (left) left.style.opacity = value * host.clientWidth / 100 < left.offsetWidth + 17 ? 0 : 1;
    if (right) right.style.opacity = (100 - value) * host.clientWidth / 100 < right.offsetWidth + 17 ? 0 : 1;
  }
  function attachRange(range, host) {
    range.addEventListener('input', () => updateSplit(range,host));
    updateSplit(range,host);
  }
  function setMode(scene, mode) {
    const frame = one('.frame',scene);
    const split = mode === 'wipe';
    const top = one('.intro',scene).getBoundingClientRect().top;
    frame.classList.toggle('wipe',split);
    one('.split-controls',scene).hidden = !split;
    for (const b of all('.mode',scene)) b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
    for (const link of all('.photo',frame)) {
      link.tabIndex = split ? -1 : 0;
      one('.tag',link).style.opacity = 1;
    }
    if (split) updateSplit(one('.position',scene),frame);
    if (top < -16) scene.scrollIntoView({block:'start'});
    scheduleScroll();
  }
  for (const scene of scenes) {
    const frame = one('.frame',scene), range = one('.position',frame);
    for (const btn of all('.mode',scene)) btn.addEventListener('click',() => setMode(scene,btn.dataset.mode));
    range.addEventListener('input', () => updateSplit(range,frame));
    if (window.ResizeObserver) new ResizeObserver(() => {
      if (frame.classList.contains('wipe')) updateSplit(range,frame);
    }).observe(frame);
    for (const photo of all('.photo',scene)) photo.addEventListener('click', event => {
      if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      openViewer(scene, photo.dataset.kind);
    });
    one('.split-controls button',scene).addEventListener('click', () => openViewer(scene,'wipe'));
  }

  // The page never depends on a scroll animation to make the content visible.
  if (window.IntersectionObserver && Element.prototype.animate) {
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        if (motion.matches || entry.boundingClientRect.top < 60) continue;
        entry.target.animate([{opacity:0.45,transform:'translateY(19px)'},{opacity:1,transform:'none'}],
          {duration:570,easing:'cubic-bezier(.16,.72,.25,1)'});
      }
    }, {rootMargin:'0px 0px -4% 0px'});
    all('.frame').forEach(frame => observer.observe(frame));
  }

  function fit(centerX = .5, centerY = .5) {
    const w = Math.min(stage.clientWidth, stage.clientHeight * 4 / 3);
    canvas.style.width = (w * zoom) + 'px';
    stage.scrollLeft = centerX * canvas.offsetWidth - stage.clientWidth / 2;
    stage.scrollTop = centerY * canvas.offsetHeight - stage.clientHeight / 2;
    stage.classList.toggle('can-pan', zoom > 1);
    for (const button of all('[data-zoom]')) button.disabled = activeMode === 'wipe' || (button.dataset.zoom === '1' ? zoom >= 3 : zoom <= 1);
  }
  function renderViewer(mode) {
    const keepZoom = zoom > 1 && mode !== 'wipe';
    const centerX = Math.min(.99,(stage.scrollLeft+stage.clientWidth/2)/Math.max(stage.clientWidth,canvas.offsetWidth));
    const centerY = Math.min(.99,(stage.scrollTop+stage.clientHeight/2)/Math.max(stage.clientHeight,canvas.offsetHeight));
    activeMode = mode;
    canvas.replaceChildren();
    canvas.classList.toggle('wipe', mode === 'wipe');
    if (!keepZoom) zoom = 1;
    for (const b of all('[data-focus]')) b.setAttribute('aria-pressed',String(b.dataset.focus===mode));
    for (const kind of mode==='wipe' ? ['concept','plan'] : [mode]) {
      const original = one('.' + kind + ' img',activeViewer);
      const img = new Image();
      img.src = original.src;
      img.alt = original.alt;
      img.draggable = false;
      img.className = kind;
      canvas.append(img);
    }
    fit(keepZoom?centerX:.5,keepZoom?centerY:.5);
    if (mode==='wipe') {
      const controls = one('.split-controls',activeViewer).cloneNode(true);
      one('button',controls).remove();
      controls.hidden = false;
      canvas.append(controls);
      const input = one('input',controls);
      input.value = one('input',activeViewer).value;
      attachRange(input,canvas);
      input.addEventListener('input',() => {
        const range = one('.position',activeViewer);
        range.value = input.value;
        if (one('.frame',activeViewer).classList.contains('wipe')) updateSplit(range,one('.frame',activeViewer));
      });
    }
  }
  function openViewer(scene, kind) {
    activeViewer = scene;
    one('.viewer-title').textContent = title(scene);
    zoom = 1;
    viewer.showModal();
    renderViewer(kind);
    one('[data-focus="'+kind+'"]').focus({preventScroll:true});
  }
  function changeZoom(delta) {
    if (!viewer.open || activeMode==='wipe') return;
    const cx=(stage.scrollLeft+stage.clientWidth/2)/Math.max(canvas.offsetWidth,stage.clientWidth);
    const cy=(stage.scrollTop+stage.clientHeight/2)/Math.max(canvas.offsetHeight,stage.clientHeight);
    zoom=Math.min(3,Math.max(1,zoom+delta));
    fit(cx,cy);
  }
  for (const btn of all('[data-focus]')) btn.addEventListener('click',()=>renderViewer(btn.dataset.focus));
  for (const btn of all('[data-zoom]')) btn.addEventListener('click',()=>changeZoom(Number(btn.dataset.zoom)*.5));
  one('.viewer .close').addEventListener('click',()=>viewer.close());
  viewer.addEventListener('close',()=>{canvas.replaceChildren();drag=null;});
  viewer.addEventListener('keydown', e => {
    if (e.target.type==='range') return;
    if (['+','=','-'].includes(e.key) && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();changeZoom(e.key==='-' ? -.5 : .5);
    }
    if (e.key==='ArrowLeft' || e.key==='ArrowRight') {
      e.preventDefault();
      const mode = e.key==='ArrowLeft'?'plan':'concept';
      renderViewer(mode);one('[data-focus="'+mode+'"]').focus();
    }
  });
  window.addEventListener('resize',()=>{if(viewer.open)fit();});
  stage.addEventListener('pointerdown',e=>{
    if(e.pointerType!=='mouse' || e.button!==0 || zoom===1) return;
    drag={x:e.clientX,y:e.clientY,l:stage.scrollLeft,t:stage.scrollTop};
    stage.setPointerCapture(e.pointerId);
    stage.classList.add('panning');
  });
  stage.addEventListener('pointermove',e=>{
    if (!drag) return;
    stage.scrollLeft=drag.l+drag.x-e.clientX;
    stage.scrollTop=drag.t+drag.y-e.clientY;
  });
  stage.addEventListener('lostpointercapture',()=>{drag=null;stage.classList.remove('panning');});

  // Construct share links relative to the actual installation URL, including a subdirectory.
  const address=one('#address'), pick=one('#share-scene'), status=one('.status'), more=one('.native');
  const local= !/^https?:$/.test(location.protocol);
  const shareTitle=()=>pick.value ? 'Neville Island | '+title(document.getElementById(pick.value)) : document.title;
  function refreshURL(){
    const link = new URL(location.href);
    link.search='';
    link.hash=pick.value;
    status.textContent='';
    address.value=link.href;
    one('.mail').href='mailto:?subject='+encodeURIComponent(shareTitle())+'&body='+encodeURIComponent(link.href);
  }
  pick.addEventListener('change',refreshURL);
  one('.share').addEventListener('click',()=>{
    one('.online').hidden=local;
    one('.offline').hidden=!local;
    more.hidden=!navigator.share;
    pick.value=currentScene?.id || '';
    if (!local) refreshURL();
    shareBox.showModal();
  });
  address.addEventListener('click',()=>address.select());
  one('.copy').addEventListener('click',async()=>{
    try {await navigator.clipboard.writeText(address.value);status.textContent='Link copied.';}
    catch {address.focus();address.select();status.textContent='Copy the selected link to share it.';}
  });
  more.addEventListener('click',async()=>{
    try {await navigator.share({url:address.value,title:shareTitle()});}
    catch (e) {if (e.name!=='AbortError') status.textContent='Use Copy link or Email to share this scene.';}
  });
  shareBox.addEventListener('click',e=>{
    if (e.target!==shareBox) return;
    const r=shareBox.getBoundingClientRect();
    if(e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom)shareBox.close();
  });
})();
