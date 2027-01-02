"use strict";
// The figures, drawn when the feed arrives.
BT.onLoad(() => {
  const feed = BT.feed();
  document.getElementById("feed-built").textContent = feed && typeof feed.built === "string" ? feed.built.replace("T", " ").replace("Z", " UTC") : "not recorded";
  loadFiles(feed && feed.code_files);
  drawRuns(feed && feed.code_runs);
  renderCodeSize();
});
