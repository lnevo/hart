// The figures and the category tree at the left.
import { ALL_ROWS, CATEGORIES } from "./tree.js";
import { STATE, esc } from "./state.js";
/* ==========================================================================
   RENDER LEFT DIRECTORY & STATS
   ========================================================================== */
function renderBookBreakdown() {
  const standing = ALL_ROWS.filter(r => !r.isRetired);
  const safetyN = standing.filter(r => r.kind === "safety").length;
  const ownerN = standing.filter(r => r.kind === "owner").length;
  const judgmentN = standing.filter(r => r.isJudgment).length;
  const autoN = standing.filter(r => r.enforcer?.some(e => e.trim() && e !== "judgment")).length;
  const retiredN = ALL_ROWS.filter(r => r.isRetired).length;

  document.getElementById("bookBreakdown").innerHTML = `
    <p class="dir-kicker">Book Breakdown · Quick Filters</p>
    <div class="dir-stats" style="grid-template-columns:repeat(2, minmax(0, 1fr))">
      <button type="button" class="d-stat" data-kind="safety" style="cursor:pointer;text-align:left;padding:8px 10px">
        <b style="color:var(--danger-text)">${safetyN}</b>
        <span>Safety Rules</span>
      </button>
      <button type="button" class="d-stat" data-kind="owner" style="cursor:pointer;text-align:left;padding:8px 10px">
        <b>${ownerN}</b>
        <span>Owner Rules</span>
      </button>
      <div class="d-stat" style="text-align:left;padding:8px 10px">
        <b style="color:var(--ok-text)">${autoN}</b>
        <span>Automated Checks</span>
      </div>
      <div class="d-stat" style="text-align:left;padding:8px 10px">
        <b style="color:var(--warn-text)">${judgmentN}</b>
        <span>Human Judgement</span>
      </div>
    </div>
    <p class="dir-note">${retiredN} retired rules kept on file for provenance.</p>
  `;
}

function renderDirectory() {
  const standing = ALL_ROWS.filter(r => !r.isRetired).length;
  const active = ALL_ROWS.filter(r => !r.isRetired && r.state !== "dormant").length;
  const retired = ALL_ROWS.filter(r => r.isRetired).length;

  document.getElementById("dirStats").innerHTML = `
    <div class="d-stat"><b>${standing}</b><span>Standing</span></div>
    <div class="d-stat"><b>${active}</b><span>Active</span></div>
    <div class="d-stat"><b>${retired}</b><span>Retired</span></div>
  `;

  const navHtml = [
    `<button type="button" class="cat-btn" data-cat="" aria-current="${STATE.categoryId === null && !STATE.search.trim() ? "true" : "false"}">
      <span>All Categories</span>
      <span class="cat-cnt">${standing}</span>
    </button>`,
    ...CATEGORIES.map(cat => {
      const catStanding = cat.topics.reduce((acc, t) => acc + t.items.filter(r => !r.isRetired).length, 0);
      const isCur = STATE.categoryId === cat.id;
      const subs = isCur ? `<ul class="topic-subnav">${cat.topics.map(t => {
        const cnt = t.items.filter(r => !r.isRetired).length;
        return `<li><button type="button" class="topic-subbtn" data-cat="${cat.id}" data-topic="${t.id}" aria-current="${STATE.topicId === t.id ? "true" : "false"}"><span>${esc(t.name)}</span><small>${cnt}</small></button></li>`;
      }).join("")}</ul>` : "";
      return `<div>
        <button type="button" class="cat-btn" data-cat="${cat.id}" aria-current="${isCur ? "true" : "false"}">
          <span>${esc(cat.name)}</span>
          <span class="cat-cnt">${catStanding}</span>
        </button>
        ${subs}
      </div>`;
    })
  ].join("");

  document.getElementById("catNav").innerHTML = navHtml;
  document.getElementById("mobileCatNav").innerHTML = navHtml;
}


export { renderBookBreakdown, renderDirectory };
