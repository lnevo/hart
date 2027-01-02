// The Build times card: one row per measure (admin/build-times.js, measures() and line()): CI time, GitHub checks and Make ready
// are medians over the default range with n; First-try pass is over the same time, with an arrow against the time before once
// both sides have MIN_N. A measure with none in that time says "not recorded yet". The tiles are on Engineering.
function hartRow(m) {
  const t = HartBuildTimes.line(m);
  const names = { up: "up", down: "down", same: "flat" };
  return '<a class=row href="/admin/eng/#builds"><span>' + t.label + '</span><b>' + t.value +
    (t.arrow ? ' <small title="' + names[m.trend] + ' against ' + HartBuildTimes.RANGE_WORDS[HartBuildTimes.DEFAULT_RANGE].replace("last ", "the ") + ' before">' + t.arrow + "</small>" : "") + "</b></a>";
}

function hartPaintWall() {
  const node = document.getElementById("wall-rows");
  if (!HartBuildTimes.feed()) { node.innerHTML = '<p class="sub">not recorded</p>'; return; }
  node.innerHTML = HartBuildTimes.measures().map(hartRow).join("");
  const B = HartBuildTimes;
  document.getElementById("wall-note").textContent = "Medians of the " + B.RANGE_WORDS[B.DEFAULT_RANGE] + ", with the number of runs (n). The First-try pass arrow is against " + B.RANGE_WORDS[B.DEFAULT_RANGE].replace("last ", "the ") + " before, once both have " + B.MIN_N + ".";
}
HartBuildTimes.onLoad(hartPaintWall);
hartPaintWall();

