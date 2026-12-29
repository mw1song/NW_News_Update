// 일간·주간·월간: 분야별 숫자와 기사 목록을 같은 기간으로 맞춘다. 고른 기간은 다음 화면에도 이어진다.
const store = {
  get: () => { try { return localStorage.getItem("period"); } catch { return null; } },
  set: (v) => { try { localStorage.setItem("period", v); } catch { /* 저장 불가 시 현재 화면에만 적용 */ } },
};
const tabs = [...document.querySelectorAll("[data-period]")];
const setPeriod = (p) => {
  const tab = tabs.find((t) => t.dataset.period === p) || tabs[0];
  p = tab.dataset.period;
  tabs.forEach((t) => t.setAttribute("aria-pressed", t === tab));
  document.getElementById("range").textContent = p === "day" ? "" : `집계 ${tab.dataset.range}`;
  document.querySelectorAll(".band a").forEach((a) => {
    a.style.setProperty("--n", Math.max(a.dataset[p], 1));
    a.querySelector("b").textContent = a.dataset[p];
    const total = document.querySelector("[data-total]");
    if (total && a.hasAttribute("aria-current")) total.textContent = `기사 ${a.dataset[p]}건`;
  });
  document.querySelectorAll("[data-feed]").forEach((ul) => {
    let left = Number(ul.dataset.top) || Infinity, shown = 0;
    for (const li of ul.children) {
      li.hidden = !(li.dataset.p.split(" ").includes(p) && left-- > 0);
      if (!li.hidden) shown++;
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
tabs.forEach((t) => t.addEventListener("click", () => { store.set(t.dataset.period); setPeriod(t.dataset.period); }));
setPeriod(store.get());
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
