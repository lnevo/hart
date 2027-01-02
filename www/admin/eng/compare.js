"use strict";

/* Build Times: the before and after tables and the list of tests. */
const compareNote = r => [r.note, !state.waits && r.id.startsWith("ci-") ? "Includes waiting." : ""].filter(Boolean).join(" ");

/* The fixed comparisons (build-times.js comparisons()): one table each, two windows of one population per row. */
function renderCompare() {
  const MIN = BT.MIN_N;
  const cell = x => x ? `<strong>${dur(x.median)}</strong> <span class="cmp-n">${COMMA(x.n)} runs, half of them ${dur(x.q1)} to ${dur(x.q3)}</span>` : `<span class="cmp-n">not recorded</span>`;
  document.getElementById("compare-body").innerHTML = BT.comparisons().map(c => {
    const rows = c.rows.map(r => {
      const ok = r.a && r.b && r.a.n >= MIN && r.b.n >= MIN;
      const d = ok ? r.b.median - r.a.median : null;
      const change = ok ? `<td class="num"><strong>${d === 0 ? "same" : dur(Math.abs(d)) + (d < 0 ? " faster" : " slower")}</strong><span class="cmp-n">${Math.abs(Math.round((d / r.a.median) * 100))} %</span></td>`
        : `<td class="num"><span class="cmp-n">${r.a && r.b ? "too few runs to compare" : "no runs on one side"}</span></td>`;
      return `<tr><td><span class="step-title">${esc(r.name)}</span>${compareNote(r) ? `<span class="step-desc">${esc(compareNote(r))}</span>` : ""}</td><td>${cell(r.a)}</td><td>${cell(r.b)}</td>${change}</tr>`;
    }).join("");
    return `<h3 class="cmp-head">${esc(c.title)}</h3><p class="cmp-what">${esc(c.what)}</p><div class="tbl-scroll" tabindex="0" role="region" aria-label="${esc(c.title)}"><table class="ledger"><thead><tr><th>Which runs</th><th>Before: ${esc(c.a.label)}</th><th>After: ${esc(c.b.label)}</th><th class="num">Difference</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }).join("");
}

/* The feed's test_shards (build_times_shards.py): one run of main, its checks job (three shards before 30 Dec), each one's jobs, each job's test
   files and each file's tests, from the job logs. testRun draws it under the tests job. */
const testSecs = n => n == null ? "not timed" : n < 10 ? n.toFixed(n < 1 ? 3 : 1) + " s" : Math.round(n) + " s";
const count = (n, word) => `${n} ${n === 1 ? word : word + "s"}`;
/* [reason, how many] of a file's skips, and how many the log counted without naming. */
function skipsOf(f) {
  const by = new Map();
  f[4].forEach(t => { if (t.length > 2) by.set(t[2], (by.get(t[2]) || 0) + 1); });
  const out = [...by];
  if (f[5]) out.push(["reason not in this run's log", f[5]]);
  return out;
}
function testList(f) {
  if (!f[4].length) return `<p class="sh-note">This run's log names none of this file's tests.</p>`;
  const rest = f[2] - f[4].length;
  return `<ul class="sh-tests">${f[4].map(t => `<li><span>${esc(t[0])}${t.length > 2 ? `<em>skipped: ${esc(t[2])}</em>` : ""}</span><b>${t.length > 2 ? "skipped" : testSecs(t[1])}</b></li>`).join("")}</ul>`
    + (rest > 0 ? `<p class="sh-note">${count(rest, "more test")} not named in this run's log.</p>` : "");
}
function fileBlock(f, about, key) {
  const skips = skipsOf(f), n = skips.reduce((a, x) => a + x[1], 0);
  return `<details class="sh-file" data-file="${key}"><summary><span>${esc(f[1])}<em>${esc(about || "")}</em>${n ? `<em class="sh-skip">${count(n, "test")} skipped: ${skips.map(x => `${esc(x[0])} (${x[1]})`).join("; ")}</em>` : ""}</span><b>${testSecs(f[3])}<small>${count(f[2], "test")}</small></b></summary><div></div></details>`;
}
function jobBlock(t, s, j, i) {
  const files = s.files.map((f, at) => [f, at]).filter(x => x[0][0] === j[0]);
  const n = files.reduce((a, x) => a + x[0][2], 0), skipped = files.reduce((a, x) => a + skipsOf(x[0]).reduce((b, k) => b + k[1], 0), 0);
  const what = (t.what || {})[j[0]];
  return `<details class="sh-job"><summary><span>${esc(j[0].split(" (")[0])}<em>${esc(what || "")}</em></span><b>${j[1]} s<small>${files.length ? count(n, "test") + (skipped ? `, ${skipped} skipped` : "") : "no unit tests"}</small></b></summary>`
    + (files.length ? files.map(x => fileBlock(x[0], (t.about || {})[x[0][1]], `${i}:${x[1]}`)).join("") : "") + "</details>";
}
/* A job's row opens and shuts its detail. */
document.getElementById("insp-body").addEventListener("click", e => {
  const tr = e.target.closest && e.target.closest("tr.job-row");
  if (!tr) return;
  const open = !traceState.openJobs.has(tr.dataset.job);
  traceState.openJobs[open ? "add" : "delete"](tr.dataset.job);
  tr.nextElementSibling.hidden = !open;
  tr.querySelector(".job-btn").setAttribute("aria-expanded", open);
});
/* A file's tests are drawn when it is first opened. */
document.getElementById("insp-body").addEventListener("toggle", e => {
  const d = e.target;
  if (!d.open || !d.dataset.file || d.lastElementChild.childElementCount) return;
  const [i, at] = d.dataset.file.split(":").map(Number);
  d.lastElementChild.innerHTML = testList(BT.feed().test_shards.shards[i].files[at]);
}, true);
