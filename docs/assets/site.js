// 앱으로 설치·오프라인 보기. 파일로 직접 열었을 때는 쓰지 않는다.
const siteRoot = new URL("../", document.currentScript.src);
if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
  navigator.serviceWorker.register(new URL("sw.js", siteRoot), { updateViaCache: "none" }).catch(() => {});
}
// 앱을 30분 넘게 내려뒀다가 다시 열면 새 소식을 불러온다.
let leftAt = 0;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) leftAt = Date.now();
  else if (leftAt && navigator.onLine && Date.now() - leftAt > 18e5) location.reload();
});

// 날짜와 일간·주간·월간: 숫자, 큰 기사, 기사 목록을 고른 날짜와 기간에 맞춘다.
// 기간은 계속 기억하고, 날짜는 창을 닫으면 최신 날짜로 돌아간다.
const read = (s, k) => { try { return window[s].getItem(k); } catch { return null; } };
const save = (s, k, v) => { try { window[s].setItem(k, v); } catch { /* 저장 불가 시 현재 화면에만 적용 */ } };
const all = (sel, root = document) => [...root.querySelectorAll(sel)];
const q = document.getElementById("q");
const tabs = all("[data-period]"), dates = all("[data-date]");
const has = (text, v) => (text || "").split(" ").includes(v);
const kdate = (d) => d.replaceAll("-", "/");
const today = new Date(new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Seoul" }));
// 예정 일정을 함께 세는 분류: 아직 끝나지 않은 일정 수
const coming = (cell) => (cell?.dataset.ends || "").split(" ").filter((d) => d && new Date(d) >= today).length;
const press = (list, on) => list.forEach((b) => b.setAttribute("aria-pressed", b === on));
const update = () => {
  const tab = tabs.find((t) => t.dataset.period === read("localStorage", "period")) || tabs[0];
  const day = dates.find((b) => b.dataset.date === read("sessionStorage", "date")) || dates[0];
  show(tab, day);
};
// 분야별 목록: 중제목을 누르면 보이는 기사를 모두 펼치고, 모두 펼쳐져 있으면 접는다.
const folds = (block) => all("li:not([hidden]) > details", block);
const syncFold = (block) => block.querySelector(".fold button").setAttribute("aria-expanded", folds(block).every((d) => d.open));
all("[data-block]").forEach((block) => {
  block.querySelector(".fold button").addEventListener("click", () => {
    const list = folds(block), open = !list.every((d) => d.open);
    list.forEach((d) => { d.open = open; });
    syncFold(block);
  });
  block.addEventListener("toggle", () => syncFold(block), true);
});
let tabNow, dayNow;
// NEW만 보기: 분야 화면에 ?new=1 이 붙었거나 NEW 기사 화면일 때
const total = document.querySelector("[data-total]");
const newOnly = !!total && ("newonly" in total.dataset || new URLSearchParams(location.search).has("new"));
const showAll = document.querySelector("[data-showall]");
if (showAll) showAll.hidden = !newOnly;
if (newOnly) document.querySelector(".band .cell:has([aria-current]) .newlink")?.setAttribute("aria-current", "true");
const show = (tab, day) => {
  tabNow = tab; dayNow = day;
  press(tabs, tab); press(dates, day);
  const p = tab.dataset.period, ref = day.dataset.date;
  const from = new Date(Date.parse(ref) - (tab.dataset.days - 1) * 864e5).toISOString().slice(0, 10);
  document.getElementById("range").textContent = "집계 " + (from === ref ? kdate(ref) : `${kdate(from)} ~ ${kdate(ref)}`);
  all(".band .cell").forEach((cell) => {
    const n = JSON.parse(cell.dataset.counts)[ref], link = cell.querySelector(".newlink");
    cell.querySelector("b").textContent = n[p] + coming(cell);
    link.querySelector("i").textContent = n.new;
    link.hidden = !n.new;
  });
  const newAll = document.querySelector(".newall");
  newAll.querySelector("b").textContent = JSON.parse(newAll.dataset.counts)[ref];
  all("[data-issue]").forEach((el) => { el.hidden = newOnly || el.dataset.issue !== ref; });
  all("[data-plan]").forEach((el) => { el.hidden = newOnly; });
  let sum = 0;
  all("[data-feed]").forEach((ul) => {
    let left = Number(ul.dataset.top) || Infinity, shown = 0;
    for (const li of ul.children) {
      const inside = li.dataset.d.split(" ").some((d) => from <= d && d <= ref);
      const fresh = has(li.dataset.new, ref);
      li.hidden = !((newOnly ? fresh : inside) && !has(li.dataset.skip, ref) && left-- > 0);
      if (!li.hidden) shown++;
      li.querySelector(".new").hidden = !fresh;
    }
    ul.nextElementSibling.hidden = shown > 0;
    ul.nextElementSibling.textContent = newOnly ? "선택한 날짜의 NEW 기사 없음" : "해당 기간 기사 없음";
    sum += shown;
    const block = ul.closest("[data-block]");
    if (block) { block.hidden = !shown; syncFold(block); }
  });
  const here = document.querySelector(".band .cell[data-ends]:has([aria-current])");
  if (total) total.textContent = (here && !newOnly ? `예정 일정 ${coming(here)}건, ` : "") + `${newOnly ? "NEW 기사" : "기사"} ${sum}건`;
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

// 좁은 화면: 업체 메뉴를 눌러 펼친다.
const groups = all(".grp");
groups.forEach((grp) => grp.querySelector("button").addEventListener("click", () => {
  const open = !grp.classList.contains("open");
  groups.forEach((x) => {
    x.classList.toggle("open", x === grp && open);
    x.querySelector("button").setAttribute("aria-expanded", x === grp && open);
  });
}));

// 일정 바: 오늘 위치를 접속한 날에 맞춘다.
all(".gantt").forEach((g) => {
  const lo = Date.parse(g.dataset.lo), hi = Date.parse(g.dataset.hi);
  g.style.setProperty("--t", Math.min(Math.max((today - lo) / (hi - lo), 0), 1));
});

// 백서 1장 요약: 누르면 화면에 맞춰 크게 띄우고, 이미지를 다시 누르면 원래 크기로 본다.
const viewer = document.createElement("dialog");
viewer.className = "viewer";
viewer.setAttribute("aria-label", "1장 요약 확대 보기");
viewer.innerHTML = '<button type="button">닫기</button><img alt="">';
const big = viewer.querySelector("img");
viewer.addEventListener("click", (ev) => {
  if (ev.target !== big) return viewer.close();
  const box = big.getBoundingClientRect(), x = (ev.clientX - box.left) / box.width, y = (ev.clientY - box.top) / box.height;
  if (viewer.classList.toggle("full")) viewer.scrollTo(x * big.offsetWidth - innerWidth / 2, y * big.offsetHeight - innerHeight / 2);
});
viewer.addEventListener("close", () => viewer.classList.remove("full"));
document.addEventListener("click", (ev) => {
  const a = ev.target.closest(".slide");
  if (!a || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
  ev.preventDefault();
  if (!viewer.isConnected) document.body.append(viewer);
  big.src = a.href;
  big.alt = a.querySelector("img").alt;
  viewer.showModal();
});

// 비밀번호: 저장된 값과 맞으면 연다. 창을 닫기 전까지 다시 묻지 않는다.
const root = document.documentElement;
if (root.classList.contains("locked")) {
  const form = document.querySelector(".gate"), pw = form.querySelector("input"), btn = form.querySelector("button");
  const msg = document.getElementById("gatemsg"), [salt, rounds, want] = root.dataset.gate.split(":");
  const bytes = (hex) => new Uint8Array(hex.match(/../g).map((x) => parseInt(x, 16)));
  const derive = async (text) => {
    const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(text), "PBKDF2", false, ["deriveBits"]);
    const out = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: bytes(salt), iterations: Number(rounds) }, key, 256);
    return [...new Uint8Array(out)].map((b) => b.toString(16).padStart(2, "0")).join("");
  };
  pw.focus();
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    btn.disabled = true;
    msg.textContent = "";
    try {
      if (await derive(pw.value.normalize("NFC")) === want) {
        save("sessionStorage", "gate", root.dataset.gate);
        root.classList.remove("locked");
        pw.value = "";
        if (location.hash) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();
        q?.focus();
      } else {
        msg.textContent = "비밀번호 불일치. 다시 입력";
        pw.select();
      }
    } catch {
      msg.textContent = "이 브라우저에서 확인 불가. https 주소로 접속";
    }
    btn.disabled = false;
  });
}

// D-day는 접속한 날(한국 시간) 기준으로 계산하고, 끝난 일정은 숨긴다.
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
