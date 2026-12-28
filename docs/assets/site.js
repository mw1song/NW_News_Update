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
      const text = [s.t, s.b, s.o, s.s, ...s.c].join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    });
    count.textContent = hits.length ? `${hits.length}건을 찾았습니다.` : "찾은 기사가 없습니다. 검색어를 줄여 보세요.";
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
