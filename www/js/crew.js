// What the crew pages need a browser for: the step ticks, Print, the map viewer and orientation toggle, and the
// Destinations page's customer cards. The pages are laid out at build time (www/astro). Test: tests/crew_pages_test.js.
(function () {
  "use strict";
  const each = (sel, fn) => document.querySelectorAll(sel).forEach(fn);

  // —— Step ticks, kept per job in this browser ——
  const storageKey = (job) => `hart.crew.${job}.steps`;

  function readTicks(job) {
    try {
      return JSON.parse(localStorage.getItem(storageKey(job)) || "[]") || [];
    } catch (e) {
      return []; // no storage (a private window): the boxes start clear
    }
  }

  function writeTicks(job, ticks) {
    try {
      localStorage.setItem(storageKey(job), JSON.stringify(ticks));
    } catch (e) {
      return; // no storage: the ticks last until the page closes
    }
  }

  function wireTicks() {
    const list = document.querySelector("[data-ticks]");
    if (!list) return;
    const job = list.dataset.ticks;
    const boxes = Array.from(list.querySelectorAll("[data-step]"));
    const ticks = readTicks(job);
    boxes.forEach((box) => {
      const n = Number(box.dataset.step);
      box.disabled = false;
      box.checked = !!ticks[n];
      box.addEventListener("change", () => {
        const t = readTicks(job);
        t[n] = box.checked;
        writeTicks(job, t);
      });
    });
    each("[data-reset]", (b) => b.addEventListener("click", () => {
      writeTicks(job, []);
      boxes.forEach((box) => {
        box.checked = false;
      });
    }));
  }

  // —— Full-screen map viewer with pinch zoom ——
  // The viewer zooms from 1 (the map fits the stage) to 6.
  const clampScale = (s) => Math.max(1, Math.min(6, s));

  // Zoom for the image in the scrolling stage: set(scale, cx, cy) keeps the map point under (cx, cy) in place
  // (the stage centre when they are left out).
  function stageZoom(stage, img) {
    let scale = 1;
    function set(newScale, cx, cy) {
      newScale = clampScale(newScale);
      const rect = stage.getBoundingClientRect();
      if (cx == null) cx = rect.width / 2;
      if (cy == null) cy = rect.height / 2;
      const fx = (stage.scrollLeft + cx) / (img.offsetWidth || 1);
      const fy = (stage.scrollTop + cy) / (img.offsetHeight || 1);
      scale = newScale;
      img.style.width = scale * 100 + "%";
      stage.scrollLeft = fx * img.offsetWidth - cx;
      stage.scrollTop = fy * img.offsetHeight - cy;
    }
    function reset() {
      scale = 1;
      img.style.width = "100%";
      stage.scrollTop = 0;
      stage.scrollLeft = 0;
    }
    return { set, reset, scale: () => scale };
  }

  // Pinch, double-click and ctrl+wheel on the stage.
  function wireStageGestures(stage, zoom) {
    let pinch = null;
    const dist = (t) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    // A point on the stage, from a pointer's page position.
    const onStage = (x, y) => {
      const r = stage.getBoundingClientRect();
      return [x - r.left, y - r.top];
    };
    stage.addEventListener("touchstart", (e) => {
      if (e.touches.length !== 2) return;
      const [cx, cy] = onStage((e.touches[0].clientX + e.touches[1].clientX) / 2, (e.touches[0].clientY + e.touches[1].clientY) / 2);
      pinch = { d: dist(e.touches), s: zoom.scale(), cx, cy };
    }, { passive: true });
    stage.addEventListener("touchmove", (e) => {
      if (pinch && e.touches.length === 2) {
        e.preventDefault();
        zoom.set(pinch.s * (dist(e.touches) / pinch.d), pinch.cx, pinch.cy);
      }
    }, { passive: false });
    stage.addEventListener("touchend", (e) => {
      if (e.touches.length < 2) pinch = null;
    });
    stage.addEventListener("dblclick", (e) => zoom.set(zoom.scale() > 1 ? 1 : 2.5, ...onStage(e.clientX, e.clientY)));
    stage.addEventListener("wheel", (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      zoom.set(zoom.scale() * (e.deltaY < 0 ? 1.15 : 1 / 1.15), ...onStage(e.clientX, e.clientY));
    }, { passive: false });
  }

  // The viewer comes from the page's #image-viewer template, on the first picture opened.
  function buildViewer() {
    const el = document.getElementById("image-viewer").content.firstElementChild.cloneNode(true);
    document.body.appendChild(el);
    const stage = el.querySelector(".zoomer-stage");
    const img = stage.querySelector("img");
    const zoom = stageZoom(stage, img);
    let lastFocus = null;

    function close() {
      el.hidden = true;
      document.documentElement.classList.remove("zoomer-open");
      if (lastFocus) lastFocus.focus();
    }

    el.querySelector(".zoomer-bar").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const z = b.getAttribute("data-z");
      if (z === "in") zoom.set(zoom.scale() * 1.5);
      else if (z === "out") zoom.set(zoom.scale() / 1.5);
      else if (z === "fit") zoom.set(1);
      else if (z === "close") close();
    });
    wireStageGestures(stage, zoom);
    document.addEventListener("keydown", (e) => {
      if (el.hidden) return;
      HARTOps.trapTab(el, e);
      if (e.key === "Escape") close();
      if (e.key === "+" || e.key === "=") zoom.set(zoom.scale() * 1.5);
      if (e.key === "-") zoom.set(zoom.scale() / 1.5);
    });

    return {
      open(src, alt) {
        lastFocus = document.activeElement;
        img.src = src;
        img.alt = alt || "";
        el.hidden = false;
        document.documentElement.classList.add("zoomer-open");
        zoom.reset();
        el.querySelector(".zoomer-close").focus();
      },
    };
  }

  // —— Buttons ——
  // The page holds links (and names) that work without a script; with one, those marked data-button are buttons.
  function upgradeButtons() {
    each("[data-button]", (el) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = el.classList.contains("map-open") ? "map-open" : "customer";
      Object.assign(b.dataset, el.dataset);
      // data-button's own text, when it has one, names the button
      if (el.dataset.button && el.dataset.button !== "true") b.setAttribute("aria-label", el.dataset.button);
      b.append(...el.childNodes);
      el.replaceWith(b);
    });
  }

  function wireZoom() {
    let viewer = null;
    each("[data-zoom]", (b) => b.addEventListener("click", () => {
      const img = b.querySelector("img");
      viewer = viewer || buildViewer();
      viewer.open(img.currentSrc || img.src, img.alt);
    }));
  }

  // The standard or rotated drawing, in the page's first map figure.
  function wireOrientation() {
    const buttons = document.querySelectorAll(".seg button");
    buttons.forEach((b) => b.addEventListener("click", () => {
      buttons.forEach((o) => o.setAttribute("aria-pressed", o === b ? "true" : "false"));
      const img = document.querySelector(".map-figure img");
      // the build's WebP copy would stay in front of the new drawing
      if (img.parentElement.tagName === "PICTURE") img.parentElement.querySelectorAll("source").forEach((s) => s.remove());
      img.src = b.dataset.src;
    }));
  }

  // —— Customer cards (Destinations) ——
  function wireCustomers() {
    const dlg = document.querySelector(".customer-card");
    if (!dlg) return;
    const close = dlg.querySelector("[data-close]");
    const show = (name) => {
      const card = Array.from(document.querySelectorAll("template[data-card-for]")).find((t) => t.dataset.cardFor === name);
      dlg.replaceChildren(close, card.content.cloneNode(true));
    };
    // One waybill shows at a time: the one of the pressed line.
    const pick = (bill) => {
      const bills = Array.from(dlg.querySelectorAll("[data-bill]"));
      const inOrder = bills.map((b) => Number(b.dataset.bill)).sort((a, b) => a - b);
      const waybills = dlg.querySelectorAll("[data-waybill]");
      bills.forEach((b) => b.setAttribute("aria-pressed", b === bill ? "true" : "false"));
      waybills.forEach((w, i) => {
        w.hidden = inOrder[i] !== Number(bill.dataset.bill);
        if (!w.hidden) w.scrollIntoView({ block: "nearest" });
      });
    };
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg || e.target.closest("[data-close]")) return dlg.close();
      const bill = e.target.closest("[data-bill]");
      if (bill) pick(bill);
    });
    document.querySelector("main").addEventListener("click", (e) => {
      const b = e.target.closest("[data-customer], [data-yard]");
      if (!b) return;
      dlg.classList.toggle("yard-card", Boolean(b.dataset.yard));
      show(b.dataset.yard ? `yard:${b.dataset.yard}` : b.dataset.customer);
      dlg.showModal();
    });
  }

  // —— Printing ——
  function wirePrint() {
    each("[data-print]", (b) => b.addEventListener("click", () => window.print()));
    // Closed <details> do not print; open the ones marked for print, then put them back.
    let opened = [];
    window.addEventListener("beforeprint", () => {
      opened = Array.from(document.querySelectorAll("details[data-print-open]:not([open])"));
      opened.forEach((d) => {
        d.open = true;
      });
    });
    window.addEventListener("afterprint", () => {
      opened.forEach((d) => {
        d.open = false;
      });
      opened = [];
    });
  }

  // The publications shelf links here with #print: wait for the images, then open the print dialog.
  function printWhenReady() {
    const imgs = Array.from(document.querySelectorAll("main img"));
    Promise.all(imgs.map((img) => {
      img.loading = "eager";
      return img.complete ? null : new Promise((res) => {
        img.addEventListener("load", res);
        img.addEventListener("error", res);
      });
    })).then(() => {
      try {
        history.replaceState(null, "", location.pathname + location.search);
      } catch (e) {
        console.warn("crew: the #print stays in the address bar", e); // a file:// page may refuse it
      }
      setTimeout(() => window.print(), 150);
    });
  }

  function start() {
    upgradeButtons();
    wireTicks();
    wireZoom();
    wireOrientation();
    wireCustomers();
    wirePrint();
    if (location.hash === "#print") printWhenReady();
  }

  window.HARTCrew = { lib: { clampScale, stageZoom, readTicks, writeTicks } };
  if (typeof document !== "undefined" && document.querySelector) start();
})();
