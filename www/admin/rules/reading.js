// The center column: rule cards, topics and the breadcrumb.
import { ALL_ROWS, BY_ID, CATEGORIES } from "./tree.js";
import { STATE, esc, highlight, matchesRule, enforcerBadge } from "./state.js";
/* ==========================================================================
   RENDER RULE CARD (Notice: Rule ID is NOT shown on the scan card — only behind a tap!)
   ========================================================================== */
function renderOpenedRecord(r) {
  const scopes = Array.isArray(r.scope) ? r.scope : (r.scope ? [r.scope] : []);
  const enforcers = Array.isArray(r.enforcer) ? r.enforcer : [];
  const carried = Array.isArray(r.carried_by) ? r.carried_by : [];
  const draft = STATE.outbox.get(r.id);
  return `<div class="rule-open">
    <div class="record-id-head">
      <span class="record-id ${r.kind === "safety" ? "safety" : ""}">${esc(r.id)}</span>
      <span class="record-date">Issued ${esc(r.date || "—")}${r.withdrawn ? " · Retired " + esc(r.withdrawn) : ""}</span>
    </div>
    <div class="rec-sec">
      <h4>Original wording in rulings.toml</h4>
      <blockquote class="record-quote ${r.kind === "safety" ? "safety" : ""}">${esc(r.text)}</blockquote>
    </div>
    ${r.why ? `<div class="rec-sec"><h4>${r.isRetired ? "Why it was retired" : "Judgment &amp; rationale"}</h4><p>${esc(r.why)}</p></div>` : ""}
    ${r.gap ? `<div class="gap-callout"><strong>Known enforcement gap</strong>${esc(r.gap)}</div>` : ""}
    ${enforcers.length ? `<div class="rec-sec"><h4>Enforced by (${enforcers.length})</h4><ul class="enf-list">${enforcers.map(e => {
      const b = enforcerBadge(e);
      return `<li class="enf-item"><span class="enf-tag ${esc(b.cls)}">${esc(b.kind)}</span><span class="enf-path">${esc(b.path)}</span></li>`;
    }).join("")}</ul></div>` : ""}
    ${carried.length ? `<div class="rec-sec"><h4>Carried by</h4><div class="scope-list">${carried.map(c => `<span class="scope-pill">${esc(c)}</span>`).join("")}</div></div>` : ""}
    ${scopes.length ? `<div class="rec-sec"><h4>Applies to (${scopes.length})</h4><div class="scope-list">${scopes.map(s => `<span class="scope-pill">${esc(s)}</span>`).join("")}</div></div>` : ""}
    ${r.motive ? `<div class="rec-sec"><h4>Origin</h4><p>${esc(r.motive)}</p></div>` : ""}
    ${draft ? `<p class="dir-note">${draft.action === "reword" ? "Reword queued" : "Retire queued"} in the Dispatch outbox.</p>` : ""}
    <button type="button" class="back-btn solo-back" data-clear-solo="1">← Back to full list</button>
  </div>`;
}

function renderRuleRow(r) {
  const isSel = STATE.selectedRuleId === r.id;
  const draft = STATE.outbox.get(r.id);
  const classes = [
    "rule-row",
    r.kind === "safety" ? "is-safety" : "",
    !r.isRetired && r.state === "dormant" ? "is-dormant" : "",
    r.isRetired ? "is-retired" : "",
    isSel ? "is-selected" : ""
  ].filter(Boolean).join(" ");

  const badges = [];
  if (r.isRetired) {
    badges.push('<span class="r-badge retired">Retired</span>');
  } else {
    if (r.kind === "safety") badges.push('<span class="r-badge safety">Safety</span>');
    else badges.push('<span class="r-badge owner">Owner</span>');
    if (r.state === "dormant") badges.push('<span class="r-badge dormant" title="Enforced quietly by hooks or checks; still applies">Dormant</span>');
    if (r.isJudgment) badges.push('<span class="r-badge judgment" title="Held by review and judgment">Judgment</span>');
  }
  if (draft) {
    badges.push(`<span class="r-badge draft">${draft.action === "reword" ? "Reword queued" : "Retire queued"}</span>`);
  }

  const enfHint = r.isRetired
    ? `Retired ${esc(r.withdrawn || "")}`
    : (r.isJudgment ? "Held by judgment" : `${(r.enforcer || []).length} automated check${(r.enforcer || []).length === 1 ? "" : "s"}`);

  return `<article class="${classes}" data-rule-card="${esc(r.id)}">
    <div class="rule-top">${badges.join("")}</div>
    <p class="rule-plain" data-inspect="${esc(r.id)}">${highlight(r.summary, STATE.search)}</p>
    <div class="rule-actions">
      <button type="button" class="r-btn ${isSel && STATE.deskMode === "view" ? "primary" : ""}" data-inspect="${esc(r.id)}">Details &amp; ID</button>
      ${r.isRetired ? "" : `
        <button type="button" class="r-btn ${isSel && STATE.deskMode === "reword" ? "primary" : ""}" data-reword="${esc(r.id)}">Reword</button>
        <button type="button" class="r-btn retire ${isSel && STATE.deskMode === "retire" ? "primary" : ""}" data-retire="${esc(r.id)}">Retire</button>
      `}
      <span class="r-hint">${enfHint}</span>
    </div>
    ${STATE.soloRuleId === r.id ? renderOpenedRecord(r) : ""}
  </article>`;
}

/* ==========================================================================
   RENDER CENTER READING AREA + ORIENTATION BREADCRUMB
   ========================================================================== */
function renderContent() {
  const hasSearch = STATE.search.trim().length > 0;
  const hasFilter = STATE.kind !== "all" || STATE.showDormant || STATE.judgmentOnly || STATE.expandRetired;
  const crumbEl = document.getElementById("crumbBar");
  const area = document.getElementById("contentArea");

  const activeCat = CATEGORIES.find(c => c.id === STATE.categoryId) || null;
  const activeTopic = activeCat ? (activeCat.topics.find(t => t.id === STATE.topicId) || null) : null;

  /* Mode 1: All Categories Overview Atlas (when no category chosen and no active search/filter) */
  if (!activeCat && !hasSearch && !hasFilter) {
    STATE.soloRuleId = null;
    const standing = ALL_ROWS.filter(r => !r.isRetired).length;
    const retired = ALL_ROWS.filter(r => r.isRetired).length;
    crumbEl.innerHTML = `
      <div class="crumb-trail"><span class="crumb-here">All ${CATEGORIES.length} Categories</span></div>
      <span class="crumb-count">${standing} standing · ${retired} retired · choose a category or topic</span>
    `;

    area.innerHTML = `<section class="atlas-grid" aria-label="Rule categories">
      ${CATEGORIES.map(cat => {
        const allItems = cat.topics.flatMap(t => t.items);
        const stCount = allItems.filter(r => !r.isRetired).length;
        const retCount = allItems.filter(r => r.isRetired).length;
        return `<article class="atlas-card">
          <div class="atlas-head">
            <button type="button" class="atlas-title-btn" data-cat="${cat.id}">${esc(cat.name)}</button>
            <span class="atlas-meta">${stCount} standing${retCount ? " · " + retCount + " retired" : ""}</span>
          </div>
          <ul class="atlas-topics">
            ${cat.topics.map(t => {
              const tSt = t.items.filter(r => !r.isRetired).length;
              const tRet = t.items.filter(r => r.isRetired).length;
              return `<li>
                <button type="button" class="atlas-topic-btn" data-cat="${cat.id}" data-topic="${t.id}">
                  <span>${esc(t.name)}</span>
                  <small>${tSt}${tRet ? " (+" + tRet + " ret)" : ""}</small>
                </button>
              </li>`;
            }).join("")}
          </ul>
        </article>`;
      }).join("")}
    </section>`;
    return;
  }

  /* Mode 2: Category View OR Filtered/Search Results View */
  if (STATE.soloRuleId) {
    const solo = BY_ID.get(STATE.soloRuleId);
    const inScope = !!solo && (!activeCat || solo.categoryId === activeCat.id) && matchesRule(solo);
    if (!inScope) STATE.soloRuleId = null;
  }
  const scopeCats = activeCat ? [activeCat] : CATEGORIES;
  let totalStanding = 0;
  let totalRetired = 0;
  let topicsHtml = "";

  for (const cat of scopeCats) {
    for (const topic of cat.topics) {
      if (activeTopic && !hasSearch && topic.id !== activeTopic.id) continue; // a topic click shows that topic alone
      const matched = topic.items.filter(r => matchesRule(r) && (!STATE.soloRuleId || r.id === STATE.soloRuleId));
      if (!matched.length) continue;
      const standing = matched.filter(r => !r.isRetired);
      const retired = matched.filter(r => r.isRetired);
      totalStanding += standing.length;
      totalRetired += retired.length;

      const retiredBlock = retired.length
        ? (STATE.expandRetired || hasSearch || STATE.soloRuleId
            ? `<div class="topic-archive"><details open><summary>Retired rules in this topic (${retired.length})</summary><div class="rule-list">${retired.map(renderRuleRow).join("")}</div></details></div>`
            : `<div class="topic-archive"><details><summary>Retired rules in this topic (${retired.length})</summary><div class="rule-list">${retired.map(renderRuleRow).join("")}</div></details></div>`)
        : "";

      topicsHtml += `<section class="topic-group" id="${esc(topic.id)}" aria-labelledby="h-${esc(topic.id)}">
        <div class="topic-header">
          <h3 id="h-${esc(topic.id)}">${!activeCat ? `<span class="topic-cat-tag">${esc(cat.name)} ›</span>` : ""}${esc(topic.name)}</h3>
          <span class="topic-tally">${standing.length} standing${retired.length ? " · " + retired.length + " retired" : ""}</span>
        </div>
        ${standing.length ? `<div class="rule-list">${standing.map(renderRuleRow).join("")}</div>` : ""}
        ${retiredBlock}
      </section>`;
    }
  }

  /* Update Breadcrumb */
  const crumbs = [`<button type="button" class="crumb-link" data-reset-home="1">All Categories</button>`];
  if (activeCat) {
    crumbs.push('<span aria-hidden="true">›</span>');
    if (activeTopic) {
      crumbs.push(`<button type="button" class="crumb-link" data-cat="${activeCat.id}">${esc(activeCat.name)}</button>`);
      crumbs.push('<span aria-hidden="true">›</span>');
      if (STATE.soloRuleId) {
        crumbs.push(`<button type="button" class="crumb-link" data-cat="${activeCat.id}" data-topic="${activeTopic.id}">${esc(activeTopic.name)}</button>`);
      } else {
        crumbs.push(`<span class="crumb-here">${esc(activeTopic.name)}</span>`);
      }
    } else if (STATE.soloRuleId) {
      crumbs.push(`<button type="button" class="crumb-link" data-cat="${activeCat.id}">${esc(activeCat.name)}</button>`);
    } else {
      crumbs.push(`<span class="crumb-here">${esc(activeCat.name)}</span>`);
    }
  }
  if (hasSearch) {
    crumbs.push('<span aria-hidden="true">›</span>');
    crumbs.push(`<span class="${STATE.soloRuleId ? "" : "crumb-here"}">Search: “${esc(STATE.search.trim())}”</span>`);
  }
  if (STATE.soloRuleId) {
    crumbs.push('<span aria-hidden="true">›</span>');
    crumbs.push('<span class="crumb-here">This rule</span>');
  }

  crumbEl.innerHTML = `
    <div class="crumb-trail">${crumbs.join("")}</div>
    <span class="crumb-count">${totalStanding} standing${totalRetired ? " · " + totalRetired + " retired" : ""} shown</span>
  `;

  const solo = STATE.soloRuleId ? BY_ID.get(STATE.soloRuleId) : null;
  const bannerHtml = solo ? `<div class="cat-banner">
    <button type="button" class="back-btn solo-back" id="soloBack" data-clear-solo="1">← Back to full list</button>
    <div>
      <h2>${esc(solo.topicName)}</h2>
      <p>Showing this rule only.</p>
    </div>
  </div>` : activeCat ? `<div class="cat-banner">
    <div>
      <h2>${esc(activeCat.name)}</h2>
      <p>${activeCat.topics.length} topics · Tap any rule for its number, original wording, and enforcers.</p>
    </div>
    <button type="button" class="back-btn" data-reset-home="1">← All categories</button>
  </div>` : (hasSearch ? `<div class="cat-banner">
    <div>
      <h2>Search results</h2>
      <p>Matching plain words, original wording, enforcers, and rule numbers for “${esc(STATE.search.trim())}”.</p>
    </div>
    <button type="button" class="back-btn" data-clear-search="1">Clear search</button>
  </div>` : "");

  if (!topicsHtml) {
    area.innerHTML = `${bannerHtml}<div class="empty-state">
      <h3>No matching rules</h3>
      <p>Try a broader phrase, switch back to All Categories, or clear active filters.</p>
      <div style="margin-top:0.85rem"><button type="button" class="back-btn" data-clear-all="1">Reset search &amp; filters</button></div>
    </div>`;
    return;
  }

  area.innerHTML = `<div style="display:grid;gap:1.1rem">${bannerHtml}${topicsHtml}</div>`;
}

/* ==========================================================================
   RENDER RIGHT RECORD & DISPATCH DESK (and Mobile Dialog)
   ========================================================================== */

export { renderContent };
