#!/usr/bin/env hart-python
"""The first-time visitor test of the Website UX card: factory/agent/ux_visitor.toml, wiki/report-cards.md"""

from __future__ import annotations

import argparse
import functools
import json
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.parse
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import ux_cdp  # noqa: E402

SPEC = hartlib.root.REPO_ROOT / "factory/agent/ux_visitor.toml"
PROBE = Path(__file__).with_name("ux_visitor.js")
SITE = "https://www.hartrailroad.com"
CHUNK = 14000
TARGET_CHARS = 1500
PAGE_CHARS = 6000
CREDIT = {"right": 1.0, "partly": 0.5, "wrong": 0.0}
MARK = re.compile("\u27e6([^\u27e7]*)\u27e7")

VISITOR = (
    "You are an ordinary person using a website you have never seen. You know nothing about it beyond what is on the "
    "page in front of you, and you do not use anything you may know from elsewhere. You are in a hurry: go where the "
    "words on the page lead you."
)
JUDGE = (
    "You mark a visitor's answers about a website. Mark only the meaning, never the wording or the length. right: a "
    "fair reader would say the visitor got it. partly: a real part is missing or off. wrong: it is missed, or it would "
    "send the visitor the wrong way. Do not be generous and do not look for faults that do not matter."
)
MARKS = {"type": "string", "enum": list(CREDIT)}


def record(**props: Any) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def listed(item: Mapping[str, Any]) -> dict[str, Any]:
    return record(items={"type": "array", "items": item})


TEXT = {"type": "string"}
NUMBER = {"type": "integer"}
STEP = record(
    action={"type": "string", "enum": ["click", "read_on", "back", "answer", "give_up"]},
    link=NUMBER,
    answer=TEXT,
    quote=TEXT,
    why=TEXT,
)


class VisitorError(Exception):
    pass


@dataclass
class Spend:
    calls: int = 0
    usd: float = 0.0


SPEND = Spend()


def ask(model: str, system: str, prompt: str, schema: Mapping[str, Any]) -> dict[str, Any]:
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--setting-sources", "", "--strict-mcp-config"]
    cmd += ["--no-session-persistence", "--output-format", "json", "--system-prompt", system]
    cmd += ["--json-schema", json.dumps(schema)]
    said = ""
    for pause in (0, 5, 20):
        time.sleep(pause)
        try:
            # why: an empty folder, so the model sees no file or rule of this repo
            with tempfile.TemporaryDirectory(prefix="ux-visitor-") as empty:
                done = subprocess.run(
                    cmd, input=prompt, cwd=empty, capture_output=True, text=True, timeout=180, check=False
                )
            got = json.loads(done.stdout)
        except (subprocess.TimeoutExpired, ValueError) as err:
            said = type(err).__name__
            continue
        SPEND.calls += 1
        SPEND.usd += float(got.get("total_cost_usd") or 0)
        if isinstance(got.get("structured_output"), dict):
            return got["structured_output"]
        said = str(got.get("result") or got.get("subtype"))[:200]
    raise VisitorError(f"{model}: no answer after 3 tries: {said}")


@dataclass
class View:
    url: str
    title: str
    text: str
    at: int = 0

    def part(self) -> str:
        return MARK.sub("", self.text[self.at : self.at + CHUNK])

    def more(self) -> bool:
        return self.at + CHUNK < len(self.text)


@dataclass
class Walk:
    path: list[str] = field(default_factory=list)
    wrong: int = 0
    log: list[str] = field(default_factory=list)
    read: list[str] = field(default_factory=list)


def page_key(url: str) -> str:
    return urllib.parse.urldefrag(url)[0].removesuffix("index.html")


def fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\[\d+: ", " ", MARK.sub("", text)).lower()).strip()


def quoted(quote: str, read: Iterable[str]) -> bool:
    # why: a visitor joins two passages or drops a word, so most runs of three words must be there, not the whole quote
    words = fold(quote).split()
    runs = [" ".join(words[i : i + 3]) for i in range(max(len(words) - 2, 1))] if words else []
    pages = [f" {fold(text)} " for text in read]
    found = sum(any(f" {run} " in page for page in pages) for run in runs)
    return bool(runs) and found >= 0.6 * len(runs)


def open_page(tab: ux_cdp.Tab, url: str, probe: str) -> None:
    tab.goto(url)
    time.sleep(1)
    tab.eval(probe)


def look(tab: ux_cdp.Tab) -> View:
    got = tab.eval("__visitor.page()")
    view = View(got["url"], got["title"], got["text"])
    found = view.text.find(f"\u27e6{urllib.parse.unquote(urllib.parse.urlsplit(view.url).fragment)}\u27e7")
    view.at = max(found, 0)
    return view


def turn(walk: Walk, url: str) -> None:
    # why: a page opened and then left by the way it was entered is a wrong turn; a page on the way to the answer is not
    key = page_key(url)
    if key in walk.path:
        walk.wrong += len(walk.path) - 1 - walk.path.index(key)
        del walk.path[walk.path.index(key) + 1 :]
    else:
        walk.path.append(key)


def click(tab: ux_cdp.Tab, view: View, n: int, base: str, probe: str, walk: Walk) -> View:
    target = tab.eval(f"__visitor.target({n})")
    if target is None:
        walk.log.append(f"there is no link {n}")
        return view
    href = target["href"]
    if href and not href.startswith(base):
        walk.log.append("that link leaves the site, so you stayed")
        return view
    if re.search(r"\.(pdf|stl|3mf|zip|csv|md|jpe?g|png|webp)$", urllib.parse.urlsplit(href).path, re.I):
        walk.log.append("that link is a file to download, so you stayed")
        return view
    if href and page_key(href) != page_key(view.url):
        open_page(tab, href, probe)
    else:
        tab.eval(f"__visitor.click({n})")
        time.sleep(0.7)
        if not tab.eval("typeof __visitor === 'object'"):
            tab.eval(probe)
    now = look(tab)
    turn(walk, now.url)
    return now


def prompt_for(errand: Mapping[str, Any], view: View, walk: Walk, left: int) -> str:
    so_far = "\n".join(f"{i}. {line}" for i, line in enumerate(walk.log, 1)) or "nothing yet"
    return (
        f"You are {errand['who']}.\nYour errand: {errand['task']}\n\nWhat you did so far:\n{so_far}\n\n"
        f"The page now: {view.title} ({urllib.parse.urlsplit(view.url).path})\n"
        "Things you can click show as [number: words].\n<page>\n"
        f"{view.part()}\n</page>\n{'The page goes on below; read_on shows more.' if view.more() else ''}\n\n"
        f"You have {left} steps left. Choose one action. click: give the link number. read_on: show the next part of "
        "this page. back: return to the page before. answer: only when a page you have read says it; give the answer "
        "and quote the few words of the page that say it, exactly. give_up: when you would give up. Put 0 or an empty "
        "text where a field does not apply, and say why in a few words."
    )


def run_errand(
    browser: ux_cdp.Browser, base: str, probe: str, spec: Mapping[str, Any], errand: Mapping[str, Any]
) -> dict[str, Any]:
    tab = browser.tab(spec["width"], False)
    walk = Walk()
    answer = ""
    quote = ""
    try:
        open_page(tab, f"{base}/", probe)
        view = look(tab)
        turn(walk, view.url)
        for left in range(spec["steps"], 0, -1):
            walk.read.append(f"{view.title}\n{view.part()}")
            step = ask(spec["visitor_model"], VISITOR, prompt_for(errand, view, walk, left), STEP)
            walk.log.append(f"on {view.title}: {step['action']} {step['link'] or ''} ({step['why']})")
            if step["action"] == "answer":
                answer = step["answer"]
                quote = step["quote"]
                break
            if step["action"] == "give_up":
                break
            if step["action"] == "read_on" and view.more():
                view.at += CHUNK - 500
            elif step["action"] == "back" and len(walk.path) > 1:
                open_page(tab, walk.path[-2], probe)
                view = look(tab)
                turn(walk, view.url)
            elif step["action"] == "click":
                view = click(tab, view, step["link"], base, probe, walk)
    finally:
        tab.close()
    backed = quoted(quote, walk.read)
    return {
        "id": errand["id"],
        "answer": answer,
        "quote": quote,
        "quoted": backed,
        "wrong": walk.wrong,
        "log": walk.log,
    }


def mark_errands(spec: Mapping[str, Any], done: list[dict[str, Any]]) -> None:
    expect = {e["id"]: e for e in spec["errand"]}

    def one(got: dict[str, Any]) -> None:
        if not got["answer"] or not got["quoted"]:
            got["mark"] = "wrong"
        else:
            errand = expect[got["id"]]
            asked = f"Errand: {errand['task']}\nExpected: {errand['expect']}\nThe visitor's answer: {got['answer']}"
            got |= ask(spec["judge_model"], JUDGE, asked, record(mark=MARKS, reason=TEXT))
        credit = CREDIT[got["mark"]]
        got["score"] = max(credit - spec["wrong_turn"] * got["wrong"], credit / 2)

    pooled(one, done)


def pooled[T, R](work: Callable[[T], R], items: Iterable[T], workers: int = 6) -> list[R]:
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(work, items))


def on_page(browser: ux_cdp.Browser, spec: Mapping[str, Any], probe: str, url: str, expr: str) -> Any:
    tab = browser.tab(spec["width"], False)
    try:
        open_page(tab, url, probe)
        return tab.eval(expr)
    finally:
        tab.close()


def guesses(
    spec: Mapping[str, Any], items: list[str], question: str, rule: str, truths: list[str]
) -> list[dict[str, Any]]:
    # why: the visitor answers before the judge sees what is there, and never sees it itself
    numbered = "\n\n".join(f"<item n='{i}'>\n{t}\n</item>" for i, t in enumerate(items, 1))
    said = ask(spec["visitor_model"], VISITOR, f"{question}\n\n{numbered}", listed(record(n=NUMBER, answer=TEXT)))
    answers = {a["n"]: a["answer"] for a in said["items"]}
    pairs = "\n\n".join(
        f"<item n='{i}'>\n<visitor>{answers.get(i, 'no answer')}</visitor>\n<there>{truth}</there>\n</item>"
        for i, truth in enumerate(truths, 1)
    )
    task = f"The visitor was asked: {question}\n{rule}\nMark each answer against what is really there.\n\n{pairs}"
    marks = {
        m["n"]: m
        for m in ask(spec["judge_model"], JUDGE, task, listed(record(n=NUMBER, mark=MARKS, reason=TEXT)))["items"]
    }
    if set(marks) != set(range(1, len(items) + 1)):
        raise VisitorError(f"the judge marked {len(marks)} of {len(items)} items")
    return [
        {"answer": answers.get(i, ""), **marks[i], "score": CREDIT[marks[i]["mark"]]} for i in range(1, len(items) + 1)
    ]


LABEL_QUESTION = (
    "These are the links in one section page of a website, with the heading each stands under. For each, say in one "
    "short sentence what you expect to find if you click it. If the words do not tell you, say that you cannot tell."
)
PAGE_QUESTION = (
    "Each item is what the top of one web page shows before you scroll. For each, say in one or two sentences what the "
    "page is about, who it is for and what you can do there. If you cannot tell, say so."
)

LABEL_RULE = (
    "right: the visitor would not be surprised on arrival; the page may hold more than they said, as one line cannot "
    "list it all. partly: the subject is right and the kind of page is not, or the other way round. wrong: they could "
    "not tell, or expected another subject."
)
PAGE_RULE = (
    "right: the visitor has the subject and the main purpose. They saw only the top of the page, so do not take off "
    "for what they left out, unless it is what the page is mainly about. partly: the subject is right and the main "
    "purpose is missed or mistaken. wrong: they could not tell, or have another subject."
)


def label_runs(browser: ux_cdp.Browser, base: str, probe: str, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    paths = spec["labels"]["paths"]
    found = dict(
        zip(
            paths,
            pooled(lambda p: on_page(browser, spec, probe, base + p, "__visitor.labels()"), paths, 3),
            strict=True,
        )
    )

    @functools.cache
    def there(path: str) -> str:
        view = on_page(browser, spec, probe, base + path, "__visitor.page()")
        at = max(view["text"].find(f"\u27e6{urllib.parse.urlsplit(path).fragment or 'main'}\u27e7"), 0)
        return f"{view['title']}\n{MARK.sub('', view['text'][at : at + TARGET_CHARS])}"

    def is_page(path: str) -> bool:
        return not re.search(r"\.\w+$", urllib.parse.urlsplit(path).path) or ".html" in path

    todo = sorted({x["path"] for links in found.values() for x in links if is_page(x["path"])})
    truth = dict(zip(todo, pooled(there, todo, 3), strict=True))

    def one(job: tuple[str, int]) -> list[dict[str, Any]]:
        path, run = job
        links = [x for x in found[path] if x["path"] in truth]
        shown = [
            f"heading: {x['under']}\nlink: {x['label']}" + (f"\nbeside it: {x['near']}" if x["near"] else "")
            for x in links
        ]
        got = guesses(spec, shown, LABEL_QUESTION, LABEL_RULE, [truth[x["path"]] for x in links]) if links else []
        return [
            {"id": f"{path} -> {x['path']}", "label": x["label"], "run": run, **g}
            for x, g in zip(links, got, strict=True)
        ]

    return [row for rows in pooled(one, [(p, r) for r in range(spec["runs"]["labels"]) for p in paths]) for row in rows]


def page_runs(browser: ux_cdp.Browser, base: str, probe: str, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    paths = spec["pages"]["paths"]
    both = "({screen: __visitor.screen().text, page: __visitor.page()})"
    got = pooled(lambda p: on_page(browser, spec, probe, base + p, both), paths, 3)
    tops = [MARK.sub("", g["screen"]) for g in got]
    whole = [f"{g['page']['title']}\n{MARK.sub('', g['page']['text'])[:PAGE_CHARS]}" for g in got]

    def one(job: tuple[int, int]) -> list[dict[str, Any]]:
        at, run = job
        part = slice(at, at + 6)
        marked = guesses(spec, tops[part], PAGE_QUESTION, PAGE_RULE, whole[part])
        return [{"id": p, "run": run, **m} for p, m in zip(paths[part], marked, strict=True)]

    jobs = [(at, r) for r in range(spec["runs"]["pages"]) for at in range(0, len(paths), 6)]
    return [row for rows in pooled(one, jobs) for row in rows]


def by_id(rows: Iterable[Mapping[str, Any]]) -> dict[str, float]:
    got: dict[str, list[float]] = {}
    for row in rows:
        got.setdefault(row["id"], []).append(row["score"])
    return {k: statistics.fmean(v) for k, v in got.items()}


def share(rows: list[dict[str, Any]]) -> float:
    return statistics.fmean(by_id(rows).values())


def measure(base: str, spec: Mapping[str, Any]) -> dict[str, Any]:
    probe = PROBE.read_text(encoding="utf-8")
    with ux_cdp.Browser() as browser:
        jobs = [e for _ in range(spec["runs"]["errands"]) for e in spec["errand"]]
        errands = pooled(lambda e: run_errand(browser, base, probe, spec, e), jobs, 6)
        labels = label_runs(browser, base, probe, spec)
        pages = page_runs(browser, base, probe, spec)
    mark_errands(spec, errands)
    return {
        "version": spec["version"],
        "base": base,
        "visitor_found_share": share(errands),
        "visitor_labels_share": share(labels),
        "visitor_pages_share": share(pages),
        "calls": SPEND.calls,
        "usd": round(SPEND.usd, 2),
        "errands": errands,
        "labels": labels,
        "pages": pages,
    }


def report(got: Mapping[str, Any]) -> str:
    lines = [f"{got['version']} on {got['base']}: {got['calls']} calls, ${got['usd']:.2f} at list price"]
    for key, name in (("errands", "found"), ("labels", "labels"), ("pages", "pages")):
        scores = by_id(got[key])
        lines.append(f"{name}: {got[f'visitor_{name}_share']:.3f} over {len(scores)}")
        lines += [f"  {v:.2f} {k}" for k, v in sorted(scores.items(), key=lambda kv: kv[1]) if v < 0.9]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score how well a first-time visitor finds and understands the site.")
    ap.add_argument("--base", default=SITE, help=f"site to visit (default {SITE})")
    ap.add_argument("--keep", type=Path, required=True, help="write the whole result here")
    args = ap.parse_args(argv)
    spec = tomllib.loads(SPEC.read_text(encoding="utf-8"))
    try:
        got = measure(args.base.rstrip("/"), spec)
    except (VisitorError, ux_cdp.CdpError, OSError) as err:
        print(f"ux_visitor: not measured: {err}", file=sys.stderr)
        return 2
    args.keep.write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(report(got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
