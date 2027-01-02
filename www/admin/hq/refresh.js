function hartRefresh() {
  return Promise.all([
    hartLoad("summary.json"),
    hartLoad("work-light.json"),
    hartLoad("netdata.json"),
    hartLoad("layout.json"),
    hartLoad("news.json"),
    hqLoad("headquarters.json")
  ]).then(([summary, work, net, layout, news, hq]) => {
    hqPaintHome(hq);
    const now = Date.now();
    hartPaintDecisions(summary, now);
    hartPaintLetters(summary);
    hartPaintWork(work, now);
    hartPaintNet(net);
    hartPaintTimetable(net);
    hartPaintGantt(work);
    hartPaintLamps(layout);
    hartPaintNews(news);
    hartPaintBoard(work, summary, net, layout);
    const isos = [];
    if (summary.ok && summary.data) isos.push(summary.data.built);
    if (work.ok && work.data) isos.push(work.data.built);
    if (net.ok && net.data && net.data.now) isos.push(net.data.now.ts);
    if (layout.ok && layout.data) isos.push(layout.data.built);
    if (news.ok && news.data) isos.push(news.data.built);
    hartPaintTaken(isos, !summary.ok || !work.ok || !net.ok || !layout.ok || !news.ok);
  });
}

hartRefresh();
HARTEvery(60000, hartRefresh);
HartBuildTimes.onLoad(hartRefresh);

