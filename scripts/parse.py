"""뉴스레터 HTML에서 공개할 사실 정보만 추출한다.

표의 칸은 열 제목이 허용 목록에 있을 때만 읽는다. 그 밖의 칸과 섹션은
게시 데이터에 넣지 않고, 누출 검사용(blocked)으로만 돌려준다.
"""
import re
from html.parser import HTMLParser

VOID = {"br", "meta", "link", "img", "hr", "input"}


class Node:
    def __init__(self, tag, attrs=None):
        self.tag, self.attrs, self.children = tag, dict(attrs or {}), []

    def find_all(self, *tags):
        for c in self.children:
            if isinstance(c, Node):
                if c.tag in tags:
                    yield c
                yield from c.find_all(*tags)

    def has_class(self, name):
        return name in (self.attrs.get("class") or "").split()

    def text(self, skip=lambda n: False):
        out = []
        for c in self.children:
            if isinstance(c, str):
                out.append(c)
            elif c.tag == "br":
                out.append(" ")
            elif not skip(c):
                out.append(c.text(skip))
        return "".join(out)


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs)
        self.stack[-1].children.append(n)
        if tag not in VOID:
            self.stack.append(n)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def clean(s):
    return re.sub(r"\s+", " ", s).strip()


# 제외 규칙은 공개하지 않는 config/private.json 에서 읽는다.
OPINION = WEAK_SOURCE = ORG_NOTE = None


def configure(cfg):
    global OPINION, WEAK_SOURCE, ORG_NOTE
    for key in ("drop", "weak_source", "org_note"):
        if not cfg.get(key):
            raise ValueError(f"private.json 에 {key} 목록이 없습니다.")
    OPINION = re.compile("|".join(cfg["drop"]))
    WEAK_SOURCE = re.compile("|".join(cfg["weak_source"]))
    ORG_NOTE = re.compile(r"\([^)]*(?:" + "|".join(cfg["org_note"]) + r")[^)]*\)")


SECTIONS = [  # (종류, 제목 키워드) - 번호는 호마다 바뀌므로 쓰지 않는다
    ("people", ("임원", "인사")),
    ("news", ("분야별",)),
    ("earnings", ("실적발표",)),
    ("papers", ("백서",)),
    ("events", ("이벤트",)),
    ("stocks", ("주식 뉴스",)),
]
IGNORED = ("Executive Summary", "체크 포인트", "점검 현황")

# 종류별 허용 열: 필드 -> 열 제목에 들어 있어야 하는 말
COLUMNS = {
    "people": {"org": "기업", "main": "변동 내용"},
    "news": {"field": "분야", "main": "기사 제목"},
    "earnings": {"org": "기업", "label": "구분", "body": "핵심 수치"},
    "papers": {"org": "발행 기관", "title": "보고서", "body": "핵심 내용", "links": "다운로드"},
    "events": {"date": "일정", "title": "이벤트명"},
    "stocks": {"org": "기업", "meta": "발표일", "body": "핵심 동향"},
}


def is_badge(n):
    return any(c.startswith("badge") for c in (n.attrs.get("class") or "").split())


def sentences(text):
    return [s for s in re.split(r"(?<=[^\d\s]\.)\s+", text) if s]


def facts_only(text, by_clause=False):
    """(게시할 글, 보류한 문장들). 주식 뉴스는 한 문장이 길어 쉼표 단위로 나눈다."""
    keep, held = [], []
    for s in re.split(r",\s+", text) if by_clause else sentences(text):
        (held if OPINION.search(s) else keep).append(s)
    return (", " if by_clause else " ").join(keep), held


def specific_url(url):
    """개별 기사 주소면 True. 매체 첫 화면·목록 주소면 False."""
    path = re.sub(r"^https?://[^/]+", "", url).split("?")[0].strip("/")
    last = path.split("/")[-1]
    return bool(re.search(r"\d{4}", path) or last.count("-") >= 3
                or last.lower().endswith(".pdf"))


def links_of(cell):
    out = []
    for a in cell.find_all("a"):
        url = (a.attrs.get("href") or "").strip()
        if not re.match(r"https?://", url):
            continue
        ok = specific_url(url)
        label = clean(a.text())
        label = re.sub(r"\s*(공식 발표|원문 보기|보기|원문|섹션|PDF 다운로드|리소스·PDF 다운로드)\s*", " ", label)
        label = clean(re.sub(r"\(([^)]*)\)", r" \1", label)) or "원문"
        out.append({"url": url, "label": label, "specific": ok})
    return out


def parse_meta(cell):
    """📅 날짜 | 📰 매체 | ✍️ 기자"""
    for s in cell.find_all("span"):
        if s.has_class("meta-line"):
            parts = [clean(re.sub(r"^[^\w가-힣]+", "", p.strip())) for p in s.text().split("|")]
            parts += [""] * (3 - len(parts))
            return {"date": parts[0], "source": parts[1], "author": parts[2]}
    return {"date": "", "source": "", "author": ""}


def is_meta(n):
    return n.has_class("meta-line")


def main_cell(cell):
    title_node = next((s for s in cell.find_all("strong")), None)
    title = clean(title_node.text()) if title_node else ""
    body = cell.text(lambda n: n is title_node or n.tag == "a" or is_meta(n) or is_badge(n))
    body = re.sub(r"(\s*·\s*)+$", "", clean(body))
    return title, body


def org_name(cell):
    s = clean(cell.text(lambda n: is_badge(n) or is_meta(n)))
    return clean(ORG_NOTE.sub("", s))


def iso_start(text):
    m = re.search(r"(\d{4})[-.](\d{1,2})(?:[-.](\d{1,2}))?", text)
    return "" if not m else "-".join(
        [m[1], m[2].zfill(2)] + ([m[3].zfill(2)] if m[3] else []))


def date_range(text):
    """'2027.01.17 ~ 20' -> (시작, 끝)"""
    start = iso_start(text)
    m = re.search(r"~\s*(?:(\d{1,2})[-.])?(\d{1,2})(?!\d)", text)
    if not (start and m):
        return start, start
    y, mo = start.split("-")[:2]
    return start, f"{y}-{(m[1] or mo).zfill(2)}-{m[2].zfill(2)}"


def issue_date(tree):
    for t in tree.find_all("title", "h1"):
        m = re.search(r"(\d{2})-(\d{2})-(\d{2})", t.text())
        if m:
            return f"20{m[1]}-{m[2]}-{m[3]}"
    return None


def parse(html):
    t = Tree()
    t.feed(html)
    date = issue_date(t.root)
    if not date:
        raise ValueError("제목에서 발행일(YY-MM-DD)을 찾지 못했습니다.")
    items, blocked, warnings, held = [], [], [], []
    kind, seen, status_table = None, set(), False

    for node in t.root.find_all("h2", "table", "p", "li", "h4"):
        if node.tag == "h2":
            head = clean(node.text())
            status_table = "점검 현황" in head
            kind = None
            if not any(k in head for k in IGNORED):
                kind = next((k for k, ws in SECTIONS if any(w in head for w in ws)), None)
                if not kind:
                    warnings.append(f"모르는 섹션이라 건너뜀: {head}")
            seen.add(kind)
            continue
        if status_table:
            continue  # 게시하지 않는다. 회사명·수치가 기사와 같아 누출 대조에서는 뺀다.
        if node.tag != "table" or not kind:
            blocked.append(clean(node.text(lambda n: n.tag == "table")))
            if node.tag == "table":
                blocked += [clean(c.text()) for c in node.find_all("td")]
            continue

        heads = [clean(h.text()) for h in node.find_all("th")]
        idx = {f: next((i for i, h in enumerate(heads) if w in h), None)
               for f, w in COLUMNS[kind].items()}
        missing = [COLUMNS[kind][f] for f, i in idx.items() if i is None]
        rows = [[c for c in r.children if isinstance(c, Node) and c.tag == "td"]
                for r in node.find_all("tr")]
        rows = [r for r in rows if r]
        if missing:
            warnings.append(f"[{kind}] 표에서 열을 찾지 못해 건너뜀: {', '.join(missing)}")
            blocked += [clean(c.text()) for r in rows for c in r]
            continue
        for r in rows:
            if len(r) != len(heads):
                warnings.append(f"[{kind}] 칸 수가 맞지 않는 행을 건너뜀: {clean(r[0].text())}")
                blocked += [clean(c.text()) for c in r]
                continue
            blocked += [clean(c.text()) for i, c in enumerate(r) if i not in idx.values()]
            cell = {f: r[i] for f, i in idx.items()}
            it = build_item(kind, cell)
            it["marked_new"] = any(s.has_class("badge-new") for c in cell.values() for s in c.find_all("span"))
            it["body"], cut = facts_only(it["body"], kind == "stocks")
            for s in cut:
                held.append((it["title"], s))
                blocked.append(s)
            it["hold"] = ""
            if OPINION.search(it["title"]):
                it["hold"] = "제목에 해설 표현"
            elif WEAK_SOURCE.search(it["source"]):
                it["hold"] = "출처 불분명: " + it["source"]
            elif kind == "stocks" and not it["body"]:
                it["hold"] = "사실 문장이 남지 않음"
            if not it["title"]:
                warnings.append(f"[{kind}] 제목 없는 행을 건너뜀")
                continue
            items.append(it)

    for k, _ in SECTIONS:
        if k not in seen:
            warnings.append(f"섹션을 찾지 못함: {k}")
    return {"date": date, "items": items, "blocked": blocked,
            "warnings": warnings, "held": held}


def build_item(kind, c):
    it = {"kind": kind, "title": "", "body": "", "org": "", "field": "",
          "date": "", "source": "", "author": "", "links": []}
    if "org" in c:
        it["org"] = org_name(c["org"])
    if "main" in c:
        it["title"], it["body"] = main_cell(c["main"])
        it.update(parse_meta(c["main"]))
        it["links"] = links_of(c["main"])
    if kind == "news":
        it["field"] = clean(c["field"].text(is_badge))
    elif kind == "earnings":
        label = clean(c["label"].text(lambda n: is_meta(n) or is_badge(n)))
        label = re.sub(r"\s*(후속 분석|점검)$", "", label)
        it["title"] = f"{it['org']}: {label}"
        it.update(parse_meta(c["label"]))
        it["body"] = clean(c["body"].text())
    elif kind == "papers":
        it["title"] = clean(c["title"].text(is_badge))
        it["body"] = clean(c["body"].text())
        m = parse_meta(c["org"])
        it["date"], it["source"], it["author"] = m["date"], it["org"], m["source"]
        it["links"] = links_of(c["links"])
    elif kind == "events":
        it["title"] = clean(c["title"].text())
        raw = re.sub(r"\([^)]*\)", "", clean(c["date"].text()))
        it["date"] = clean(raw)
        it["start"], it["end"] = date_range(raw)
    elif kind == "stocks":
        it["title"] = it["org"]
        parts = clean(c["meta"].text()).split(" · ") + ["", ""]
        it["date"], it["source"], it["author"] = parts[:3]
        it["body"] = clean(c["body"].text())
    if not re.sub(r"편집부|보도자료|[·\s]", "", it["author"]):
        it["author"] = ""
    it["day"] = iso_start(it["date"])
    return it
