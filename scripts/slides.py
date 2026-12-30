"""config/slides.json 의 백서 요약을 1장짜리 이미지(1920x1080)로 만든다.

파일 이름에 내용의 해시가 들어가므로, 내용을 고치면 다시 만들어야 build.py 가 통과한다.
"""
import hashlib
import html
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "templates" / "assets" / "slides"
e = html.escape
TOP = ("배경", "연구동기", "접근방식", "현황")
END = ("핵심성과", "주요기여", "인사이트")
PARTS = TOP + ("핵심내용",) + END
BROWSERS = ("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
            "C:/Program Files/Google/Chrome/Application/chrome.exe")

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1920px;height:1080px;overflow:hidden;background:#f3f7fd;color:#14213d;font-family:"Noto Sans KR","Malgun Gothic",sans-serif;
 display:grid;grid-template-rows:auto auto auto 1fr auto;word-break:keep-all;letter-spacing:-.01em}
header{background:#0a1d44;color:#fff;padding:26px 60px 24px}
h1{font-size:47px;line-height:1.25;letter-spacing:-.03em}
header p{color:#9cc1f7;font-size:22px;line-height:1.45;margin-top:6px}
section.row{display:grid;gap:36px;padding:22px 60px 16px;align-content:center}
.top{grid-template-columns:repeat(4,1fr)}
h2{font-size:27px;color:#0a1d44;border-bottom:4px solid #0a1d44;padding-bottom:7px;margin-bottom:12px}
li{list-style:none;position:relative;padding-left:20px;font-size:22px;line-height:1.42;margin-bottom:7px}
li::before{content:"";position:absolute;left:2px;top:.58em;width:8px;height:8px;background:#1a62d6;border-radius:1px}
.core{background:#dfe9fa;grid-template-columns:610px 1fr;align-items:center;gap:52px}
.core li{font-size:24px}
.fig h3{font-size:21px;color:#38507c;margin-bottom:10px}
.cells{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px}
.cells div{background:#1c4587;color:#fff;padding:18px 20px 16px;min-height:168px}
.cells div:nth-child(even){background:#28569f}
.cells b{display:block;font-size:37px;line-height:1.2;letter-spacing:-.03em;white-space:nowrap}
.cells strong{display:block;font-size:23px;margin:10px 0 4px}
.cells span{display:block;font-size:19px;line-height:1.4;color:#cfe0fa}
.end{grid-template-columns:1fr 1fr 1.12fr}
.ins{background:#0a1d44;color:#fff;border-radius:8px;padding:16px 26px 10px}
.ins h2{color:#fff;border-color:#9cc1f7}.ins li::before{background:#9cc1f7}
footer{display:flex;justify-content:space-between;gap:40px;color:#52668c;font-size:18px;padding:0 60px 18px}
"""


def entries():
    data = json.loads((ROOT / "config" / "slides.json").read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def page(s):
    def part(name, cls=""):
        return (f'<div class="{cls}"><h2>{name}</h2><ul>' + "".join(f"<li>{e(t)}</li>" for t in s[name]) + "</ul></div>")
    cells = "".join(f"<div><b>{e(a)}</b><strong>{e(b)}</strong><span>{e(c)}</span></div>" for a, b, c in s["figure"]["cells"])
    return (f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>slide</title><style>{CSS}</style><body>'
            f'<header><h1>{e(s["title"])}</h1><p>{e(s["original"])}<br>{e(s["meta"])}</p></header>'
            f'<section class="row top">{"".join(part(n) for n in TOP)}</section>'
            f'<section class="row core">{part("핵심내용")}<div class="fig"><h3>{e(s["figure"]["title"])}</h3>'
            f'<div class="cells">{cells}</div></div></section>'
            f'<section class="row end">{part(END[0])}{part(END[1])}{part(END[2], "ins")}</section>'
            f'<footer><span>검토 범위: {e(s["basis"])}</span><span>인사이트는 Global Telco Industry &amp; Partner Radar의 해석</span></footer>'
            "<script>if(document.querySelector('footer').getBoundingClientRect().bottom>1081"
            "||[...document.querySelectorAll('.cells b')].some(b=>b.scrollWidth>b.clientWidth))document.title='OVERFLOW'</script></body></html>")


def file_name(sid, s):
    return f"{sid}-{hashlib.md5(page(s).encode()).hexdigest()[:8]}.png"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    browser = next((b for b in BROWSERS if Path(b).exists()), None)
    if not browser:
        sys.exit("Edge 또는 Chrome 을 찾지 못했습니다.")
    OUT.mkdir(parents=True, exist_ok=True)
    keep = set()
    for sid, s in entries().items():
        name = file_name(sid, s)
        keep.add(name)
        if (OUT / name).exists():
            print("그대로", name)
            continue
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            src, png = Path(tmp) / "slide.html", Path(tmp) / "slide.png"
            src.write_text(page(s), encoding="utf-8")
            cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={tmp}/profile", "--window-size=1920,1080"]
            dom = subprocess.run([*cmd, "--dump-dom", src.as_uri()], check=True, timeout=60, capture_output=True).stdout
            if b"<title>OVERFLOW" in dom or b"<title>slide" not in dom:
                sys.exit(f"{sid}: 내용이 1장을 넘칩니다. 문구를 줄이세요.")
            subprocess.run([*cmd, f"--screenshot={png}", src.as_uri()], check=True, timeout=60, capture_output=True)
            shutil.copy(png, OUT / name)
        print("만듦", name)
    for f in OUT.glob("*.png"):
        if f.name not in keep:
            f.unlink()
            print("지움", f.name)


if __name__ == "__main__":
    main()
