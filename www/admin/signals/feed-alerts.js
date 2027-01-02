// Recent alerts.
const HART_ALERT_LABEL = { CRIT: "Critical", ERROR: "Error", WARN: "Warning", WARNING: "Warning", INFO: "Notice" };

function hartAlertLabel(item) {
  if (!item || typeof item !== "object" || typeof item.level !== "string") return "Missing level";
  if (Object.prototype.hasOwnProperty.call(HART_ALERT_LABEL, item.level)) return HART_ALERT_LABEL[item.level];
  return "Alert";
}

function hartPaintAlerts(net) {
  const count = document.getElementById("alerts-week");
  const rows = document.getElementById("alert-rows");
  if (!count || !rows) return;
  if (!net || !net.ok) {
    const error = net && net.error ? net.error : "Could not read netdata.json";
    count.textContent = error;
    rows.replaceChildren(hartEl("p", error));
    return;
  }
  const data = net.data;
  if (!data || typeof data.alerts_week !== "number" || !Number.isFinite(data.alerts_week)) count.textContent = "Missing alerts_week";
  else count.textContent = data.alerts_week + " in 7 days";
  if (!Array.isArray(data.alerts)) {
    rows.replaceChildren(hartEl("p", "Missing alerts"));
    return;
  }
  if (!data.alerts.length) {
    rows.replaceChildren(hartEmpty());
    return;
  }
  rows.replaceChildren(...data.alerts.map(item => {
    const level = item && item.level;
    const row = hartEl("div", null, { class: level === "CRIT" || level === "ERROR" ? "row red" : "row" });
    row.append(hartEl("span", hartAt(item && item.t, "t")), hartEl("b", hartAlertLabel(item)));
    return row;
  }));
}

