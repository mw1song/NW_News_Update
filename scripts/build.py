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
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from string import Template

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse as P  # noqa: E402
import slides as S  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
e = html.escape
FEEDS = ("news", "people", "earnings", "papers")
EXTRA = [("people", "인사·M&A"), ("market", "실적·주가"), ("papers", "Report & White Paper")]


def load(name):
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


# ---------- 분류·병합 ----------

def categorize(it, cats, warnings):
    """분류 id 목록. 첫 번째가 기본 분류이고, 나머지는 함께 싣는 분류다."""
    if it["kind"] == "people":
        return ["people"]
    if it["kind"] in ("earnings", "stocks"):
        return ["market"]
    if it["kind"] == "papers":
        return ["papers"]
    hits = [c for c in cats if any(k in it["field"] for k in c["keywords"])]
    if hits:
        return [c["id"] for c in hits if not c.get("last")][:1] + [c["id"] for c in hits if c.get("last")]
    warnings.append(f"미분류 분야명 '{it['field']}' → 기타: {it['title']}")
    return ["etc"]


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


def check_notes(curated, banned):
    """정리 파일의 형식과 표현을 확인한다. 문제가 있으면 게시하지 않는다."""
    bad, seen = [], set()
    for c in curated:
        if c["id"] in seen:
            bad.append(f"{c['id']}: id 중복")
        seen.add(c["id"])
        if c.get("by_url") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", P.iso_start(c["date"])):
            bad.append(f"{c['id']}: URL로 추가한 기사는 date 에 게시일(YYYY-MM-DD)이 필요합니다")
        if len(c.get("timeline", {}).get("rows", [])) > 6:
            bad.append(f"{c['id']}: 일정은 6개까지 넣을 수 있습니다")
        for r in c.get("timeline", {}).get("rows", []):
            ok = all(re.fullmatch(r"(\d{4}(-\d{2}){0,2})?", r[k]) for k in ("start", "end")) and (r["start"] or r["end"])
            if not ok or (r["start"] and r["end"] and edge(r["start"]) >= edge(r["end"], True)):
                bad.append(f"{c['id']}: 일정 '{r['label']}' 의 날짜 확인 필요")
        if len(c["points"]) != 3 or not all(c["points"]) or not c["insight"]:
            bad.append(f"{c['id']}: 핵심 요약 3개와 시사점이 필요합니다")
        bad += [f"{c['id']}: 개조식이 아닌 문장 '{t}'" for t in [*c["points"], c["insight"]]
                if re.search(r"(?:다|[세어아해에예]요)(?:[.]|$)", t)]
        text = " ".join([c["title"], *c["points"], c["insight"]])
        bad += [f"{c['id']}: 쓰지 않기로 한 표현 '{m}'" for m in re.findall("|".join(banned), text)]
    return bad


def matches(c, it):
    """정리한 기사 c 가 뉴스레터 항목 it 에 실렸는지. 한 줄에 여러 기사가 묶일 수 있다."""
    return c["kind"] == it["kind"] and any(
        m in it["title"] or any(m in x["url"] for x in it["links"]) for m in c["match"])


def from_note(c, companies):
    s = {k: c.get(k, "") for k in ("id", "kind", "category", "title", "org", "date", "source", "author", "insight")}
    s["also"] = c.get("also", [])
    s["points"] = c["points"]
    s["body"] = " ".join(c["points"])
    s["day"] = P.iso_start(c["date"])
    s["links"] = [{"url": u, "label": n, "specific": P.specific_url(u)} for n, u in c["links"]]
    s["companies"] = tag_companies(" ".join((s["org"], s["title"], *c["points"])), companies)
    s["issues"], s["new_in"] = [], []
    for k in ("image", "timeline"):
        if c.get(k):
            s[k] = c[k]
    return s


def with_added(issues, curated):
    """URL로 직접 추가한 기사(by_url)는 게시일에 싣는다. 그날 뉴스레터가 없으면 빈 호를 만든다."""
    have = {i["date"] for i in issues}
    extra = {P.iso_start(c["date"]) for c in curated if c.get("by_url")} - have
    return sorted(issues + [{"date": d, "items": [], "blocked": [], "warnings": [], "held": []} for d in extra],
                  key=lambda i: i["date"])


def merge(issues, cats, companies, overrides, curated=()):
    stories, log = [], {}
    notes = {c["id"]: from_note(c, companies) for c in curated}
    for iss in issues:
        d = iss["date"]
        st = log[d] = {"text": [], "new": [], "merged": [], "hold": [], "warnings": iss["warnings"]}
        for c in curated:
            s = notes[c["id"]]
            if c.get("by_url") and s["day"] == d and d not in s["issues"]:
                if not s["issues"]:
                    stories.append(s)
                    st["new"].append(s["title"])
                    st["text"].append(("새 본문", s["title"], " / ".join(s["points"])))
                s["issues"].append(d)
                s["new_in"].append(d)
        for it in iss["items"]:
            if it["kind"] not in FEEDS:
                continue
            if any(h in it["title"] for h in overrides["hide"]):
                st["hold"].append((it["title"], "설정에서 숨김"))
                continue
            hits = [notes[c["id"]] for c in curated if matches(c, it)]
            for s in hits:
                if not s["issues"]:
                    stories.append(s)
                    st["new"].append(s["title"])
                    st["text"].append(("새 본문", s["title"], " / ".join(s["points"])))
                elif d not in s["issues"]:
                    st["merged"].append((it["title"], s["title"]))
                if d not in s["issues"]:
                    s["issues"].append(d)
                if it["marked_new"] and d not in s["new_in"]:
                    s["new_in"].append(d)
            if hits:
                continue
            if it["hold"] and not any(a in it["title"] for a in overrides["allow"]):
                st["hold"].append((it["title"], it["hold"]))
                continue
            st["warnings"].append(f"요약 작성 필요: {it['title']}")
            it["category"], *it["also"] = categorize(it, cats, st["warnings"])
            it["companies"] = tag_companies(" ".join((it["org"], it["title"], it["body"])), companies)
            if it["kind"] == "people" and not tag_companies(it["title"], companies):
                # 제목만 봐도 어느 회사 소식인지 알 수 있게 한다
                names = tag_companies(it["org"], companies)
                if names:
                    it["title"] = f"{names[0]}, {it['title']}"
            old = next((s for s in stories if "points" not in s and same_story(s, it)), None)
            if old:
                st["merged"].append((it["title"], old["title"]))
                if old["body"] != it["body"]:
                    st["text"].append(("본문 변경", it["title"], it["body"]))
                keep = {k: old[k] for k in ("id", "issues", "new_in")}
                urls = {x["url"] for x in it["links"]}
                it["links"] += [x for x in old["links"] if x["url"] not in urls]
                old.clear()
                old.update(it, **keep)
                if d not in old["issues"]:
                    old["issues"].append(d)
            else:
                st["new"].append(it["title"])
                st["text"].append(("새 본문", it["title"], it["body"]))
                it["issues"], it["new_in"] = [d], [d] if it["marked_new"] else []
                it["id"] = "a" + hashlib.md5((d + it["kind"] + it["title"]).encode()).hexdigest()[:8]
                stories.append(it)
    stories.sort(key=lambda s: (s["day"], s["issues"][0]), reverse=True)
    return stories, log


def merge_events(issues):
    out = []
    fixes = json.loads((ROOT / "config" / "events.json").read_text(encoding="utf-8"))
    fixes.pop("_설명", None)
    for iss in reversed(issues):  # 최신호의 이름을 우선
        for it in iss["items"]:
            if it["kind"] == "events" and it["start"] and not it["hold"] and not any(
                    x["start"] == it["start"] and (x["title"].startswith(it["title"])
                                                   or it["title"].startswith(x["title"])) for x in out):
                out.append({k: it[k] for k in ("title", "date", "start", "end")})
    for x in out:
        for a, b in fixes.items():
            x["title"] = x["title"].replace(a, b)
    return sorted(out, key=lambda x: x["start"])


# ---------- 화면 ----------

def kdate(d):
    return d.replace("-", "/")


def fdate(text, day=""):
    """글 속의 날짜를 2026/12/29 형식으로 바꾼다. 연도가 없는 월·일은 기사 날짜(day)에서 가까운 해로 본다."""
    def full(y, m, d=None):
        return "/".join([y, m.zfill(2)] + ([d.zfill(2)] if d else []))

    def near(m):
        y, mo = int(day[:4]), int(day[5:7])
        gap = int(m[1]) - mo
        return full(str(y - (gap > 6) + (gap < -6)), m[1], m[2])

    def span(m):
        start = full(m[1], m[2], m[3])
        return f"{start} ~ {full(m[1], m[4] or m[2], m[5])}"

    text = re.sub(r"\b(20\d\d)[-.](\d{1,2})[-.](\d{1,2})\s*~\s*(?:(\d{1,2})[-.])?(\d{1,2})(?![\d.-])", span, text)
    text = re.sub(r"\b(20\d\d)[-.](\d{1,2})[-.](\d{1,2})(?!\d)", lambda m: full(*m.groups()), text)
    text = re.sub(r"\b(20\d\d)-(\d{2})(?![\d-])", lambda m: full(*m.groups()), text)
    text = re.sub(r"(20\d\d)년\s*(\d{1,2})월(?:\s*(\d{1,2})일)?", lambda m: full(*m.groups()), text)
    return re.sub(r"(?<!\d)(\d{1,2})월\s*(\d{1,2})일", near, text) if len(day) >= 7 else text


def use_fdate(s):
    for k in ("title", "body", "insight", "date"):
        if s.get(k):
            s[k] = fdate(s[k], s.get("day", ""))
    if s.get("points"):
        s["points"] = [fdate(p, s["day"]) for p in s["points"]]


def edge(text, last=False):
    """'2027', '2026-10', '2026-12-31' 의 첫날, last 이면 다음 날(끝 경계)"""
    y, m, d = ([int(x) for x in text.split("-")] + [0, 0])[:3]
    if not last:
        return date(y, m or 1, d or 1)
    if d:
        return date(y, m, d) + timedelta(days=1)
    return date(y + (m in (0, 12)), m % 12 + 1 if m else 1, 1)


def timeline_html(s, latest):
    """가로 바 하나에 시점을 찍고 항목을 위아래로 나눠 적는다. 오늘 위치는 화면에서 다시 맞춘다."""
    t = s.get("timeline")
    if not t:
        return ""
    lo, hi = date(t["from"], 1, 1), date(t["to"], 1, 1)

    def pos(d):
        return round(min(max((d - lo) / (hi - lo), 0), 1) * 100, 2)

    def name(x):
        return x.replace("-", "/") if "-" in x else f"{x}년"
    items = []
    for r in t["rows"]:
        a, b = r["start"], r["end"]
        if r.get("limit"):
            when, x0 = f"{name(b)}까지", pos(edge(b, True))
            x1 = x0
        elif not b:
            when, x0 = f"{name(a)}부터", pos(edge(a))
            x1 = x0
        else:
            when = name(a) if a == b else f"{name(a)}\u00a0~\u00a0{name(b)}"
            when += " (월\u00a0미공개)" if a == b and "-" not in a else ""
            x0, x1 = pos(edge(a)), pos(edge(b, True))
            if a == b and "-" in a:  # 하루나 한 달은 점 하나로 찍는다
                x0 = x1 = round((x0 + x1) / 2, 2)
        when = r.get("when", when)  # 상반기·1분기·연말처럼 원문 표현을 살릴 때
        when += f", {r['note']}" if r.get("note") else ""
        items.append((x0, x1, when, r))
    items.sort(key=lambda i: i[:2])
    # 이웃한 둘을 위아래로 나누되, 같은 쪽에서 기간 표시가 겹치면 서로 바꾼다.
    sides = ([], [])
    for n in range(0, len(items), 2):
        pair = items[n:n + 2]
        hit = any(q[0] < p[1] and p[0] < q[1] for k, p in enumerate(pair) for q in sides[k] if p[0] < p[1] and q[0] < q[1])
        for k, p in enumerate(pair):
            sides[k ^ hit].append(p)
    cols = max(len(x) for x in sides)
    lis, lines, marks = [], "", ""
    for k, side in enumerate(sides):
        for c, (x0, x1, when, r) in enumerate(side):
            mid = (c + .5) * 100 / cols
            at = min(max(mid, x0), x1)
            lis.append((x0, x1, f'<li style="grid-area:{3 if k else 1}/{c + 1}"><span>{e(when)}</span><strong>{e(r["label"])}</strong></li>'))
            lines += f'<path d="M{mid:.2f} {58 if k else 0}L{at:.2f} {40 if k else 18}"/>'
            if x0 < x1:
                marks += f'<i class="span{" low" if k else ""}" style="left:{x0}%;width:{x1 - x0:.2f}%"></i>'
            else:
                marks += f'<i class="{"end" if r.get("limit") else "dot"}" style="left:{x0}%"></i>'
    step = 1 if t["to"] - t["from"] <= 8 else 2
    years = "".join(f'<span style="left:{pos(date(y, 1, 1))}%">{y}</span>' for y in range(t["from"], t["to"], step))
    src = ", ".join(f'<a href="{e(u)}" target="_blank" rel="noopener noreferrer">{e(n)}</a>' for n, u in t.get("source", []))
    src = f"<p>일정 근거 추가: {src}</p>" if src else ""
    return (f'<section class="gantt" data-lo="{lo}" data-hi="{hi}" style="--t:{pos(date.fromisoformat(latest)) / 100};--c:{cols}">'
            f'<div class="key"><h4>{e(t["title"])}</h4><span class="k1">지난 기간</span><span class="k2">예정</span>'
            f'<span class="k3">시한</span><span class="k4">오늘</span></div><ul>'
            + "".join(h for *_, h in sorted(lis))
            + f'<li class="rail" aria-hidden="true"><svg viewBox="0 0 100 58" preserveAspectRatio="none">{lines}</svg>'
            f'<div class="line"><div>{years}</div><div>{years}</div></div>{marks}<i class="now"></i></li></ul>{src}</section>')


def links_html(s):
    """매체 이름에 원문 링크를 건다. 링크가 없는 매체는 이름만 적는다."""
    out = []
    for x in s["links"]:
        label = e(x["label"]) + ("" if x["specific"] else " (목록 페이지)")
        out.append(f'<a href="{e(x["url"])}" target="_blank" rel="noopener noreferrer">{label}</a>')
    if out:
        out.insert(0, '<span class="srcs">원문링크</span>')
    names = [x["label"] for x in s["links"]]
    out += [f"<span>{e(p)}</span>" for p in s["source"].split(" / ")
            if p.strip() and not any(p in n or n in p for n in names)]
    return "".join(out)


def title_html(s, fallback=""):
    """제목을 누르면 원문이 열린다. 기사 주소를 목록 주소보다 먼저 쓴다."""
    x = next((x for x in s["links"] if x["specific"]), s["links"][0] if s["links"] else None)
    if x:
        return f'<a href="{e(x["url"])}" target="_blank" rel="noopener noreferrer">{e(s["title"])}</a>'
    return f'<a href="{fallback}">{e(s["title"])}</a>' if fallback else e(s["title"])


def is_new(s, latest):
    """그 날짜의 호에 처음 실렸거나, 그 호가 NEW로 표시한 기사"""
    return s["issues"][0] == latest or latest in s["new_in"]


def points_html(s):
    if s.get("points"):
        return '<ul class="points">' + "".join(f"<li>{e(p)}</li>" for p in s["points"]) + "</ul>"
    return f'<p class="body">{e(s["body"])}</p>' if s["body"] else ""


def insight_html(s):
    return f'<div class="insight"><b>업계 시사점</b><p>{e(s["insight"])}</p></div>' if s.get("insight") else ""


def logos_html(s, base):
    """기사에 나온 업체의 로고. 파일이 없는 업체는 이름으로 적고, 특정 업체가 없으면 비워 둔다."""
    out = ""
    for c in s["companies"]:
        f = next((ROOT / "templates" / "assets" / "logos").glob(slug(c) + ".*"), None)
        out += (f'<img src="{base}assets/logos/{f.name}" alt="{e(c)}" loading="lazy">' if f else f"<b>{e(c)}</b>")
    return out


def image_html(s, base=""):
    """원문 매체가 공개한 대표 이미지를 그 매체 주소에서 바로 불러온다. 없거나 열리지 않으면 업체 로고를 넣는다."""
    m, logos = s.get("image"), logos_html(s, base)
    if not m:  # 백서는 1장 요약 이미지가 따로 있다
        return f'<figure class="logos">{logos}</figure>' if logos and not s.get("slide") else ""
    return (f'<figure><a href="{e(m["page"])}" target="_blank" rel="noopener noreferrer">'
            f'<img src="{e(m["url"])}" alt="{e(s["title"])} 관련 이미지" loading="lazy" referrerpolicy="no-referrer" '
            f'onerror="var f=this.closest(\'figure\'),t=f.querySelector(\'template\');f.className=t.innerHTML?\'logos\':\'\';f.replaceChildren(t.content)"></a>'
            f'<figcaption>이미지: {e(m["credit"])}</figcaption><template>{logos}</template></figure>')


# 기간: 최신호 날짜를 포함해 거꾸로 센 날수
DAYS = 7  # 상단에서 바로 고를 수 있는 날짜 수. 그 이전은 "지난 호"에서 본다.
PERIODS = [("day", "일간", 1), ("week", "주간", 7), ("month", "월간", 30)]


def since(latest, days):
    return (date.fromisoformat(latest) - timedelta(days=days - 1)).isoformat()


def in_period(s, latest, days):
    return any(since(latest, days) <= d <= latest for d in s["issues"])


def period_attr(s, latest, skip=()):
    """화면에서 날짜·기간을 바꿀 때 쓰는 값: 실린 날짜, NEW인 날짜, 위쪽에 이미 보여서 뺄 날짜"""
    new = [d for d in s["issues"] if is_new(s, d)]
    show = in_period(s, latest, 1) and latest not in skip
    return (f' data-d="{" ".join(s["issues"])}" data-new="{" ".join(new)}"'
            + (f' data-skip="{" ".join(skip)}"' if skip else "") + ("" if show else " hidden"))


def story_html(s, base, latest, brief=False, period=False, skips=None, anchor=True):
    attr = period_attr(s, latest, (skips or {}).get(s["id"], ())) if period else ""
    new = '<span class="new">NEW</span> ' if is_new(s, latest) else ""
    if period and not new:
        new = '<span class="new" hidden>NEW</span> '
    author = f'<span>{e(s["author"])}</span>' if s["author"] else ""
    # 제목 위 한 줄: 날짜, 분류, 업체, 원문
    cat = "".join(f'<a class="cat" href="{base}category/{c}.html">{e(n)}</a>' for c, n in s["labels"])
    tags = "".join(f'<a class="co" href="{base}company/{slug(c)}.html">{e(c)}</a>' for c in s["companies"])
    head = f'<div class="when"><time>{e(s["date"])}</time>{cat}{tags}{links_html(s)}{author}</div>'
    org = f'<p class="org">{e(s["org"])}</p>' if s["kind"] == "people" and s["org"] and s["org"] not in s["companies"] and s["org"] not in s["title"] else ""
    text, image = points_html(s), image_html(s, base) + insight_html(s)  # 시사점은 사진 아래까지 전체 폭
    below = timeline_html(s, latest) + slide_html(s, base)
    if brief:  # 제목만 보이고, 누르면 아래로 펼쳐진다
        return (f'<li class="story brief"{attr}>{head}<details><summary><h3>{e(s["title"])} {new}</h3></summary>'
                f'{org}<div class="sum"><div>{text}</div>{image}</div>{below}</details></li>')
    return f'''<li class="story"{f' id="{s["id"]}"' if anchor else ""}{attr}><div class="sum">{head}
{org}<h3>{new}{title_html(s)}</h3>
<div>{text}</div>{image}</div>{below}</li>'''


def in_cat(s, cid):
    """기본 분류이거나 함께 싣는 분류인지"""
    return cid == s["category"] or cid in s["also"]


def check_slides(slides, curated, banned):
    """백서 1장 요약의 항목·표현과 이미지가 최신인지 확인한다."""
    bad, ids = [], {c["id"] for c in curated}
    for sid, s in slides.items():
        if sid not in ids:
            bad.append(f"{sid}: stories.json 에 없는 요약")
        lines = [t for p in S.PARTS for t in s.get(p, [])]
        bad += [f"{sid}: '{p}' 항목이 비어 있음" for p in S.PARTS if not s.get(p)]
        bad += [f"{sid}: 개조식이 아닌 문장 '{t}'" for t in lines if re.search(r"(?:다|[세어아해에예]요)(?:[.]|$)", t)]
        bad += [f"{sid}: 쓰지 않기로 한 표현 '{m}'" for m in re.findall("|".join(banned), json.dumps(s, ensure_ascii=False))]
        if all(s.get(p) for p in S.PARTS) and not (S.OUT / S.file_name(sid, s)).exists():
            bad.append(f"{sid}: 이미지가 없거나 옛것. python scripts/slides.py 실행 필요")
    return bad


def slide_html(s, base):
    """백서 1장 요약. 누르면 확대하고, 스크립트가 없으면 이미지 주소로 연다."""
    if not s.get("slide"):
        return ""
    return (f'<a class="slide" href="{base}assets/slides/{s["slide"]}" aria-label="{e(s["title"])} 1장 요약 확대">'
            f'<img src="{base}assets/slides/{s["slide"]}" width="1920" height="1080" loading="lazy" alt="{e(s["title"])} 1장 요약">'
            '<span>1장 요약 확대</span></a>')


def cat_page(s):
    return s["category"] + ".html"


def feed(items, base, latest, top=0, **kw):
    if not items:
        return '<p class="empty">실린 기사 없음</p>'
    body = "".join(story_html(s, base, latest, **kw) for s in items)
    if not kw.get("period"):
        return f'<ul class="feed">{body}</ul>'
    none = " hidden" if any(in_period(s, latest, 1) for s in items) else ""
    return (f'<ul class="feed" data-feed{f" data-top={top}" if top else ""}>{body}</ul>'
            f'<p class="empty"{none}>해당 기간 기사 없음</p>')


def events_html(events):
    return '<ol class="events">' + "".join(
        f'<li data-start="{x["start"]}" data-end="{x["end"]}"><span class="dday"></span>'
        f'<div><strong>{e(x["title"])}</strong><time>{e(fdate(x["date"]))}</time></div></li>' for x in events
    ) + '</ol><p class="empty" data-noevents hidden>예정된 일정 없음</p>'


def extra_html(events, issues, base):
    """모든 페이지 오른쪽 끝의 다가오는 일정과 지난 호"""
    recent = "".join(f'<li><a href="{base}issues/{i["date"]}.html">{kdate(i["date"])}</a></li>' for i in reversed(issues[-7:]))
    return f'''<aside class="extra" aria-label="일정과 지난 호"><section><h2><a href="{base}category/events.html">다가오는 일정</a></h2>{events_html(events)}</section>
<section><h2><a href="{base}issues/index.html">지난 호</a></h2><ul class="plain">{recent}</ul></section></aside>'''


def side_groups(conf, companies):
    """좌우 메뉴의 업체 묶음. 오른쪽은 통신장비사 다음에 파트너사를 매출이 큰 순서로, 매출 비공개는 맨 뒤."""
    r = conf["right"]
    ranked = sorted(r["revenue"], key=lambda c: -(r["revenue"][c] or 0))
    left = [(g["name"], g["companies"], "") for g in conf["left"]]
    right = [(r["top"]["name"], r["top"]["companies"], ""), (r["name"], ranked, r["note"])]
    names = [c for _, cs, _ in left + right for c in cs]
    wrong = sorted({c for c in names if c not in companies or names.count(c) > 1} | (set(companies) - set(names)))
    if wrong:
        raise ValueError(f"config/sidebar.json 과 companies.json 의 업체가 맞지 않습니다: {', '.join(wrong)}")
    return left, right


def side_html(sid, label, groups, n, base, current):
    """한쪽 메뉴. groups 의 (이름, 업체들, 설명) 하나가 대분류 하나."""
    body = "".join(
        f'<div class="grp"><button type="button" aria-expanded="false" aria-controls="{sid}-{i}">{e(name)}</button>'
        f'<div id="{sid}-{i}"><h2>{e(name)}</h2>{f"<p>{e(note)}</p>" if note else ""}<ul>' + "".join(
            f'<li><a href="{base}company/{slug(c)}.html"{" aria-current=page" if c == current else ""}'
            f'{"" if n.get(c) else " class=none"}><span>{e(c)}</span><b>{n.get(c, 0)}</b></a></li>' for c in cs)
        + "</ul></div></div>" for i, (name, cs, note) in enumerate(groups, 1))
    return f'<nav class="side" id="{sid}" aria-label="{e(label)}">{body}</nav>'


def pick_lead(stories, d, picks=None):
    """첫 화면 큰 기사: config/highlight.json 에서 그날 고른 기사. 고른 것이 없으면 그날까지 나온 가장 최근 Light Reading 기사. 같은 날이면 Light Reading 이 첫 출처인 것, 먼저 적은 것 순."""
    chosen = (picks or {}).get(d)
    if chosen:
        return next(s for s in stories if s["id"] == chosen)
    xs = [s for s in stories if s["kind"] != "papers" and s["day"] and s["day"] <= d
          and any(x["specific"] and "lightreading.com/" in x["url"] for x in s["links"])]
    return max(xs, key=lambda s: (s["day"], s["source"].startswith("Light Reading")), default=None)


def gate_value(private):
    """비밀번호 원문 대신 페이지에 넣는 확인값. 설정이 없으면 잠금 없이 올라가지 않도록 멈춘다."""
    p = private.get("site_password") or {}
    if not p.get("password") or not p.get("salt"):
        sys.exit("config/private.json 에 site_password 가 없어 멈췄습니다. 사이트를 바꾸지 않았습니다.")
    rounds = 600_000
    key = hashlib.pbkdf2_hmac("sha256", p["password"].encode(), bytes.fromhex(p["salt"]), rounds)
    return f'{p["salt"]}:{rounds}:{key.hex()}'


def check_picks(picks, stories, days):
    """첫 화면 기사 선택이 실제 날짜와 기사를 가리키는지 확인한다."""
    found = {s["id"]: s for s in stories}
    bad = []
    for d, sid in picks.items():
        if d not in days:
            bad.append(f"{d}: 사이트에 없는 날짜")
        if sid not in found:
            bad.append(f"{d}: 없는 기사 {sid}")
        elif found[sid]["day"] and found[sid]["day"] > d:
            bad.append(f"{d}: 그날보다 늦게 나온 기사 {sid}")
    return bad


def make_pages(issues, stories, events, cats, stocks, stock_day, side=((), ()), picks=None, gate=""):
    latest = issues[-1]["date"]
    menu = [(c["id"], c["name"]) for c in cats if not c.get("last")]
    if any(s["category"] == "etc" for s in stories):
        menu.append(("etc", "기타"))
    menu += EXTRA + [(c["id"], c["name"]) for c in cats if c.get("last")]
    plan = {c["id"] for c in cats if c.get("plan")}  # 예정 일정도 함께 보여주고 세는 분류
    ends = [x["end"] for x in events]
    names = dict(menu)
    for s in stories:
        wrong = {s["category"], *s["also"]} - set(names)
        if wrong or s["category"] in s["also"]:
            raise ValueError(f"{s['id']}: 분류 id 가 없거나 겹칩니다: {', '.join(wrong or s['also'])}")
        s["labels"] = [(c, names[c]) for c in (s["category"], *s["also"])]
    coming = {cid: sum(x >= latest for x in ends) if cid in plan else 0 for cid, _ in menu}
    days = [i["date"] for i in reversed(issues[-DAYS:])]
    counts = {cid: {d: {k: sum(in_cat(s, cid) and in_period(s, d, n) for s in stories)
                        for k, _, n in PERIODS}
                    | {"new": sum(in_cat(s, cid) and is_new(s, d) for s in stories)} for d in days}
              for cid, _ in menu}
    new_all = {d: sum(is_new(s, d) for s in stories) for d in days}  # 여러 분류에 실려도 한 번만 센다
    count = {cid: c[latest] for cid, c in counts.items()}
    dates = "".join(
        ('<span class="lbl">지난 날짜</span>' if n == 1 else "")
        + f'<button type="button" data-date="{d}" aria-pressed="{"false" if n else "true"}" aria-label="{kdate(d)}">'
          f'{kdate(d)}</button>' for n, d in enumerate(days))
    tabs = "".join(f'<button type="button" data-period="{k}" data-days="{n}" '
                   f'aria-pressed="{"true" if k == "day" else "false"}">{name}</button>' for k, name, n in PERIODS)
    by = {}
    for s in stories:
        for c in s["companies"]:
            by.setdefault(c, []).append(s)
    n_by = {c: len(xs) for c, xs in by.items()}
    # 모양·동작 파일이 바뀌면 주소도 바뀌어, 새 페이지에 옛 파일이 섞이지 않는다
    looks = [ROOT / "templates" / "assets" / n for n in ("style.css", "site.js")]
    ver = hashlib.md5(b"".join(f.read_bytes() for f in looks)).hexdigest()[:8]
    layout = Template((ROOT / "templates" / "page.html").read_text(encoding="utf-8"))
    pages = {}

    def page(path, title, content, current="", hero="", company=""):
        base = "../" * path.count("/")
        band = "".join(
            f'<div class="cell"{f""" data-ends="{" ".join(ends)}" """.rstrip() if cid in plan else ""}'
            f' data-counts="{e(json.dumps(counts[cid], separators=(",", ":")))}">'
            f'<a href="{base}category/{cid}.html"{" aria-current=page" if cid == current else ""}>'
            f'<span>{e(n)}</span><b>{count[cid]["day"] + coming[cid]}</b></a>'
            f'<a class="newlink" href="{base}category/{cid}.html?new=1" aria-label="{e(n)} NEW 기사만 보기"'
            f'{"" if count[cid]["new"] else " hidden"}>NEW <i>{count[cid]["new"]}</i></a></div>'
            for cid, n in menu)
        nav = "".join(
            f'<a href="{base}{href}"{" aria-current=page" if key == current else ""}>{n}</a>'
            for key, href, n in (("events", "category/events.html", "일정"),
                                 ("company", "company/index.html", "기업별"),
                                 ("issues", "issues/index.html", "지난 호"),
                                 ("search", "search.html", "검색")))
        pages[path] = layout.substitute(
            title=e(title), base=base, gate=gate, aside=extra_html(events, issues, base), ver=ver,
            left=side_html("side-left", "통신사별 기사", side[0], n_by, base, company) if side[0] else "",
            right=side_html("side-right", "장비사·파트너사별 기사", side[1], n_by, base, company) if side[1] else "", band=band, nav=nav, hero=hero, content=content,
            latest=kdate(latest), latest_iso=latest, tabs=tabs, dates=dates,
            new_all=new_all[latest], new_counts=e(json.dumps(new_all, separators=(",", ":"))),
            new_current=" aria-current=page" if current == "new" else "")

    def simple(title, note, body):
        return f'<header class="pagehead"><h1>{e(title)}</h1><p>{e(note)}</p></header>{body}'

    # 메인: 고를 수 있는 날짜마다 큰 기사와 새 소식을 만들어 두고, 선택한 날짜만 보여준다.
    hero, news, skips = "", "", {}
    for d in days:
        off = "" if d == latest else " hidden"
        pool = [s for s in stories if is_new(s, d) and s["kind"] != "papers"] or [s for s in stories if d in s["issues"]][:6]
        pool.sort(key=lambda s: (s["kind"] != "news", not any(x["specific"] for x in s["links"])))
        lead = pick_lead(stories, d, picks) or (pool[0] if pool else None)
        if not lead:
            continue
        rest = [s for s in pool if s is not lead]
        for s in (lead, *rest):
            skips.setdefault(s["id"], []).append(d)
        hero += f'''<section class="lead" data-issue="{d}"{off}><div class="wrap">
<h1>{title_html(lead, f"category/{cat_page(lead)}#{lead['id']}")}</h1><div>
{points_html(lead)}
<p class="src">{e(lead["source"])}, {e(lead["date"])}</p></div>
{image_html(lead)}
{insight_html(lead)}
</div></section>'''
        body = feed(rest, "", d, anchor=False) if rest else '<p class="empty">추가 새 소식 없음</p>'
        news += f'<div data-issue="{d}"{off}>{body}</div>'
    blocks = ""
    for cid, n in menu:
        xs = [s for s in stories if in_cat(s, cid)]
        if xs:
            blocks += (f'<section data-block><div class="fold"><h2><button type="button" aria-expanded="false">{e(n)}</button></h2>'
                       f'<a href="category/{cid}.html" aria-label="{e(n)} 전체 보기">전체 보기</a></div>'
                       f'{feed(xs, "", latest, top=3, brief=True, period=True, skips=skips)}</section>')
    pages_main = f'''<div class="cols">
<section><h2>새 소식</h2>{news}</section>{blocks}</div>'''
    page("index.html", "통신·위성·반도체 뉴스", pages_main, hero=hero)

    # 카테고리
    for cid, n in menu:
        xs = [s for s in stories if in_cat(s, cid)]
        body = feed(xs, "../", latest, period=True)
        if cid == "market" and stocks:
            rows = "".join(
                f'<tr><th scope="row">{e(s["title"])}</th><td>{e(s["body"])}</td>'
                f'<td>{e(s["source"])}<br><time>{e(s["date"])}</time></td></tr>' for s in stocks)
            body = (f'<section data-issue="{stock_day}"{"" if stock_day == latest else " hidden"}><h2>주요 기업 소식</h2><p class="note">{kdate(stock_day)} 기준</p>'
                    f'<div class="scroll"><table><thead><tr><th>기업</th><th>내용</th><th>출처</th></tr></thead>'
                    f'<tbody>{rows}</tbody></table></div></section><section><h2>실적</h2>{body}</section>')
        note = f"기사 {count[cid]['day']}건"
        if cid in plan:
            note = f"예정 일정 {coming[cid]}건, {note}"
            body = (f'<section data-plan><h2>예정 일정</h2>{events_html(events)}</section>'
                    f'<section><h2>관련 기사</h2>{body}</section>')
        page(f"category/{cid}.html", n, simple(n, note, body)
             .replace("<p>", "<p data-total>", 1)
             .replace("</header>", f'<a data-showall hidden href="{cid}.html">전체 보기</a></header>', 1), cid)
    page("category/new.html", "NEW 기사",
         simple("NEW 기사", f"NEW 기사 {new_all[latest]}건", feed(stories, "../", latest, period=True, anchor=False))
         .replace("<p>", "<p data-total data-newonly>", 1), "new")
    page("category/events.html", "일정",
         simple("일정", "지난 일정은 자동 숨김", events_html(events)), "events")

    # 기업별
    for g in (*side[0], *side[1]):
        for c in g[1]:
            by.setdefault(c, [])  # 아직 기사가 없는 업체도 메뉴에서 열 수 있게 한다
    for c, xs in by.items():
        page(f"company/{slug(c)}.html", c, simple(c, f"기사 {len(xs)}건", feed(xs, "../", latest)), "company", company=c)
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
        page(f"issues/{d}.html", f"{kdate(d)}",
             simple(f"{kdate(d)}", f"기사 {len(xs)}건", body), "issues")
    page("issues/index.html", "지난 호",
         simple("지난 호", f"모두 {len(issues)}개 호", f'<ul class="issuelist">{lst}</ul>'), "issues")

    # 검색
    idx = [{"t": s["title"], "b": s["body"], "o": s["org"], "s": s["source"], "d": s["date"],
            "i": s.get("insight", ""), "c": s["companies"], "u": f'category/{cat_page(s)}#{s["id"]}'} for s in stories]
    data = json.dumps(idx, ensure_ascii=False).replace("<", "\\u003c")
    pages["assets/search-index.js"] = f"window.SEARCH_INDEX={data};\n"
    page("search.html", "검색", simple("검색", "제목·내용·기업·매체 검색",
         '<form role="search" class="search"><label for="q">검색어</label>'
         '<input id="q" type="search" autocomplete="off" placeholder="예: Skylo 6G"></form>'
         '<p id="count" role="status"></p><ul class="feed" id="results"></ul>'
         '<script src="assets/search-index.js"></script>'), "search")

    # 앱(PWA): 내용이 바뀌면 VERSION 이 바뀌어 저장본도 새로 받는다.
    page("offline.html", "연결 없음", simple("연결 없음", "저장되지 않은 화면. 인터넷 연결 후 재시도",
         '<p><a href="index.html">메인으로 이동</a></p>'))
    pages["manifest.webmanifest"] = (ROOT / "templates" / "manifest.webmanifest").read_text(encoding="utf-8")
    core = ["./"] + [p for p in pages if not p.startswith("issues/")]
    assets = sorted(f for f in (ROOT / "templates" / "assets").rglob("*") if f.is_file() and f.parent.name not in ("slides", "logos"))  # 요약 이미지와 로고는 볼 때 저장
    core += ["assets/" + f.relative_to(ROOT / "templates" / "assets").as_posix() + (f"?v={ver}" if f in looks else "") for f in assets]
    sw = (ROOT / "templates" / "sw.js").read_text(encoding="utf-8")
    seen = hashlib.md5((sw + "".join(pages.values())).encode() + b"".join(f.read_bytes() for f in assets))
    pages["sw.js"] = sw.replace("__CORE__", json.dumps(core)).replace("__VERSION__", seen.hexdigest()[:10])
    return pages


def find_leaks(pages, blocked):
    """제외한 칸의 문장이 결과물에 들어갔는지 확인한다."""
    blob = norm(html.unescape(" ".join(pages.values())))
    leaks = []
    for text in blocked:
        for s in P.sentences(text):
            if any(len(k) >= 15 and k in blob for k in (norm(s), norm(fdate(s)))):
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
    conf = load("categories.json")
    cats, order = conf["categories"], conf["menu_order"]
    curated = load("stories.json")
    bad = check_notes(curated, overrides["notes_ban"])
    if bad:
        print("중단: config/stories.json 을 고친 뒤 다시 실행하세요. 사이트를 바꾸지 않았습니다.")
        sys.exit("\n".join("  - " + b for b in bad))
    slides = S.entries()
    bad = check_slides(slides, curated, overrides["notes_ban"])
    if bad:
        sys.exit("중단: config/slides.json 확인 필요. 사이트를 바꾸지 않았습니다.\n" + "\n".join("  - " + b for b in bad))
    last = issues[-1]  # 주식 표는 가장 최근 뉴스레터 기준
    issues = with_added(issues, curated)
    stories, log = merge(issues, cats, load("companies.json"), overrides, curated)
    for s in stories:
        if s["id"] in slides:
            s["slide"] = S.file_name(s["id"], slides[s["id"]])
    picks = load("highlight.json")
    bad = check_picks(picks, stories, {i["date"] for i in issues})
    if bad:
        sys.exit("중단: config/highlight.json 확인 필요. 사이트를 바꾸지 않았습니다.\n" + "\n".join("  - " + b for b in bad))
    stocks = []
    for it in last["items"]:
        if it["kind"] == "stocks":
            if it["hold"]:
                log[last["date"]]["hold"].append((f"주식 뉴스 - {it['title']}", it["hold"]))
            else:
                stocks.append(it)
                log[last["date"]]["text"].append(("주식 뉴스", it["title"], it["body"]))
    for s in (*stories, *stocks):
        use_fdate(s)
    # 목록에 없는 카테고리는 뒤에 붙인다
    menu_cats = sorted(cats, key=lambda c: order.index(c["id"]) if c["id"] in order else len(order))
    pages = make_pages(issues, stories, merge_events(issues), menu_cats, stocks, last["date"],
                       side_groups(load("sidebar.json"), load("companies.json")), picks, gate_value(overrides))
    data = json.dumps([{k: v for k, v in s.items() if k not in ("hold", "labels")} for s in stories],
                      ensure_ascii=False, indent=1)

    leaks = find_leaks({**pages, "data": data}, [b for i in issues for b in i["blocked"]] + [overrides["site_password"]["password"]])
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
    print(report(issues[-1], log[issues[-1]["date"]]))
    print(f"완료: {len(issues)}개 호, 기사 {len(stories)}건, 페이지 {len(pages) - 1}개. 제외 문장 검사 통과.")


if __name__ == "__main__":
    main()
