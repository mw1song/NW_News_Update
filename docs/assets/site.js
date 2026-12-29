// 날짜와 일간·주간·월간: 숫자, 큰 기사, 기사 목록을 고른 날짜와 기간에 맞춘다.
// 기간은 계속 기억하고, 날짜는 창을 닫으면 최신 날짜로 돌아간다.
const read = (s, k) => { try { return window[s].getItem(k); } catch { return null; } };
const save = (s, k, v) => { try { window[s].setItem(k, v); } catch { /* 저장 불가 시 현재 화면에만 적용 */ } };
const all = (sel, root = document) => [...root.querySelectorAll(sel)];
const tabs = all("[data-period]"), dates = all("[data-date]");
const has = (text, v) => (text || "").split(" ").includes(v);
const kdate = (d) => { const [y, m, n] = d.split("-").map(Number); return `${y}년 ${m}월 ${n}일`; };
const press = (list, on) => list.forEach((b) => b.setAttribute("aria-pressed", b === on));
const update = () => {
  const tab = tabs.find((t) => t.dataset.period === read("localStorage", "period")) || tabs[0];
  const day = dates.find((b) => b.dataset.date === read("sessionStorage", "date")) || dates[0];
  show(tab, day);
};
let tabNow, dayNow;
const show = (tab, day) => {
  tabNow = tab; dayNow = day;
  press(tabs, tab); press(dates, day);
  const p = tab.dataset.period, ref = day.dataset.date;
  const from = new Date(Date.parse(ref) - (tab.dataset.days - 1) * 864e5).toISOString().slice(0, 10);
  document.getElementById("range").textContent = "집계 " + (from === ref ? kdate(ref) : `${kdate(from)} ~ ${kdate(ref)}`);
  all(".band a").forEach((a) => {
    const n = JSON.parse(a.dataset.counts)[ref][p];
    a.style.setProperty("--n", Math.max(n, 1));
    a.querySelector("b").textContent = n;
    const total = document.querySelector("[data-total]");
    if (total && a.hasAttribute("aria-current")) total.textContent = `기사 ${n}건`;
  });
  all("[data-issue]").forEach((el) => { el.hidden = el.dataset.issue !== ref; });
  all("[data-feed]").forEach((ul) => {
    let left = Number(ul.dataset.top) || Infinity, shown = 0;
    for (const li of ul.children) {
      const inside = li.dataset.d.split(" ").some((d) => from <= d && d <= ref);
      li.hidden = !(inside && !has(li.dataset.skip, ref) && left-- > 0);
      if (!li.hidden) shown++;
      li.querySelector(".new").hidden = !has(li.dataset.new, ref);
    }
    ul.nextElementSibling.hidden = shown > 0;
    const block = ul.closest("[data-block]");
    if (block) block.hidden = !shown;
  });
};
// 링크로 바로 찾아온 기사는 기간 밖이어도 보여준다.
const showTarget = () => {
  const li = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (li && li.hidden) { li.hidden = false; li.scrollIntoView(); }
};
tabs.forEach((t) => t.addEventListener("click", () => { save("localStorage", "period", t.dataset.period); show(t, dayNow); }));
dates.forEach((b) => b.addEventListener("click", () => { save("sessionStorage", "date", b.dataset.date); show(tabNow, b); }));
update();
showTarget();
addEventListener("hashchange", showTarget);

// D-day는 접속한 날(한국 시간) 기준으로 계산하고, 끝난 일정은 숨긴다.
const today = new Date(new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Seoul" }));
document.querySelectorAll(".events").forEach((list) => {
  let shown = 0;
  list.querySelectorAll("li").forEach((li) => {
    const days = (d) => Math.round((new Date(d) - today) / 864e5);
    const left = days(li.dataset.start);
    li.hidden = days(li.dataset.end) < 0;
    if (!li.hidden) shown++;
    li.querySelector(".dday").textContent = left > 0 ? `D-${left}` : left === 0 ? "오늘" : "진행 중";
  });
  list.nextElementSibling.hidden = shown > 0;
});

const q = document.getElementById("q");
if (q) {
  const results = document.getElementById("results");
  const count = document.getElementById("count");
  const el = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });
  const run = () => {
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    results.replaceChildren();
    count.textContent = "";
    if (!words.length) return;
    const hits = window.SEARCH_INDEX.filter((s) => {
      const text = [s.t, s.b, s.i, s.o, s.s, ...s.c].join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    });
    count.textContent = hits.length ? `검색 결과 ${hits.length}건` : "검색 결과 없음. 검색어를 줄여 재검색";
    for (const s of hits) {
      const li = el("li", ""), when = el("div", ""), box = el("div", ""), h = el("h3", ""), a = el("a", s.t);
      li.className = "story"; when.className = "when";
      a.href = s.u; h.append(a);
      const p = el("p", s.b); p.className = "body";
      when.append(el("time", s.d), el("span", s.s)); box.append(h, p); li.append(when, box); results.append(li);
    }
  };
  q.value = new URLSearchParams(location.search).get("q") || "";
  q.addEventListener("input", run);
  q.form.addEventListener("submit", (ev) => ev.preventDefault());
  run();
}
