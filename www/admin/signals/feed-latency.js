// The latency charts.
function hartLatencyRows(hourly) {
  if (!Array.isArray(hourly)) return { error: "Missing hourly" };
  if (!hourly.length) return { rows: [] };
  const last = hourly[hourly.length - 1];
  if (!last || typeof last.t !== "string" || Number.isNaN(Date.parse(last.t))) return { error: "Missing t" };
  const x1 = Date.parse(last.t) + 3600e3;
  const x0 = x1 - 14 * 864e5;
  const rows = [];
  for (const hour of hourly) {
    if (!hour || typeof hour !== "object" || typeof hour.t !== "string" || Number.isNaN(Date.parse(hour.t))) return { error: "Missing t" };
    const t = Date.parse(hour.t);
    if (t >= x0 && t < x1) rows.push(hour);
  }
  return { rows };
}

function hartSeriesNumber(hour, key) {
  if (!hour || typeof hour !== "object" || !(key in hour) || hour[key] == null) return null;
  if (typeof hour[key] !== "number" || !Number.isFinite(hour[key])) return false;
  return hour[key];
}

function hartNs(name) {
  return document.createElementNS("http://www.w3.org/2000/svg", name);
}

function hartSvgIndex(svg, count, event) {
  const box = svg.getBoundingClientRect();
  if (!box.width) return count - 1;
  const i = Math.floor((event.clientX - box.left) / box.width * count);
  return Math.max(0, Math.min(count - 1, i));
}

function hartScale(peak) {
  const goal = peak > 0 ? peak * 1.08 : 1;
  const rough = goal / 4;
  const pow = Math.pow(10, Math.floor(Math.log10(rough)));
  const frac = rough / pow;
  const step = (frac <= 1 ? 1 : frac <= 2 ? 2 : frac <= 5 ? 5 : 10) * pow;
  const top = Math.ceil((goal - step * 1e-6) / step) * step;
  const ticks = [];
  for (let v = 0; v < top - step * 0.01; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  ticks.push(top);
  return { top, ticks };
}

function hartTickText(v) {
  const r = Math.round(v * 10) / 10;
  return Math.abs(r - Math.round(r)) < 0.05 ? String(Math.round(r)) : r.toFixed(1);
}

function hartAxisLabels(ticks, unit) {
  const high = ticks[ticks.length - 1];
  return ticks.slice().reverse().map(v => hartTickText(v) + (v === high && unit ? " " + unit : ""));
}

function hartDay(iso) {
  const t = typeof iso === "string" ? Date.parse(iso) : NaN;
  if (Number.isNaN(t)) return "";
  const d = new Date(t);
  const mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return d.getDate() + " " + mon[d.getMonth()];
}

function hartAxisDays(rows) {
  const n = rows.length;
  if (!n) return [];
  const picks = n < 4 ? [0, n - 1] : [0, Math.round((n - 1) / 3), Math.round(2 * (n - 1) / 3), n - 1];
  const out = [];
  picks.forEach(i => {
    const row = rows[i];
    const label = hartDay(row && row.t);
    if (!label || out.indexOf(label) !== -1) return;
    out.push(label);
  });
  return out;
}

function hartMountAxes(host, svg, labels, days) {
  if (!host) return;
  host.classList.add("axes");
  const y = document.createElement("div");
  y.className = "y-axis";
  labels.forEach(text => {
    const s = document.createElement("span");
    s.textContent = text;
    y.append(s);
  });
  const x = document.createElement("div");
  x.className = "x-axis";
  days.forEach(text => {
    const s = document.createElement("span");
    s.textContent = text;
    x.append(s);
  });
  host.replaceChildren(y, svg, x);
}

function hartDrawGrid(svg, n, top, ticks) {
  ticks.forEach(v => {
    const y = 0.5 + (1 - v / top) * 99;
    const line = hartNs("line");
    line.setAttribute("x1", "0");
    line.setAttribute("x2", String(n));
    line.setAttribute("y1", String(y));
    line.setAttribute("y2", String(y));
    line.setAttribute("stroke", v === 0 ? "rgba(247,236,214,.7)" : "rgba(247,236,214,.28)");
    line.setAttribute("stroke-width", "1");
    line.setAttribute("vector-effect", "non-scaling-stroke");
    svg.append(line);
  });
}

function hartLatencySvg(rows, key, lossKey, color, top, ticks) {
  const scale = top > 0 ? top : 1;
  const svg = hartNs("svg");
  svg.setAttribute("viewBox", "0 0 " + rows.length + " 100");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "slider");
  svg.setAttribute("tabindex", "0");
  svg.setAttribute("aria-label", "Hourly median latency");
  svg.setAttribute("aria-valuemin", "0");
  svg.setAttribute("aria-valuemax", String(Math.max(0, rows.length - 1)));
  svg.style.color = color;
  hartDrawGrid(svg, rows.length, scale, ticks);
  let segment = [];
  const losses = [];
  const flush = () => {
    if (!segment.length) return;
    if (segment.length < 2) {
      segment.forEach(point => {
        const mark = hartNs("rect");
        mark.setAttribute("x", String(point.i));
        mark.setAttribute("y", String(point.y));
        mark.setAttribute("width", "1");
        mark.setAttribute("height", "2");
        mark.setAttribute("fill", color);
        svg.append(mark);
      });
    } else {
      const line = hartNs("polyline");
      line.setAttribute("fill", "none");
      line.setAttribute("stroke", color);
      line.setAttribute("stroke-width", "1.7");
      line.setAttribute("vector-effect", "non-scaling-stroke");
      line.setAttribute("points", segment.map(point => point.i + "," + point.y).join(" "));
      svg.append(line);
    }
    segment = [];
  };
  rows.forEach((hour, i) => {
    const value = hartSeriesNumber(hour, key);
    if (typeof value !== "number") {
      flush();
      return;
    }
    segment.push({ i, y: 0.5 + (1 - value / scale) * 99 });
    const loss = lossKey ? hartSeriesNumber(hour, lossKey) : 0;
    if (typeof loss === "number" && loss > 0) losses.push(i);
  });
  flush();
  losses.forEach(i => {
    const tick = hartNs("rect");
    tick.setAttribute("x", String(i));
    tick.setAttribute("y", "86");
    tick.setAttribute("width", "2");
    tick.setAttribute("height", "13.5");
    tick.setAttribute("fill", "#ff8278");
    svg.append(tick);
  });
  return svg;
}

function hartDrawLatency(id, rows, key, lossKey, color) {
  const chart = document.getElementById(id);
  if (!chart) return;
  const note = chart.querySelector("p");
  const plot = chart.querySelector(".plot");
  const output = chart.querySelector("output");
  const clear = message => {
    if (note) note.textContent = message;
    if (plot) plot.replaceChildren();
    if (output) output.textContent = "";
  };
  if (rows.some(hour => hartSeriesNumber(hour, key) === false)) {
    clear("Missing " + key);
    return;
  }
  if (lossKey && rows.some(hour => hartSeriesNumber(hour, lossKey) === false)) {
    clear("Missing " + lossKey);
    return;
  }
  const nums = rows.map(hour => hartSeriesNumber(hour, key)).filter(value => typeof value === "number");
  if (!nums.length) {
    clear("No samples in the last 14 days.");
    return;
  }
  const sorted = nums.slice().sort((a, b) => a - b);
  const mid = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.5))];
  const peak = Math.max.apply(null, nums);
  const scale = hartScale(peak);
  if (note) note.textContent = "Median " + hartNum1(mid) + " ms · Peak " + hartNum1(peak) + " ms";
  const svg = hartLatencySvg(rows, key, lossKey, color, scale.top, scale.ticks);
  hartMountAxes(plot, svg, hartAxisLabels(scale.ticks, "ms"), hartAxisDays(rows));
  const show = index => {
    const hour = rows[index];
    const value = hartSeriesNumber(hour, key);
    const loss = lossKey ? hartSeriesNumber(hour, lossKey) : 0;
    let label = hartAt(hour && hour.t, "t");
    if (typeof value === "number") label += " · " + hartNum1(value) + " ms";
    if (typeof loss === "number" && loss > 0) label += " · " + hartNum1(loss) + "% loss";
    if (output) output.textContent = label;
    svg.setAttribute("aria-valuenow", String(index));
    svg.setAttribute("aria-valuetext", label);
  };
  show(rows.length - 1);
  svg.addEventListener("pointerdown", event => show(hartSvgIndex(svg, rows.length, event)));
  svg.addEventListener("pointermove", event => show(hartSvgIndex(svg, rows.length, event)));
  svg.addEventListener("keydown", event => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (event.preventDefault) event.preventDefault();
    const now = Number(svg.getAttribute("aria-valuenow"));
    const next = (Number.isFinite(now) ? now : 0) + (event.key === "ArrowRight" ? 1 : -1);
    show(Math.max(0, Math.min(rows.length - 1, next)));
  });
}

function hartPaintLatency(net) {
  const specs = [
    ["chart-inet", "inet", "inet_loss", "#80c6e2"],
    ["chart-orbi", "orbi", null, "#80c6e2"],
    ["chart-pi", "pi", "pi_loss", "#80dbb1"]
  ];
  const fail = message => specs.forEach(spec => hartDrawLatencyFail(spec[0], message));
  if (!net || !net.ok) {
    fail(net && net.error ? net.error : "Could not read netdata.json");
    return;
  }
  const sliced = hartLatencyRows(net.data && net.data.hourly);
  if (sliced.error) {
    fail(sliced.error);
    return;
  }
  specs.forEach(spec => hartDrawLatency(spec[0], sliced.rows, spec[1], spec[2], spec[3]));
}

function hartDrawLatencyFail(id, message) {
  const chart = document.getElementById(id);
  if (!chart) return;
  const note = chart.querySelector("p");
  const plot = chart.querySelector(".plot");
  const output = chart.querySelector("output");
  if (note) note.textContent = message;
  if (plot) plot.replaceChildren();
  if (output) output.textContent = "";
}
