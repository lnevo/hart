function hartPaintFeed(got) {
  const feed = document.getElementById("news-feed");
  const lessons = document.getElementById("news-lessons");
  feed.replaceChildren();
  if (!got.ok) feed.append(hartEl("p", got.error));
  else {
    const entries = hartNewsEntries(got.data);
    if (!entries) feed.append(hartEl("p", "Missing news"));
    else if (!entries.length) feed.append(hartEmpty());
    else entries.forEach(item => feed.append(hartEl("p", hartNewsLine(item))));
  }
  if (lessons) feed.append(lessons);
}


function hartMessageRow(text, colspan) {
  const row = document.createElement("tr");
  row.append(hartEl("td", text, { colspan: String(colspan) }));
  return row;
}

function hartBlank(colspan) {
  const row = document.createElement("tr");
  const cell = hartEl("td", null, { colspan: String(colspan) });
  cell.append(document.createElement("br"));
  row.append(cell);
  return row;
}

function hartOptString(obj, key) {
  if (!obj || typeof obj !== "object" || !(key in obj) || typeof obj[key] !== "string") return null;
  return obj[key];
}

const HART_HOST_NAME = { pi: "Pi", win: "Windows", website: "Site" };

function hartHostLabel(host) {
  if (typeof host !== "string" || !host) return "Missing host";
  const parts = host.split("+");
  if (parts.some(part => !part)) return "Missing host";
  return parts.map(part => HART_HOST_NAME[part] || part).join(" + ");
}

function hartExitLabel(exit) {
  if (exit === 0) return "Clear";
  if (typeof exit === "number" && Number.isFinite(exit)) return "Exit " + exit;
  return "Missing exit";
}

function hartCommitLabel(commit) {
  if (typeof commit !== "string" || !/^[0-9a-f]{7,64}$/i.test(commit)) return "";
  return commit.slice(0, 9);
}

function hartChecksLabel(pr) {
  if (!pr || typeof pr !== "object" || !("checks" in pr)) return "Missing checks";
  const checks = pr.checks;
  const word = checks === "pass" ? "Passed" : checks === "fail" ? "Failed" : checks === "pending" ? "Pending" : checks === "" ? "" : null;
  if (word == null) return "Missing checks";
  const parts = [];
  if (pr.draft === true) parts.push("Draft");
  if (word) parts.push(word);
  if (Array.isArray(pr.warned) && pr.warned.length) {
    const names = pr.warned.filter(name => typeof name === "string" && name);
    if (names.length) parts.push(names.join(", ") + " failed");
  } else if ("warned" in pr && pr.warned != null && !Array.isArray(pr.warned)) return "Missing warned";
  return parts.join(" · ");
}

// A cell whose words lead to that page of the repo on GitHub, when there is one.
function hartGithubCell(text, path) {
  if (!path) return hartEl("td", text);
  const cell = hartEl("td", null);
  cell.append(hartEl("a", text, { href: "https://github.com/lnevo/hart/" + path, target: "_blank", rel: "noopener" }));
  return cell;
}

function hartPrRow(pr) {
  const row = document.createElement("tr");
  const num = pr && typeof pr.number === "number" && Number.isFinite(pr.number) ? "#" + pr.number : "Missing number";
  row.append(hartGithubCell(num, num.startsWith("#") ? "pull/" + pr.number : ""), hartEl("td", hartField(pr, "title")), hartEl("td", hartChecksLabel(pr)), hartEl("td", hartAt(pr && pr.at)));
  return row;
}

function hartDeployRow(item) {
  const row = document.createElement("tr");
  row.append(
    hartEl("td", hartAt(item && item.at)),
    hartEl("td", hartHostLabel(item && item.host)),
    hartEl("td", item && typeof item === "object" && "exit" in item ? hartExitLabel(item.exit) : "Missing exit"),
    hartGithubCell(hartCommitLabel(item && item.commit), hartCommitLabel(item && item.commit) ? "commit/" + item.commit : "")
  );
  return row;
}

function hartBlockRow(block) {
  const row = hartEl("div", null, { class: "row" });
  const hook = hartOptString(block, "hook");
  const rule = hartOptString(block, "rule");
  row.append(hartEl("span", hartAt(block && block.at)), hartEl("b", (hook == null ? "Missing hook" : hook) + " · " + (rule == null ? "Missing rule" : rule)));
  return row;
}

function hartPaintPrs(work, head, body) {
  if (!head || !body) return;
  if (work.github === false) {
    head.textContent = "Pull requests";
    body.replaceChildren(hartMessageRow("Could not read open PRs", 4));
    return;
  }
  if (!Array.isArray(work.open_prs)) {
    head.textContent = "Pull requests";
    body.replaceChildren(hartMessageRow("Missing open_prs", 4));
    return;
  }
  head.textContent = "Pull requests · " + work.open_prs.length + " open";
  body.replaceChildren(...(work.open_prs.length ? work.open_prs.map(hartPrRow) : [hartBlank(4)]));
}

function hartPaintDeploys(work, body) {
  if (!body) return;
  if (!Array.isArray(work.deploys)) {
    body.replaceChildren(hartMessageRow("Missing deploys", 4));
    return;
  }
  body.replaceChildren(...(work.deploys.length ? work.deploys.map(hartDeployRow) : [hartBlank(4)]));
}

function hartPaintBlocks(work, slot) {
  if (!slot) return;
  if (!Array.isArray(work.blocks)) {
    slot.replaceChildren(hartEl("p", "Missing blocks"));
    return;
  }
  slot.replaceChildren(...(work.blocks.length ? work.blocks.map(hartBlockRow) : [hartEmpty()]));
  if (!Array.isArray(work.block_counts) || !work.block_counts.length) return;
  slot.append(hartEl("h3", "By rule, last " + hartBlockDays(work) + " days"));
  work.block_counts.forEach(b => {
    const row = hartEl("div", null, { class: "row" });
    row.append(hartEl("span", hartField(b, "rule")), hartEl("b", hartField(b, "count")));
    slot.append(row);
  });
}

function hartPaintLedger(got) {
  const prHead = document.getElementById("pr-heading");
  const prBody = document.getElementById("pr-body");
  const deployBody = document.getElementById("deploy-body");
  const blocks = document.getElementById("block-rows");
  if (!got || !got.ok) {
    const error = got && got.error ? got.error : "Could not read work-light.json";
    if (prHead) prHead.textContent = "Pull requests";
    if (prBody) prBody.replaceChildren(hartMessageRow(error, 4));
    if (deployBody) deployBody.replaceChildren(hartMessageRow(error, 4));
    if (blocks) blocks.replaceChildren(hartEl("p", error));
    return;
  }
  const work = got.data;
  hartPaintPrs(work, prHead, prBody);
  hartPaintDeploys(work, deployBody);
  hartPaintBlocks(work, blocks);
}

