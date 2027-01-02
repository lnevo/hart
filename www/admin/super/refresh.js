let hartDrawn = "";
function hartRefresh() {
  return Promise.all([
    hartLoad("summary.json"),
    hartLoad("work-light.json"),
    hartLoad("news.json"),
    hartLoad("cards.json"),
    hartLoad("cards-detail.json")
  ]).then(([summary, work, news, cardsFeed, cardsDetail]) => {
    const now = Date.now();
    const isos = [];
    if (summary.ok && summary.data) isos.push(summary.data.built);
    if (work.ok && work.data) isos.push(work.data.built);
    if (news.ok && news.data) isos.push(news.data.built);
    // Draw once per build: a refresh whose feeds carry the same build stamps leaves the graphs and lane bars alone.
    const stamp = [summary, work, news, cardsFeed, cardsDetail].map(g => g.ok && g.data ? g.data.built : "x").join("|");
    if (stamp !== hartDrawn) {
      hartDrawn = stamp;
      hartPaintSuperLetters(summary);
      hartPaintSuperWork(work, summary, now);
      hartPaintWho(work);
      hartPaintLedger(work);
      hartPaintOwner(summary);
      hartPaintFeed(news);
      hqPaintOffice(work, news);
      hqPaintContext(work, now);
      hqPaintCards(cardsFeed, cardsDetail);
      hartPaintWorkBoxes(work, summary, news, cardsFeed);
    }
    hartPaintTaken(isos, !summary.ok || !work.ok || !news.ok);
  });
}

hartRefresh();
HARTEvery(60000, hartRefresh);

