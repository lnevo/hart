/* hart-wire */

function hartOverdueCount(projects, nowMs) {
  let n = 0;
  for (const p of projects) {
    if (!Array.isArray(p.lanes)) return null;
    for (const lane of p.lanes) if (hartOverdue(lane, nowMs)) n += 1;
  }
  return n;
}

function hartLaneWords(lane) {
  const note = lane && typeof lane.text === "string" ? lane.text : "";
  const what = lane && typeof lane.what === "string" ? lane.what : "";
  if (!what) return note;
  if (note && note !== what && !/^worktree\b/.test(note)) return what + " — " + note;
  return what;
}

const HART_HREF = {
  "#card-overall": "project",
  "#card-agent": "ax",
  "#card-code": "code",
  "#card-data": "data",
  "#card-ux": "ux"
};

