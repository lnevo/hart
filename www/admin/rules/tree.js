// Categories, their topics and the rules under each.
import { RAW_DATA, GUIDE_TEXT } from "./data.js";
/* ==========================================================================
   BUILD STRUCTURED CATEGORY → TOPIC → RULE TREE
   ========================================================================== */
const ALL_ROWS = [
  ...RAW_DATA.ruling.map(r => ({ ...r, isRetired: false })),
  ...RAW_DATA.withdrawn.map(r => ({ ...r, isRetired: true }))
];
const BY_ID = new Map(ALL_ROWS.map(r => [r.id, r]));

const CATEGORIES = [];
let _cat = null, _top = null;
for (const rawLine of GUIDE_TEXT.trim().split("\n")) {
  const line = rawLine.trim();
  if (!line) continue;
  if (line.startsWith("#")) {
    const name = line.slice(1).trim();
    const id = "cat-" + CATEGORIES.length;
    _cat = { id, name, topics: [] };
    CATEGORIES.push(_cat);
  } else if (line.startsWith(":")) {
    const name = line.slice(1).trim();
    const id = _cat.id + "-top-" + _cat.topics.length;
    _top = { id, name, categoryId: _cat.id, categoryName: _cat.name, items: [] };
    _cat.topics.push(_top);
  } else {
    const rule = BY_ID.get("R" + line);
    if (rule) place(rule, _top);
  }
}
const unplaced = ALL_ROWS.filter(r => !r.categoryId);
if (unplaced.length) {
  const id = "cat-" + CATEGORIES.length;
  _top = { id: id + "-top-0", name: "Other", categoryId: id, categoryName: "Other", items: [] };
  CATEGORIES.push({ id, name: "Other", topics: [_top] });
  unplaced.forEach(r => place(r, _top));
}
function place(rule, topic) {
  rule.summary = rule.text;
  rule.categoryId = topic.categoryId;
  rule.categoryName = topic.categoryName;
  rule.topicId = topic.id;
  rule.topicName = topic.name;
  rule.isJudgment = !rule.isRetired && Array.isArray(rule.enforcer) && rule.enforcer.length === 1 && rule.enforcer[0] === "judgment";
  topic.items.push(rule);
}


export { ALL_ROWS, BY_ID, CATEGORIES };
