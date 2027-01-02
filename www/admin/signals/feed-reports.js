// The radio table, day by day, tickets, tools and footer.
function hartPaintRadios(net) {
  const bands = document.getElementById("bands"), table = document.getElementById("radios");
  const h2 = document.querySelector("#channels h2");
  if (h2) h2.textContent = "Wi-Fi channels";
  if (!bands || !table) return;
  hartNetClear(bands);
  hartNetClear(table);
  const err = hartNetErr(net);
  const radios = !err && Array.isArray(net.data.radios) ? net.data.radios.filter(r => r && typeof r === "object") : [];
  if (err || !radios.length) {
    const msg = err || "The devices did not answer.";
    bands.append(hartEl("p", msg));
    table.append(hartEl("p", msg));
    return;
  }
  const legend = document.querySelector("#channels > p");
  if (legend) legend.textContent = "Blue · Orbi \u00a0 Gold · other devices \u00a0 Dashed · assumed \u00a0 Shaded · radar check (DFS)";
  // One row, three columns: 2.4 GHz, low 5 GHz (channels 36 to 64), high 5 GHz (channel 100 and up).
  const low5 = r => typeof r.low === "number" ? r.low < 5400 : Number(r.channel) < 100;
  [["2.4", "2.4 GHz", 2400, 2484, r => String(r.band) === "2.4"],
   ["5", "5 GHz low", 5150, 5400, r => String(r.band) === "5" && low5(r)],
   ["5", "5 GHz high", 5450, 5850, r => String(r.band) === "5" && !low5(r)]].forEach(([band, title, lo, hi, pick]) => {
    const col = hartEl("div", null);
    col.append(hartEl("h3", title));
    const pos = (a, b) => {
      const l = Math.max(0, Math.min(100, 100 * (a - lo) / (hi - lo)));
      const r = Math.max(l, Math.min(100, 100 * (b - lo) / (hi - lo)));
      return [l, r - l];
    };
    const mine = radios.filter(pick);
    if (!mine.length) col.append(hartEl("p", "No radio on this band"));
    mine.forEach(r => {
      col.append(hartEl("p", hartNetText(r.owner) + " · " + hartNetText(r.role) + " · Ch " + hartNetText(r.channel)));
      const track = hartEl("div", null, { class: "track" });
      if (band === "5") [[5250, 5350], [5470, 5730]].filter(([a, b]) => a >= lo && b <= hi).forEach(([a, b]) => {
        const [l, w] = pos(a, b);
        const dfs = hartEl("i", null);
        dfs.style.cssText = "background:#bea080;left:" + l + "%;width:" + w + "%";
        track.append(dfs);
      });
      if (typeof r.low === "number" && typeof r.high === "number") {
        const [l, w] = pos(r.low, r.high);
        const color = r.owner === "Orbi" ? "#80c6e2" : "#efc376";
        const bar = hartEl("i", null);
        bar.style.cssText = "left:" + l + "%;width:" + w + "%;" +
          (r.source === "assumed" ? "background:none;border:2px dashed " + color : "background:" + color);
        track.append(bar);
      }
      col.append(track);
    });
    bands.append(col);
  });
  table.append(hartNetTable(["Device", "Carries", "GHz", "Channel", "Width (MHz)", "Range (MHz)", "Clients", "Source"],
    radios.map(r => [hartNetText(r.owner), hartNetText(r.role), hartNetText(r.band), hartNetText(r.channel), hartNetText(r.width),
      hartNetText(r.low) + "–" + hartNetText(r.high), hartNetText(r.clients), hartNetText(r.source)])));
}

function hartPaintDays(net) {
  const h2 = document.querySelector("#days h2");
  if (h2) h2.textContent = "Day by day";
  const box = document.getElementById("daily");
  const note = document.querySelector("#days > p:last-child");
  if (note) note.textContent = "Fixed rules, not a reading. Gold / red marks in ms · Internet 25 / 60 (p95 35 / 100) · Router 15 / 40 · Pi 35 / 80 (p95 100 / 200)";
  if (!box) return;
  hartNetClear(box);
  const err = hartNetErr(net);
  if (err) { box.append(hartEl("p", err)); return; }
  const days = Array.isArray(net.data.daily) ? net.data.daily.filter(r => r && typeof r === "object") : [];
  if (!days.length) { box.append(hartEl("p", "Missing daily")); return; }
  days.sort((a, b) => String(b.d).localeCompare(String(a.d)));
  const ts = net.data.now && net.data.now.ts;
  let today = null;
  if (typeof ts === "string" && /^\d{4}-\d{2}-\d{2}/.test(ts)) today = ts.slice(0, 10);
  else if (typeof ts === "string" && !Number.isNaN(Date.parse(ts))) {
    const t = new Date(ts);
    today = t.getFullYear() + "-" + String(t.getMonth() + 1).padStart(2, "0") + "-" + String(t.getDate()).padStart(2, "0");
  }
  const lat = (v, m) => {
    const t = hartNetNum1(v);
    if (t === null) return "·";
    return { text: t, cls: v >= m[1] ? "red" : v >= m[0] ? "gold" : "" };
  };
  const plain = v => (v == null || v === "") ? "·" : hartNetText(v);
  const mb = v => typeof v === "number" && Number.isFinite(v) ? String(Math.round(v)) : "·";
  const rows = days.map(r => {
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const day = /^\d{4}-\d{2}-\d{2}$/.test(String(r.d)) ? Number(String(r.d).slice(8, 10)) + " " + months[Number(String(r.d).slice(5, 7)) - 1] : hartNetText(r.d);
    return [day + (today && r.d === today ? " so far" : ""), plain(r.n), lat(r.inet, HART_DAY_MARKS.inet), lat(r.inet95, HART_DAY_MARKS.inet95),
      lat(r.orbi, HART_DAY_MARKS.orbi), lat(r.pi, HART_DAY_MARKS.pi), lat(r.pi95, HART_DAY_MARKS.pi95),
      plain(r.inet_loss), plain(r.pi_loss), plain(r.pi_down), mb(r.down_mb), mb(r.up_mb)];
  });
  box.append(hartNetTable(["Day", "Samples", "Inet", "Inet p95", "Router", "Pi", "Pi p95", "Inet loss", "Pi loss", "Pi down", "MB ↓", "MB ↑"], rows));
}

function hartPaintTests(net) {
  const sec = document.getElementById("tests");
  if (!sec) return;
  const h2 = sec.querySelector(".subh");
  while (h2 && h2.nextSibling) sec.removeChild(h2.nextSibling);
  if (h2) h2.textContent = "Tests";
  const err = hartNetErr(net);
  if (err) { sec.append(hartEl("p", err)); return; }
  const list = Array.isArray(net.data.experiments) ? net.data.experiments.filter(e => e && typeof e === "object") : [];
  if (!list.length) { sec.append(hartEl("p", "No test is in the feed.")); return; }
  list.forEach(e => {
    const item = hartEl("div", null);
    item.append(hartEl("h3", hartNetText(e.device) + " · " + hartNetText(e.title)));
    const s = Date.parse(e.start), j = Date.parse(e.judge);
    const span = Number.isNaN(s) || Number.isNaN(j) ? "·" : Math.round((j - s) / 86400000) + " days";
    item.append(hartEl("p", "State · " + hartNetText(e.state)));
    item.append(hartEl("p", "Change · " + hartNetText(e.change)));
    item.append(hartEl("p", "Start to judge · " + span));
    item.append(hartEl("p", "Last result · " + hartNetText(e.last_result)));
    item.append(hartEl("p", "Last check · " + (hartWhen(e.last_check) || "·")));
    item.append(hartEl("p", "Baseline · " + hartNetText(e.baseline)));
    const det = hartEl("details", null);
    det.append(hartEl("summary", "Rollback"), hartEl("p", hartNetText(e.rollback)));
    item.append(det);
    sec.append(item);
  });
}

function hartPaintOpen(net) {
  const sec = document.getElementById("open");
  if (!sec) return;
  const h2 = sec.querySelector(".subh");
  while (h2 && h2.nextSibling) sec.removeChild(h2.nextSibling);
  if (h2) h2.textContent = "Open decisions";
  const err = hartNetErr(net);
  if (err) { sec.append(hartEl("p", err)); return; }
  const list = Array.isArray(net.data.open) ? net.data.open.filter(e => e && typeof e === "object") : [];
  if (!list.length) { sec.append(hartEl("p", "None")); return; }
  list.forEach(e => {
    const item = hartEl("div", null);
    item.append(hartEl("p", hartNetText(e.title), { class: "gold" }), hartEl("p", hartNetText(e.text)));
    sec.append(item);
  });
}

function hartPaintTools(net) {
  const h2 = document.querySelector("#tools h2");
  if (h2) h2.textContent = "Tools and monitors";
  const box = document.getElementById("monitors");
  if (!box) return;
  hartNetClear(box);
  const err = hartNetErr(net);
  if (err) { box.append(hartEl("p", err)); return; }
  const list = Array.isArray(net.data.tools) ? net.data.tools.filter(e => e && typeof e === "object") : [];
  if (!list.length) { box.append(hartEl("p", "None")); return; }
  box.append(hartNetTable(["Monitor", "Runs on", "Since", "Reading"],
    list.map(t => [hartNetText(t.name), hartNetText(t.where), hartWhen(t.since) || "·", hartNetText(t.what)])));
}

function hartPaintFoot(net) {
  const span = document.querySelector("footer .push");
  if (!span) return;
  const err = hartNetErr(net);
  if (err) { span.textContent = err; return; }
  const d = net.data;
  const n = typeof d.samples === "number" && Number.isFinite(d.samples) ? d.samples.toLocaleString("en-US") : hartNetText(d.samples);
  span.textContent = n + " checks since " + (hartWhen(d.first) || "·") + " · Built " + (hartWhen(d.generated) || "·");
}

