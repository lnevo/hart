// The lamps, the tiles and the usage chart from the feeds.

function hartPaintNetwork(net, layout) {
  const line = document.getElementById("jmri-line");
  const lamps = got => {
    HART_LAMPS.forEach(([key, label]) => {
      const node = document.getElementById("lamp-" + key);
      if (!node) return;
      if (!got.ok) {
        node.textContent = "● " + label + " " + got.error;
        node.setAttribute("data-lamp", "unknown");
        return;
      }
      const box = got.data.lamps;
      if (!box || typeof box !== "object" || !(key in box)) { node.textContent = "● " + label + " Missing"; node.setAttribute("data-lamp", "unknown"); return; }
      const state = hartLamp(box[key]);
      node.textContent = "● " + label + " " + (state || "Missing");
      const shown = state || "Missing";
      node.setAttribute("data-lamp", shown === "on" || shown === "off" ? shown : "unknown");
    });
  };
  lamps(layout);
  if (!net.ok) {
    line.textContent = net.error;
    line.setAttribute("data-lamp", "unknown");
  } else if (!net.data.now || typeof net.data.now !== "object" || !("jmri_up" in net.data.now)) {
    line.textContent = "Missing jmri_up";
    line.setAttribute("data-lamp", "unknown");
  } else if (net.data.now.jmri_up === true) {
    line.textContent = "JMRI running";
    line.setAttribute("data-lamp", "on");
  } else if (net.data.now.jmri_up === false) {
    line.textContent = "JMRI down";
    line.setAttribute("data-lamp", "off");
  } else {
    line.textContent = "Missing jmri_up";
    line.setAttribute("data-lamp", "unknown");
  }

  const light = document.querySelector("#stats i.light");
  const stat = light && light.closest("a");
  if (!stat) return;
  const note = stat.querySelector("p");
  if (note) note.textContent = line.textContent;
  const dots = stat.querySelectorAll("i.light");
  dots.forEach((dot, index) => {
    const pair = HART_LAMPS[index];
    if (!pair) return;
    const [key, label] = pair;
    let state = layout.ok ? "Missing" : layout.error;
    if (layout.ok) {
      const box = layout.data.lamps;
      if (box && typeof box === "object" && (key in box)) state = hartLamp(box[key]) || "Missing";
      else state = "Missing";
    }
    dot.title = label + " " + state;
    dot.setAttribute("data-lamp", state === "on" || state === "off" ? state : "unknown");
    let cap = dot.nextElementSibling;
    if (!cap || !cap.classList.contains("lamp-state")) {
      cap = hartEl("span", null, { class: "lamp-state" });
      dot.after(cap);
    }
    cap.textContent = state;
  });
  const strong = stat.querySelector("strong");
  if (strong) {
    const box = layout.ok && layout.data ? layout.data.lamps : null;
    if (box && typeof box === "object" && !Array.isArray(box)) {
      const up = HART_LAMPS.filter(pair => box[pair[0]] === "on").length;
      strong.replaceChildren(document.createTextNode(up + "/4 "), hartEl("span", "up"));
      strong.classList.remove("msg");
    } else {
      strong.replaceChildren(document.createTextNode(layout.ok ? "Missing" : (layout.error || "Missing")));
      strong.classList.add("msg");
    }
  }
}

function hartPaintUsage(net) {
  const chart = document.getElementById("chart-use");
  const month = document.getElementById("month");
  if (!chart) return;
  const head = chart.querySelector("h3");
  if (head) head.textContent = "Internet usage";
  const output = chart.querySelector("output");
  const fail = message => {
    const old = chart.querySelector("svg");
    if (old) old.remove();
    if (output) output.textContent = message;
    if (month) month.textContent = message;
  };
  if (!net || !net.ok || !net.data) {
    fail(net && net.error ? net.error : "Could not read netdata.json");
    return;
  }
  const usable = v => typeof v === "number" && Number.isFinite(v);
  const rows = (Array.isArray(net.data.usage) ? net.data.usage : []).filter(r =>
    r && typeof r === "object" && typeof r.t === "string" && hartWhen(r.t) && usable(r.down) && usable(r.up));
  if (!rows.length) {
    fail("No usage rows");
    return;
  }
  const peak = Math.max.apply(null, rows.map(r => r.down + r.up)) || 1;
  const usageGb = peak >= 512;
  const scale = hartScale(usageGb ? peak / 1024 : peak);
  const topMb = usageGb ? scale.top * 1024 : scale.top;
  const svg = hartNs("svg");
  svg.setAttribute("viewBox", "0 0 " + rows.length + " 100");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "slider");
  svg.setAttribute("tabindex", "0");
  svg.setAttribute("aria-label", "Hourly usage");
  svg.setAttribute("aria-valuemin", "0");
  svg.setAttribute("aria-valuemax", String(rows.length - 1));
  svg.setAttribute("aria-valuenow", String(rows.length - 1));
  svg.style.color = "#80c6e2";
  const bar = (i, y, h, fill) => {
    const r = hartNs("rect");
    r.setAttribute("x", String(i));
    r.setAttribute("y", String(y));
    r.setAttribute("width", ".78");
    r.setAttribute("height", String(h));
    r.setAttribute("fill", fill);
    svg.append(r);
  };
  const ticksMb = usageGb ? scale.ticks.map(v => v * 1024) : scale.ticks;
  hartDrawGrid(svg, rows.length, topMb, ticksMb);
  rows.forEach((r, i) => {
    const yOf = v => 0.5 + (1 - v / topMb) * 99;
    bar(i, yOf(r.down + r.up), r.down / topMb * 99, "#80c6e2");
    bar(i, yOf(r.up), r.up / topMb * 99, "#efc376");
  });
  const frame = document.createElement("div");
  hartMountAxes(frame, svg, hartAxisLabels(scale.ticks, usageGb ? "GB" : "MB"), hartAxisDays(rows));
  const old = chart.querySelector(".axes") || chart.querySelector("svg");
  if (old) old.replaceWith(frame);
  else if (output) output.before(frame);
  else chart.append(frame);
  const show = index => {
    const r = rows[index];
    const label = hartWhen(r.t) + " · " + hartFormat(r.down) + " MB ↓ " + hartFormat(r.up) + " MB ↑" + (r.est === true ? " · estimated" : "");
    if (output) output.textContent = label;
    svg.setAttribute("aria-valuenow", String(index));
    svg.setAttribute("aria-valuetext", label);
  };
  show(rows.length - 1);
  svg.addEventListener("pointerdown", e => show(hartSvgIndex(svg, rows.length, e)));
  svg.addEventListener("pointermove", e => show(hartSvgIndex(svg, rows.length, e)));
  svg.addEventListener("keydown", e => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const now = Number(svg.getAttribute("aria-valuenow"));
    show(Math.max(0, Math.min(rows.length - 1, (Number.isFinite(now) ? now : 0) + (e.key === "ArrowRight" ? 1 : -1))));
  });
  if (month) {
    const d = net.data.now && typeof net.data.now === "object" ? net.data.now : {};
    const gb = v => usable(v) ? (v / 1024).toFixed(2) : null;
    const pair = (a, b) => (gb(a) == null ? "Missing" : gb(a) + " GB ↓") + " / " + (gb(b) == null ? "Missing" : gb(b) + " GB ↑");
    const since = hartWhen(net.data.traffic_meter_since);
    month.textContent = (since ? "Orbi traffic meter since " + since + " · " : "") +
      "Today " + pair(d.today_down_mb, d.today_up_mb) + " · Month " + pair(d.month_down_mb, d.month_up_mb);
  }
}

function hartNum1(n) {
  if (typeof n !== "number" || !Number.isFinite(n)) return null;
  const r = Math.round(n * 10) / 10;
  return String(r);
}

// The tile keeps its chart: the sample drawing is cleared and redrawn from the feed (lines from hourly, bars from usage); with no series the chart area stays empty.
function hartSpark(svg, series) {
  while (svg.firstChild) svg.removeChild(svg.firstChild);
  svg.removeAttribute("viewBox");
  if (!series || !series.length) return;
  const n = series.length;
  svg.setAttribute("viewBox", "0 0 " + n + " 100");
  svg.setAttribute("preserveAspectRatio", "none");
  if (Array.isArray(series[0])) {
    const peak = Math.max.apply(null, series.map(r => r[0] + r[1])) || 1;
    series.forEach((r, i) => {
      const hd = 95 * r[0] / peak, hu = 95 * r[1] / peak;
      [[100 - hd - hu, hu, "0.45"], [100 - hd, hd, "1"]].forEach(([y, h, o]) => {
        const bar = hartNs("rect");
        bar.setAttribute("x", String(i));
        bar.setAttribute("width", "0.78");
        bar.setAttribute("y", String(y));
        bar.setAttribute("height", String(h));
        bar.setAttribute("fill", "currentColor");
        bar.setAttribute("opacity", o);
        svg.append(bar);
      });
    });
    return;
  }
  const peak = Math.max.apply(null, series) || 1;
  const points = series.map((v, i) => i + "," + (95 - v * 86 / peak)).join(" ");
  const area = hartNs("polygon");
  area.setAttribute("points", "0,100 " + points + " " + (n - 1) + ",100");
  area.setAttribute("fill", "currentColor");
  area.setAttribute("opacity", ".12");
  const line = hartNs("polyline");
  line.setAttribute("points", points);
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "1.7");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(area, line);
}

function hartLastHours(net, key) {
  const rows = Array.isArray(net.data.hourly) ? net.data.hourly : [];
  return rows.map(r => (r && typeof r[key] === "number" && Number.isFinite(r[key]) ? r[key] : null)).filter(v => v !== null).slice(-24);
}

function hartLastUsage(net) {
  const rows = Array.isArray(net.data.usage) ? net.data.usage : [];
  return rows.filter(r => r && typeof r.down === "number" && typeof r.up === "number").slice(-24).map(r => [r.down, r.up]);
}

function hartFillStat(anchor, name, n, unit, sub, series) {
  if (!anchor || n == null) return;
  const small = anchor.querySelector("small");
  const strong = anchor.querySelector("strong");
  const note = anchor.querySelector("p");
  if (!small || !strong || !note) return;
  small.textContent = name;
  strong.replaceChildren(document.createTextNode(n + " "), hartEl("span", unit));
  strong.classList.toggle("msg", !/^[\d.,-]/.test(String(n)));
  const svg = anchor.querySelector("svg");
  if (svg) hartSpark(svg, series);
  note.textContent = sub;
}

function hartWasLive(anchor) {
  const small = anchor && anchor.querySelector("small");
  return Boolean(small && small.textContent && !/^Sample/.test(small.textContent));
}

function hartPaintNetFigures(net) {
  const stats = document.querySelectorAll("#stats a.stat");
  if (stats.length < 4) return;
  const names = ["Internet", "Orbi router", "Usage today", "RPi-JMRI"];
  const unread = net && net.error ? net.error : "Could not read";
  if (!net || !net.ok || !net.data || !net.data.now || typeof net.data.now !== "object") {
    names.forEach((name, i) => {
      if (hartWasLive(stats[i])) hartFillStat(stats[i], name, unread, "", "");
    });
    return;
  }
  const now = net.data.now;
  const ts = typeof now.ts === "string" ? Date.parse(now.ts) : NaN;
  const old = Number.isNaN(ts) || Date.now() - ts > 15 * 60 * 1000;
  const mark = text => (old && text ? "Stale · " + text : text);
  const wan = now.wan_ok === true ? "WAN up" : now.wan_ok === false ? "WAN down" : "";
  const loss = typeof now.inet_loss === "number" ? hartNum1(now.inet_loss) + "% loss" : "";
  const inet = [wan, loss].filter(Boolean).join(" · ");
  if (hartNum1(now.inet_ms) && inet) hartFillStat(stats[0], "Internet", hartNum1(now.inet_ms), "ms", mark(inet), hartLastHours(net, "inet"));
  else if (hartWasLive(stats[0])) hartFillStat(stats[0], "Internet", "Missing", "", "");
  const link = typeof now.orbi_wan_link === "string" ? now.orbi_wan_link : "";
  const linkOk = link && link.length < 24 && !/\d{1,3}(\.\d{1,3}){3}/.test(link);
  if (hartNum1(now.orbi_ms)) hartFillStat(stats[1], "Orbi router", hartNum1(now.orbi_ms), "ms", mark(linkOk ? link : ""), hartLastHours(net, "orbi"));
  else if (hartWasLive(stats[1])) hartFillStat(stats[1], "Orbi router", "Missing", "", "");
  if (typeof now.today_down_mb === "number" && typeof now.today_up_mb === "number") {
    hartFillStat(stats[2], "Usage today", (now.today_down_mb / 1024).toFixed(2), "GB ↓", mark((now.today_up_mb / 1024).toFixed(2) + " GB ↑"), hartLastUsage(net));
  } else if (hartWasLive(stats[2])) hartFillStat(stats[2], "Usage today", "Missing", "", "");
  let worst = null;
  if (Array.isArray(net.data.hourly)) {
    const cut = Date.now() - 864e5;
    net.data.hourly.forEach(hour => {
      const t = hour && typeof hour.t === "string" ? Date.parse(hour.t) : NaN;
      if (Number.isNaN(t) || t < cut || typeof hour.pi_loss !== "number") return;
      if (worst == null || hour.pi_loss > worst) worst = hour.pi_loss;
    });
  }
  const piSub = worst != null ? "24h worst · " + hartNum1(worst) + "% loss" : (typeof now.pi_loss === "number" ? hartNum1(now.pi_loss) + "% loss" : "");
  if (hartNum1(now.pi_ms) && piSub) hartFillStat(stats[3], "RPi-JMRI", hartNum1(now.pi_ms), "ms", mark(piSub), hartLastHours(net, "pi"));
  else if (hartWasLive(stats[3])) hartFillStat(stats[3], "RPi-JMRI", "Missing", "", "");
}


