"""newsletters/ 의 원본으로 docs/ 사이트를 만든다.

    python scripts/build.py                새로 만들기
    python scripts/build.py --add 파일.html  새 뉴스레터를 넣고 만들기
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from difflib import SequenceMatcher
from pathlib import Path
from string import Template

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse as P  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
e = html.escape
FEEDS = ("news", "people", "earnings", "papers")
EXTRA = [("people", "인사·M&A"), ("market", "실적·주가"), ("papers", "백서")]


def load(name):
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


# ---------- 분류·병합 ----------

def categorize(it, cats, warnings):
    if it["kind"] == "people":
        return "people"
    if it["kind"] in ("earnings", "stocks"):
        return "market"
    if it["kind"] == "papers":
        return "papers"
    for c in cats:
        if any(k in it["field"] for k in c["keywords"]):
            return c["id"]
    warnings.append(f"미분류 분야명 '{it['field']}' → 기타: {it['title']}")
    return "etc"


def tag_companies(text, companies):
    out = []
    for name, aliases in companies.items():
        for a in aliases:
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(a)}(?![A-Za-z0-9])", text):
                out.append(name)
                break
    return out


def norm(s):
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


def same_story(a, b):
    if a["kind"] != b["kind"]:
        return False
    ua = {x["url"] for x in a["links"] if x["specific"]}
    ub = {x["url"] for x in b["links"] if x["specific"]}
    if ua & ub:
        return True
    if a["day"] != b["day"]:
        return False
    return SequenceMatcher(None, norm(a["title"]), norm(b["title"])).ratio() >= 0.8


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("&", "").replace("ó", "o")).strip("-")
    return s or hashlib.md5(name.encode()).hexdigest()[:8]


def merge(issues, cats, companies, overrides):
    stories, log = [], {}
    for iss in issues:
        d = iss["date"]
        st = log[d] = {"text": [], "new": [], "merged": [], "hold": [], "warnings": iss["warnings"]}
        for it in iss["items"]:
            if it["kind"] not in FEEDS:
                continue
            if any(h in it["title"] for h in overrides["hide"]):
                st["hold"].append((it["title"], "설정에서 숨김"))
                continue
            if it["hold"] and not any(a in it["title"] for a in overrides["allow"]):
                st["hold"].append((it["title"], it["hold"]))
                continue
            it["category"] = categorize(it, cats, st["warnings"])
            it["companies"] = tag_companies(" ".join((it["org"], it["title"], it["body"])), companies)
            if it["kind"] == "people" and not tag_companies(it["title"], companies):
                # 제목만 봐도 어느 회사 소식인지 알 수 있게 한다
                names = tag_companies(it["org"], companies)
                if names:
                    it["title"] = f"{names[0]}, {it['title']}"
            old = next((s for s in stories if same_story(s, it)), None)
            if old:
                st["merged"].append((it["title"], old["title"]))
                if old["body"] != it["body"]:
                    st["text"].append(("본문 변경", it["title"], it["body"]))
                keep = {k: old[k] for k in ("id", "issues")}
                urls = {x["url"] for x in it["links"]}
                it["links"] += [x for x in old["links"] if x["url"] not in urls]
                old.clear()
                old.update(it, **keep)
                if d not in old["issues"]:
                    old["issues"].append(d)
            else:
                st["new"].append(it["title"])
                st["text"].append(("새 본문", it["title"], it["body"]))
                it["issues"] = [d]
                it["id"] = "a" + hashlib.md5((d + it["kind"] + it["title"]).encode()).hexdigest()[:8]
                stories.append(it)
    # 새 소식 우선, 같은 날짜면 최근 호에 실린 순
    stories.sort(key=lambda s: (s["issues"][0], s["day"]), reverse=True)
    return stories, log


def merge_events(issues):
    out = []
    for iss in reversed(issues):  # 최신호의 이름을 우선
        for it in iss["items"]:
            if it["kind"] == "events" and it["start"] and not it["hold"] and not any(
                    x["start"] == it["start"] and (x["title"].startswith(it["title"])
                                                   or it["title"].startswith(x["title"])) for x in out):
                out.append({k: it[k] for k in ("title", "date", "start", "end")})
    return sorted(out, key=lambda x: x["start"])


# ---------- 화면 ----------

def md(d):
    p = d.split("-")
    return f"{int(p[1])}/{int(p[2])}"


def kdate(d):
    y, m, dd = d.split("-")
    return f"{y}년 {int(m)}월 {int(dd)}일"


def links_html(s):
    out = []
    for x in s["links"]:
        label = e(x["label"]) + ("" if x["specific"] else " (목록 페이지)")
        out.append(f'<a href="{e(x["url"])}" target="_blank" rel="noopener noreferrer">{label}</a>')
    return "".join(out) or '<span class="nolink">원문 링크 없음</span>'


def story_html(s, base, latest, brief=False):
    new = '<span class="new">새 소식</span> ' if s["issues"][0] == latest else ""
    src = f'<span>{e(s["source"])}</span>' if s["source"] else ""
    author = f'<span>{e(s["author"])}</span>' if s["author"] else ""
    head = (f'<div class="when"><time>{e(s["date"])}</time>{src}{author}</div>')
    if brief:
        return (f'<li class="story brief">{head}<div><h3><a href="{base}category/{cat_page(s)}#{s["id"]}">'
                f'{e(s["title"])}</a></h3></div></li>')
    tags = "".join(f'<a href="{base}company/{slug(c)}.html">{e(c)}</a>' for c in s["companies"])
    hist = "".join(f'<a href="{base}issues/{d}.html">{md(d)}</a>' for d in s["issues"])
    org = f'<p class="org">{e(s["org"])}</p>' if s["kind"] == "people" and s["org"] else ""
    return f'''<li class="story" id="{s["id"]}">{head}<div>
{org}<h3>{new}{e(s["title"])}</h3>
{f'<p class="body">{e(s["body"])}</p>' if s["body"] else ""}
<div class="links"><b>원문</b>{links_html(s)}</div>
<div class="tags">{tags}</div>
<div class="hist">실린 호 {hist}</div>
</div></li>'''


def cat_page(s):
    return s["category"] + ".html"


def feed(items, base, latest, **kw):
    if not items:
        return '<p class="empty">아직 실린 기사가 없습니다.</p>'
    return '<ul class="feed">' + "".join(story_html(s, base, latest, **kw) for s in items) + "</ul>"


def events_html(events):
    return '<ol class="events">' + "".join(
        f'<li data-start="{x["start"]}" data-end="{x["end"]}"><span class="dday"></span>'
        f'<div><strong>{e(x["title"])}</strong><time>{e(x["date"])}</time></div></li>' for x in events
    ) + '</ol><p class="empty" data-noevents hidden>예정된 일정이 없습니다.</p>'


def make_pages(issues, stories, events, cats, stocks):
    latest = issues[-1]["date"]
    menu = [(c["id"], c["name"]) for c in cats]
    if any(s["category"] == "etc" for s in stories):
        menu.append(("etc", "기타"))
    menu += EXTRA
    count = {cid: sum(s["category"] == cid for s in stories) for cid, _ in menu}
    layout = Template((ROOT / "templates" / "page.html").read_text(encoding="utf-8"))
    pages = {}

    def page(path, title, content, current="", hero=""):
        base = "../" * path.count("/")
        band = "".join(
            f'<a href="{base}category/{cid}.html" style="--n:{max(count[cid], 1)}"'
            f'{" aria-current=page" if cid == current else ""}><span>{e(n)}</span><b>{count[cid]}</b></a>'
            for cid, n in menu)
        nav = "".join(
            f'<a href="{base}{href}"{" aria-current=page" if key == current else ""}>{n}</a>'
            for key, href, n in (("events", "category/events.html", "일정"),
                                 ("company", "company/index.html", "기업별"),
                                 ("issues", "issues/index.html", "지난 호"),
                                 ("search", "search.html", "검색")))
        pages[path] = layout.substitute(
            title=e(title), base=base, band=band, nav=nav, hero=hero, content=content,
            latest=kdate(latest), latest_iso=latest)

    def simple(title, note, body):
        return f'<header class="pagehead"><h1>{e(title)}</h1><p>{e(note)}</p></header>{body}'

    # 메인
    fresh = [s for s in stories if s["issues"][0] == latest]
    lead_pool = [s for s in fresh if s["kind"] in ("news", "people")] or stories
    lead_pool = sorted(lead_pool, key=lambda s: (not any(x["specific"] for x in s["links"]), s["kind"] != "news"))
    lead, rest = lead_pool[0], [s for s in lead_pool[1:]]
    hero = f'''<section class="lead"><div class="wrap">
<p class="issue">최신호 <a href="issues/{latest}.html">{kdate(latest)}</a></p>
<h1><a href="category/{cat_page(lead)}#{lead["id"]}">{e(lead["title"])}</a></h1>
<p class="body">{e(lead["body"])}</p>
<p class="src">{e(lead["source"])}, {e(lead["date"])}</p>
</div></section>'''
    blocks = ""
    shown = {lead["id"]} | {s["id"] for s in rest}
    for cid, n in menu:
        xs = [s for s in stories if s["category"] == cid and s["id"] not in shown][:3]
        if xs:
            blocks += (f'<section><h2><a href="category/{cid}.html">{e(n)}</a></h2>'
                       f'{feed(xs, "", latest, brief=True)}</section>')
    recent = "".join(f'<li><a href="issues/{i["date"]}.html">{kdate(i["date"])}</a></li>'
                     for i in reversed(issues[-7:]))
    pages_main = f'''<div class="cols"><div>
<section><h2>이번 호에 새로 실린 소식</h2>{feed(rest, "", latest)}</section>{blocks}</div>
<aside><section><h2><a href="category/events.html">다가오는 일정</a></h2>{events_html(events)}</section>
<section><h2><a href="issues/index.html">지난 호</a></h2><ul class="plain">{recent}</ul></section></aside></div>'''
    page("index.html", "통신·위성·반도체 뉴스", pages_main, hero=hero)

    # 카테고리
    for cid, n in menu:
        xs = [s for s in stories if s["category"] == cid]
        body = feed(xs, "../", latest)
        if cid == "market" and stocks:
            rows = "".join(
                f'<tr><th scope="row">{e(s["title"])}</th><td>{e(s["body"])}</td>'
                f'<td>{e(s["source"])}<br><time>{e(s["date"])}</time></td></tr>' for s in stocks)
            body = (f'<section><h2>주요 기업 소식</h2><p class="note">{kdate(latest)} 호 기준</p>'
                    f'<div class="scroll"><table><thead><tr><th>기업</th><th>내용</th><th>출처</th></tr></thead>'
                    f'<tbody>{rows}</tbody></table></div></section><section><h2>실적</h2>{body}</section>')
        page(f"category/{cid}.html", n, simple(n, f"기사 {len(xs)}건", body), cid)
    page("category/events.html", "일정",
         simple("일정", "지난 일정은 자동으로 숨깁니다.", events_html(events)), "events")

    # 기업별
    by = {}
    for s in stories:
        for c in s["companies"]:
            by.setdefault(c, []).append(s)
    for c, xs in by.items():
        page(f"company/{slug(c)}.html", c, simple(c, f"기사 {len(xs)}건", feed(xs, "../", latest)), "company")
    lst = "".join(f'<li><a href="{slug(c)}.html">{e(c)}</a> <b>{len(xs)}</b></li>'
                  for c, xs in sorted(by.items(), key=lambda kv: kv[0].lower()))
    page("company/index.html", "기업별",
         simple("기업별", f"기업 {len(by)}곳", f'<ul class="companies">{lst}</ul>'), "company")

    # 날짜별
    lst = ""
    for i in reversed(issues):
        d = i["date"]
        xs = [s for s in stories if d in s["issues"]]
        n_new = sum(s["issues"][0] == d for s in xs)
        lst += (f'<li><a href="{d}.html">{kdate(d)}</a>'
                f'<span>기사 {len(xs)}건, 처음 실린 소식 {n_new}건</span></li>')
        body = "".join(f'<section><h2>{e(n)}</h2>{feed(ys, "../", latest)}</section>'
                       for cid, n in menu if (ys := [s for s in xs if s["category"] == cid]))
        page(f"issues/{d}.html", f"{kdate(d)} 호",
             simple(f"{kdate(d)} 호", f"기사 {len(xs)}건", body), "issues")
    page("issues/index.html", "지난 호",
         simple("지난 호", f"모두 {len(issues)}개 호", f'<ul class="issuelist">{lst}</ul>'), "issues")

    # 검색
    idx = [{"t": s["title"], "b": s["body"], "o": s["org"], "s": s["source"], "d": s["date"],
            "c": s["companies"], "u": f'category/{cat_page(s)}#{s["id"]}'} for s in stories]
    data = json.dumps(idx, ensure_ascii=False).replace("<", "\\u003c")
    pages["assets/search-index.js"] = f"window.SEARCH_INDEX={data};\n"
    page("search.html", "검색", simple("검색", "제목, 내용, 기업, 매체에서 찾습니다.",
         '<form role="search" class="search"><label for="q">검색어</label>'
         '<input id="q" type="search" autocomplete="off" placeholder="예: Skylo 6G"></form>'
         '<p id="count" role="status"></p><ul class="feed" id="results"></ul>'
         '<script src="assets/search-index.js"></script>'), "search")
    return pages


def find_leaks(pages, blocked):
    """제외한 칸의 문장이 결과물에 들어갔는지 확인한다."""
    blob = norm(html.unescape(" ".join(pages.values())))
    leaks = []
    for text in blocked:
        for s in P.sentences(text):
            k = norm(s)
            if len(k) >= 15 and k in blob:
                leaks.append(s)
    return sorted(set(leaks))


def write_site(pages):
    docs = ROOT / "docs"
    for sub in ("category", "company", "issues", "assets"):
        if (docs / sub).exists():
            shutil.rmtree(docs / sub)
    shutil.copytree(ROOT / "templates" / "assets", docs / "assets")
    for path, text in pages.items():
        f = docs / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")
    (docs / ".nojekyll").write_text("", encoding="utf-8")


def report(issue, st):
    L = [f"[{issue['date']}] 신규 {len(st['new'])}건, 병합 {len(st['merged'])}건, "
         f"보류 {len(st['hold'])}건, 경고 {len(st['warnings'])}건"]
    L += [f"  {k}  {t}\n          {b or '(본문 없음)'}" for k, t, b in st["text"]]
    L += [f"  병합  {a}" + (f"  ←  {b}" if a != b else "") for a, b in st["merged"]]
    L += [f"  보류  {t} ({why})" for t, why in st["hold"]]
    L += [f"  경고  {w}" for w in st["warnings"]]
    L += [f"  문장 제외  {t}: {s}" for t, s in issue["held"]]
    return "\n".join(L)


def add_issue(path):
    text = Path(path).read_text(encoding="utf-8")
    d = P.parse(text)["date"]
    dst = ROOT / "newsletters" / d[:4] / f"{d}.html"
    dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"{'교체' if dst.exists() else '추가'}: {dst.relative_to(ROOT)}")
    dst.write_text(text, encoding="utf-8")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--add", nargs="+", default=[], metavar="파일")
    args = ap.parse_args()
    private = ROOT / "config" / "private.json"
    if not private.exists():
        sys.exit("config/private.json 이 없어 멈췄습니다. 제외 규칙 없이는 사이트를 만들지 않습니다. 백업에서 복원하세요.")
    overrides = json.loads(private.read_text(encoding="utf-8"))
    P.configure(overrides)
    for f in args.add:
        add_issue(f)
    files = sorted((ROOT / "newsletters").glob("*/*.html"))
    if not files:
        sys.exit("newsletters/ 에 원본이 없습니다. 사이트를 바꾸지 않았습니다.")
    issues = sorted((P.parse(f.read_text(encoding="utf-8")) for f in files), key=lambda i: i["date"])
    cats = load("categories.json")["categories"]
    stories, log = merge(issues, cats, load("companies.json"), overrides)
    last = issues[-1]
    stocks = []
    for it in last["items"]:
        if it["kind"] == "stocks":
            if it["hold"]:
                log[last["date"]]["hold"].append((f"주식 뉴스 - {it['title']}", it["hold"]))
            else:
                stocks.append(it)
                log[last["date"]]["text"].append(("주식 뉴스", it["title"], it["body"]))
    pages = make_pages(issues, stories, merge_events(issues), cats, stocks)
    data = json.dumps([{k: v for k, v in s.items() if k != "hold"} for s in stories],
                      ensure_ascii=False, indent=1)

    leaks = find_leaks({**pages, "data": data}, [b for i in issues for b in i["blocked"]])
    if leaks:
        print("중단: 제외 대상 문장이 결과에 들어 있어 사이트를 바꾸지 않았습니다.")
        for s in leaks:
            print("  -", s)
        sys.exit(1)

    write_site(pages)
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "articles.json").write_text(data, encoding="utf-8", newline="\n")
    (ROOT / "reports").mkdir(exist_ok=True)
    for i in issues:
        (ROOT / "reports" / f"{i['date']}.txt").write_text(report(i, log[i["date"]]), encoding="utf-8")
    print(report(last, log[last["date"]]))
    print(f"완료: {len(issues)}개 호, 기사 {len(stories)}건, 페이지 {len(pages) - 1}개. 제외 문장 검사 통과.")


if __name__ == "__main__":
    main()
