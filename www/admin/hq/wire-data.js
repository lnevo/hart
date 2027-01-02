/* hart-wire */
const HART_HOSTS = [["pi", "Pi"], ["win", "Windows"], ["website", "Site"]];

function hartAges(at, now) {
  const t = typeof at === "string" ? Date.parse(at) : NaN;
  if (Number.isNaN(t)) return null;
  const mins = Math.max(0, Math.round((now - t) / 60000));
  if (mins < 60) {
    return { short: mins + "m", long: mins === 1 ? "1 minute ago" : mins + " minutes ago" };
  }
  if (mins < 60 * 48) {
    const h = Math.floor(mins / 60);
    return { short: h + "h", long: h === 1 ? "1 hour ago" : h + " hours ago" };
  }
  const d = Math.floor(mins / (60 * 24));
  return { short: d + "d", long: d === 1 ? "1 day ago" : d + " days ago" };
}

function hartUpDown(value) {
  if (value === true) return "Up";
  if (value === false) return "Down";
  return null;
}

function hartClock(iso) {
  const t = typeof iso === "string" ? Date.parse(iso) : NaN;
  if (Number.isNaN(t)) return String(iso);
  const d = new Date(t);
  return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

async function hartLoad(file) {
  try {
    const response = await fetch((file === "netdata.json" ? "/status/data/" : "/admin/data/") + file, { cache: "no-store", credentials: "same-origin" });
    if (!response.ok) throw new Error(String(response.status));
    const data = await response.json();
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("not an object");
    return { ok: true, data };
  } catch (err) {
    return { ok: false, data: null, error: hartFail(file) };
  }
}

