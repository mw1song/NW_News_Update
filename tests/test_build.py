"""python -m unittest discover tests  (예시 문장은 모두 지어낸 것)"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build as B  # noqa: E402
import parse as P  # noqa: E402

P.configure({"drop": ["서둘러야"], "weak_source": ["소문"], "org_note": ["메모"]})

SECRET = "이 문장은 해설 칸에 있으므로 절대로 게시되면 안 됩니다."


def news(field="위성·NTN", title="가나사, 위성 발사", url="https://a.com/x/gana-launches-new-satellite-today",
         body="가나사가 위성을 발사했다.", heads=("분야", "기사 제목", "기술적 맥락", "시사점")):
    return (f"<h2>7. 분야별 뉴스</h2><table><thead><tr>{''.join(f'<th>{h}</th>' for h in heads)}</tr></thead>"
            f"<tr><td>{field}</td><td><strong>{title}</strong><span class='meta-line'>📅 2030-01-02 | 📰 매체 | ✍️ 편집부</span>"
            f"{body}<br><a href='{url}'>원문</a></td><td>{SECRET}</td><td>{SECRET}</td></tr></table>")


def issue(day, body):
    return P.parse(f"<title>뉴스 | 30-01-{day}</title><h2>1. Executive Summary</h2><p>{SECRET}</p>{body}")


def merged(*issues):
    cats = B.load("categories.json")["categories"]
    return B.merge(list(issues), cats, {}, {"hide": [], "allow": []})


class Tests(unittest.TestCase):
    def test_only_allowed_columns_are_published(self):
        i = issue("02", news())
        self.assertNotIn("절대로", str(i["items"]))
        self.assertIn(SECRET, i["blocked"])

    def test_opinion_sentence_removed(self):
        i = issue("02", news(body="가나사가 발사했다. 모두 서둘러야 한다."))
        self.assertEqual(i["items"][0]["body"], "가나사가 발사했다.")

    def test_renamed_column_skips_table(self):
        i = issue("02", news(heads=("분야", "헤드라인", "맥락", "의견")))
        self.assertEqual(i["items"], [])
        self.assertTrue(any("열을 찾지 못해" in w for w in i["warnings"]))

    def test_repeat_is_merged_with_history(self):
        s, _ = merged(issue("02", news()), issue("03", news(title="가나사 위성 발사 성공")))
        self.assertEqual([x["issues"] for x in s], [["2030-01-02", "2030-01-03"]])

    def test_listing_page_does_not_merge(self):
        u = "https://a.com/resources"
        s, _ = merged(issue("02", news(url=u)), issue("03", news(url=u, title="전혀 다른 반도체 공장 소식")))
        self.assertEqual(len(s), 2)

    def test_unknown_field_warns_but_is_kept(self):
        s, log = merged(issue("02", news(field="해운")))
        self.assertEqual(s[0]["category"], "etc")
        self.assertTrue(any("미분류" in w for w in log["2030-01-02"]["warnings"]))

    def test_bundled_row_links_to_each_story(self):
        def note(i, m):
            return {"id": i, "kind": "news", "category": "ran", "title": i, "date": "2030-01-02", "source": "매체",
                    "links": [], "match": [m], "points": ["가", "나", "다"], "insight": "라"}
        cats = B.load("categories.json")["categories"]
        row = news(title="가나사 발사 & 다라사 합병")
        s, _ = B.merge([issue("02", row)], cats, {}, {"hide": [], "allow": []}, [note("x", "가나사"), note("y", "다라사")])
        self.assertEqual({x["id"] for x in s}, {"x", "y"})

    def test_story_added_by_url(self):
        cats = B.load("categories.json")["categories"]
        n = {"id": "x", "kind": "news", "category": "ran", "title": "가나사", "date": "2030-01-03", "source": "매체",
             "links": [], "match": ["가나사"], "points": ["가", "나", "다"], "insight": "라", "by_url": True}
        issues = B.with_added([issue("02", ""), issue("04", news())], [n])
        self.assertEqual([i["date"] for i in issues], ["2030-01-02", "2030-01-03", "2030-01-04"])
        s, log = B.merge(issues, cats, {}, {"hide": [], "allow": []}, [n])
        self.assertEqual([x["issues"] for x in s], [["2030-01-03", "2030-01-04"]])
        self.assertTrue(B.is_new(s[0], "2030-01-03"))
        self.assertFalse(B.is_new(s[0], "2030-01-04"))
        pages = B.make_pages(issues[:2], s, [], cats, [], "2030-01-02")
        self.assertIn("가나사", pages["index.html"])
        self.assertTrue(B.report(issues[1], log["2030-01-03"]))
        self.assertTrue(B.check_notes([{**n, "date": "2030-01"}], ["금지어"]))

    def test_password_is_not_written_to_pages(self):
        gate = B.gate_value({"site_password": {"password": "시험용-암호", "salt": "00" * 16}})
        self.assertNotIn("시험용-암호", gate)
        self.assertEqual(len(gate.split(":")[2]), 64)
        with self.assertRaises(SystemExit):
            B.gate_value({})

    def test_title_opens_original(self):
        link = lambda u, ok: {"url": u, "label": "매체", "specific": ok}
        s = {"title": "제목", "links": [link("https://a.com/list", False), link("https://a.com/story", True)]}
        self.assertIn('href="https://a.com/story"', B.title_html(s))
        self.assertEqual(B.title_html({"title": "제목", "links": []}), "제목")
        self.assertIn('href="x.html"', B.title_html({"title": "제목", "links": []}, "x.html"))

    def test_home_list_opens_in_place(self):
        cats = B.load("categories.json")["categories"]
        s, _ = B.merge([issue("02", news())], cats, {}, {"hide": [], "allow": []})
        s[0]["labels"] = [("ran", "AI-RAN·6G")]  # make_pages 가 넣는 값
        li = B.story_html(s[0], "", "2030-01-02", brief=True, period=True)
        title, detail = li.split("</summary>")
        self.assertIn(s[0]["title"], title)
        self.assertIn("AI-RAN·6G", title)  # 분류는 제목 위 줄에 나온다
        self.assertIn("업계 시사점" if s[0].get("insight") else s[0]["body"], detail)
        self.assertNotIn(' id="', li)  # 같은 기사가 여러 분야에 나와도 id 가 겹치지 않는다

    def test_side_menu_sorted_by_revenue(self):
        conf = {"left": [{"name": "통신사", "companies": ["가"]}],
                "right": {"top": {"name": "장비사", "companies": ["마"]}, "name": "업체", "note": "매출순", "revenue": {"나": 1, "라": None, "다": 5}}}
        left, right = B.side_groups(conf, dict.fromkeys("가나다라마"))
        self.assertEqual([cs for _, cs, _ in right], [["마"], ["다", "나", "라"]])
        with self.assertRaises(ValueError):
            B.side_groups(conf, dict.fromkeys("가나다라마바"))
        issues = [issue("02", news())]
        s, _ = B.merge(issues, B.load("categories.json")["categories"], {}, {"hide": [], "allow": []})
        pages = B.make_pages(issues, s, [], B.load("categories.json")["categories"], [], "2030-01-02", (left, right))
        self.assertEqual(sum(p.startswith("company/") for p in pages), 6)

    def test_new_categories_follow_papers_and_count_events(self):
        cats = B.load("categories.json")["categories"]
        for field, want in (("파트너사 제품·기술", "products"), ("업계·파트너사 이벤트", "shows"), ("업체소개", "profiles")):
            s, _ = merged(issue("02", news(field=field)))
            self.assertEqual(s[0]["category"], want)
        events = [{"title": "지난 행사", "date": "", "start": "2030-01-01", "end": "2030-01-01"},
                  {"title": "다음 행사", "date": "", "start": "2030-01-05", "end": "2030-01-06"}]
        pages = B.make_pages([issue("02", news())], s, events, cats, [], "2030-01-02")
        band = B.re.findall(r"<span>([^<]*)</span><b>(\d+)</b></a><a class=\"newlink", pages["index.html"])
        self.assertEqual(band[-4:], [("Report &amp; White Paper", "0"), ("파트너사 제품·기술", "0"), ("업계·파트너사 이벤트", "1"), ("업체소개", "1")])
        self.assertIn("다음 행사", pages["category/shows.html"])

    def test_story_in_two_categories_is_counted_once_in_total(self):
        cats = B.load("categories.json")["categories"]
        s, _ = merged(issue("02", news(field="위성 신제품")))
        self.assertEqual((s[0]["category"], s[0]["also"]), ("satellite", ["products"]))
        pages = B.make_pages([issue("02", news())], s, [], cats, [], "2030-01-02")
        for cid in ("satellite", "products"):
            self.assertIn(f'id="{s[0]["id"]}"', pages[f"category/{cid}.html"])
        self.assertEqual(pages["issues/2030-01-02.html"].count('<li class="story"'), 1)
        self.assertIn("NEW 기사 1건", pages["category/new.html"])
        s[0]["also"] = ["오타"]
        with self.assertRaises(ValueError):
            B.make_pages([issue("02", news())], s, [], cats, [], "2030-01-02")

    def test_slide_summary_is_checked_and_linked(self):
        s = {p: ["요약 문구"] for p in B.S.PARTS}
        s |= {"title": "가", "original": "나", "meta": "다", "basis": "라", "figure": {"title": "마", "cells": [["1", "2", "3"]]}}
        self.assertTrue(any("이미지" in b for b in B.check_slides({"x": s}, [{"id": "x"}], ["금지어"])))
        self.assertTrue(any("비어" in b for b in B.check_slides({"x": {**s, "배경": []}}, [{"id": "x"}], ["금지어"])))
        self.assertTrue(any("표현" in b for b in B.check_slides({"x": {**s, "현황": ["금지어"]}}, [{"id": "x"}], ["금지어"])))
        self.assertNotEqual(B.S.file_name("x", s), B.S.file_name("x", {**s, "현황": ["다른 문구"]}))
        self.assertIn("../assets/slides/x.png", B.slide_html({"slide": "x.png", "title": "가"}, "../"))
        self.assertEqual(B.slide_html({"title": "가"}, ""), "")

    def test_dates_use_one_format(self):
        for a, b in (("2030-01-02", "2030/01/02"), ("2030-01-27 ~ 28", "2030/01/27 ~ 2030/01/28"), ("2030.01.30 ~ 02.03", "2030/01/30 ~ 2030/02/03"),
                     ("2030-01 업데이트", "2030/01 업데이트"), ("2030년 1월 2일 취임", "2030/01/02 취임"), ("2030년 7월까지", "2030/07까지"),
                     ("12월 30일 발표", "2029/12/30 발표"), ("1월 5일~1월 7일", "2030/01/05~2030/01/07"), ("arXiv 2609.15704, 2030년", "arXiv 2609.15704, 2030년")):
            self.assertEqual(B.fdate(a, "2030-01-03"), b)
        blocked = "2030년 1월 2일까지 내부에서만 볼 문장"
        self.assertTrue(B.find_leaks({"x": B.fdate(blocked)}, [blocked]))

    def test_timeline_bars(self):
        t = {"title": "일정", "from": 2030, "to": 2032, "rows": [
            {"label": "가", "start": "2030", "end": "2030"}, {"label": "나", "start": "", "end": "2031-12-31", "limit": True}]}
        h = B.timeline_html({"timeline": t}, "2031-01-01")
        self.assertIn("--t:0.5", h)
        self.assertIn('class="span" style="left:0.0%;width:50.00%"', h)
        self.assertIn('class="end" style="left:100.0%"', h)
        self.assertIn("2031/12/31까지", h)
        half = {**t, "rows": [{"label": "라", "start": "2030-01", "end": "2030-06", "when": "2030년 상반기"}]}
        self.assertIn("<span>2030년 상반기</span>", B.timeline_html({"timeline": half}, "2031-01-01"))
        t["rows"].append({"label": "다", "start": "2030", "end": "2031"})
        self.assertIn('class="span low"', B.timeline_html({"timeline": t}, "2031-01-01"))
        t["rows"].pop()
        n = {"id": "x", "title": "제목", "points": ["가", "나", "라"], "insight": "마", "date": "2030-01-01"}
        self.assertEqual(B.check_notes([{**n, "timeline": t}], ["금지어"]), [])
        t["rows"][0]["end"] = "2029"
        self.assertEqual(len(B.check_notes([{**n, "timeline": t}], ["금지어"])), 1)

    def test_lead_is_latest_light_reading(self):
        def s(i, day, url, source="Light Reading", specific=True):
            return {"id": i, "kind": "news", "day": day, "source": source, "links": [{"url": url, "specific": specific}]}
        u = "https://www.lightreading.com/5g/some-story-title-here"
        xs = [s("other", "2030-01-05", "https://a.com/x"), s("shared", "2030-01-03", u, "매체 / Light Reading"),
              s("new", "2030-01-03", u), s("old", "2030-01-02", u), s("section", "2030-01-04", "https://www.lightreading.com/wireless/6g", specific=False)]
        self.assertEqual(B.pick_lead(xs, "2030-01-05")["id"], "new")
        self.assertEqual(B.pick_lead(xs, "2030-01-02")["id"], "old")
        self.assertIsNone(B.pick_lead(xs, "2030-01-01"))
        picks = {"2030-01-05": "other"}  # 고른 날만 바뀌고 다른 날은 그대로
        self.assertEqual(B.pick_lead(xs, "2030-01-05", picks)["id"], "other")
        self.assertEqual(B.pick_lead(xs, "2030-01-03", picks)["id"], "new")

    def test_missing_photo_shows_company_logos(self):
        s = {"title": "제목", "companies": ["Nokia", "없는 업체"]}
        h = B.image_html(s, "../")
        self.assertIn('src="../assets/logos/nokia.svg" alt="Nokia"', h)
        self.assertIn("<b>없는 업체</b>", h)
        self.assertEqual(B.image_html({**s, "companies": []}), "")
        self.assertEqual(B.image_html({**s, "slide": "a.png"}), "")
        photo = B.image_html({**s, "image": {"url": "https://a.com/i", "page": "https://a.com", "credit": "가"}})
        self.assertIn("<template><img", photo)

    def test_wrong_highlight_is_reported(self):
        xs = [{"id": "a", "day": "2030-01-02"}]
        days = {"2030-01-01", "2030-01-02"}
        self.assertEqual(B.check_picks({"2030-01-02": "a"}, xs, days), [])
        for picks in ({"2030-01-09": "a"}, {"2030-01-02": "b"}, {"2030-01-01": "a"}):
            self.assertEqual(len(B.check_picks(picks, xs, days)), 1)

    def test_notes_are_checked(self):
        n = {"id": "x", "title": "제목", "points": ["하나", "둘"], "insight": "금지어 포함"}
        self.assertEqual(len(B.check_notes([n], ["금지어"])), 2)

    def test_full_sentences_are_rejected(self):
        n = {"id": "x", "title": "제목", "points": ["계약 체결", "공급을 시작했다.", "양산 예정"], "insight": "수요 확대 전망"}
        self.assertEqual(len(B.check_notes([n], ["금지어"])), 1)

    def test_leak_is_detected(self):
        self.assertTrue(B.find_leaks({"x": f"<p>{SECRET}</p>"}, [SECRET]))

    def test_periods_count_back_from_latest_issue(self):
        s = {"issues": ["2030-01-02", "2030-01-08"]}
        self.assertTrue(B.in_period(s, "2030-01-08", 1))
        self.assertFalse(B.in_period(s, "2030-01-15", 7))
        self.assertTrue(B.in_period(s, "2030-01-14", 7))
        self.assertTrue(B.in_period(s, "2030-01-31", 30))

    def test_missing_rules_stop_the_build(self):
        with self.assertRaises(ValueError):
            P.configure({"drop": []})

    def test_date_range(self):
        self.assertEqual(P.date_range("2027.01.17 ~ 20"), ("2027-01-17", "2027-01-20"))
        self.assertEqual(P.date_range("2026.12.30"), ("2026-12-30", "2026-12-30"))


if __name__ == "__main__":
    unittest.main()
