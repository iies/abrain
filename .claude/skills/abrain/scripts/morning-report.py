#!/usr/bin/env python3
"""모닝 브리핑 데이터(JSON)를 읽기 좋은 보고서 HTML로 만든다.

    python3 morning-report.py DATA.json OUT.html               # Claude 아티팩트용 (본문 조각)
    python3 morning-report.py DATA.json OUT.html --standalone  # 브라우저에서 바로 여는 완전한 HTML (Codex)

디자인은 이 파일에 고정되어 있다. 에이전트는 JSON만 쓴다. 모든 글자는 여기서 이스케이프하고,
링크는 http(s)만 건다. 메일·메시지에서 온 글이 그대로 HTML이 되지 않게 하기 위해서다.

글의 역할은 네 가지 모양으로만 구분한다 (모든 절 공통, rich()가 처리한다):
  주제 = 굵게 (머리말, 제목, "준비"·"할 일" 같은 꼬리표)
  일반 안내 = 본문색
  남의 말 인용 = 회색. 문장 안에서는 큰따옴표 "…"로 감싼 부분, 답할 것의 quote는 전체.
  사람·회사 이름 = 굵게 + 연보라 바탕. 위키 사람 페이지(type: person)의 파일명에 있는 한글 실명·영문명과 데이터의 names.
작은 회색 글씨는 날짜·출처·참석자·링크 같은 부가 정보에만 쓴다.

DATA.json (없는 키는 그 절을 "없음"으로 그린다):

{
  "date": "2026-11-12", "weekday": "목",
  "window": "2026-11-11 00:00 ~ 14:35",
  "summary": "한두 문장 요약",
  "names": ["카카오게임즈", "윤종근"],   # 이 보고서에 나오는 회사 이름과, 위키에 사람 페이지가 없는 사람 이름. 위키에 있는 사람은 넣지 않아도 된다.
  "weather": weather.sh --json 의 출력 그대로 | {"error": "가져오지 못함 — 이유"},
  "focus":   [{"tag": "답할 것|약속|확인|정리|기한", "title": "", "detail": "", "source": "Slack #채널", "url": ""}],
  "schedule": [{"time": "10:00–11:00", "title": "", "people": "", "prep": "", "url": ""}],
  "schedule_note": "겹침·미응답 초대·내일 일정 수 등 한 줄",
  "reply":   [{"source": "", "from": "", "when": "11-11 19:03", "quote": "", "ask": "", "url": ""}],
  "fyi":     [{"source": "프로젝트 · 주제 (굵은 머리말이 된다)", "text": "", "url": ""}],
  "promised": [{"text": "머리말 — 본문", "meta": "", "url": "", "page": ""}],   # promised·waiting·carried·resolved, wiki의 items 공통:
                                                              # text의 첫 " — " 앞이 굵은 머리말이 된다. "title"을 따로 주면 그것이 머리말이다.
                                                              # url이 없는 출처(회의 발언 등)는 page(위키 페이지 이름)나 pages로 확인할 곳을 준다.
                                                              # promised·waiting·carried에서 같은 url이 두 묶음에 나오거나 url·page가 모두 없는 행은 경고로 알린다 (check()).
  "waiting":  [{"text": "", "meta": "", "url": ""}],
  "carried":  [{"text": "", "meta": "3일째", "url": ""}],
  "resolved": [{"text": "", "meta": "", "url": ""}],
  "wiki":    [{"label": "기한이 지난 할 일", "count": 2,
               "text": "무엇이 어떤 상태이고 왜 봐야 하는지 한두 문장",
               "items": [{"text": "항목 하나를 풀어 쓴 문장", "page": "위키 페이지 이름", "url": "원문 링크"}],
               "page": "", "pages": [], "url": "", "links": [{"label": "", "url": ""}],
               "action": "사용자가 하면 되는 일 한 문장"}],
  "wiki_ok": "문제가 없는 점검 항목을 한 줄로 (예: 오늘·7일 내 기한 0건, pending 결정 0건)",
  "status":  [{"source": "Slack", "state": "완료|연결 없음|실패|잘림", "read": "49", "shown": "12", "note": ""}],
  "suggestions": [{"kind": "넣기|답하기|설정", "title": "사용자에게 묻는 것 한 문장",
                   "why": "하면 무엇이 좋아지는지",
                   "items": [{"text": "물을 것이 여럿일 때 하나씩", "url": ""}],
                   "say": "새 대화에 이것만 붙여넣어도 통하는 말. 답이 필요한 자리는 ___ 로 비워 둔다",
                   "say_note": "빈칸을 어떻게 채우는지", "how": "말로 할 수 없는 일(커넥터 연결 등)의 방법",
                   "links": [{"label": "", "url": ""}]}],
  "written": "위키에 쓴 것 한 줄 (보기만이면 '쓰지 않음 (보기만)')"
}
"""
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

WIKI = Path(__file__).resolve().parents[4] / "wiki"

TAG_CLASS = {"답할 것": "reply", "약속": "promise", "기한": "due", "확인": "check", "정리": "tidy"}
STATE_CLASS = {"완료": "ok", "연결 없음": "off", "실패": "bad", "잘림": "warn"}


def e(v):
    return html.escape(str(v if v is not None else ""), quote=True)


NAME_RE = None  # render()가 위키와 데이터에서 모은 이름으로 채운다
QUOTE_RE = re.compile(r'"[^"\n]{1,800}"|“[^”\n]{1,800}”')
HANGUL = "가-힣"
ASCII_L, ASCII_R = r"(?<![A-Za-z0-9_\-#/.@])", r"(?![A-Za-z0-9_\-])"   # 채널 이름(#kg-aiz), 주소, 회의실 이름(AIZ-7층) 속 글자는 이름으로 보지 않는다
PARTICLE = r"(?=(?:에게|한테|님|씨|[은는이가을를와과의도께][\s,.)]))"


def collect_names(extra):
    """굵게+연보라로 표시할 사람·회사 이름. 별칭(aliases)은 '제시', '페이'처럼 보통 낱말과 겹쳐 쓰지 않는다."""
    names = {str(n).strip() for n in extra or []}
    if WIKI.is_dir():
        for page in WIKI.rglob("*.md"):
            try:
                with page.open(encoding="utf-8") as f:
                    head = f.read(400)
            except OSError:
                continue
            if not re.search(r"^type:\s*person\s*$", head, re.M):
                continue
            stem = re.sub(r"\s*\(.*?\)\s*$", "", page.stem).strip()   # '김지훈 Alex (카카오게임즈)' → '김지훈 Alex'
            names.add(stem)
            m = re.match(rf"^([{HANGUL}]{{2,5}})\s+(.+)$", stem)
            if m:
                names.update(m.groups())
    return {n for n in names if len(n) >= 2}


def name_pattern(names):
    parts = []
    for n in sorted(names, key=len, reverse=True):   # 긴 이름 먼저: '박우람 Dennis'가 '박우람'보다 앞선다
        left = f"(?<![{HANGUL}])" if re.match(f"[{HANGUL}]", n[0]) else ASCII_L
        if not re.match(f"[{HANGUL}]", n[-1]):
            right = ASCII_R
        elif len(n) <= 2:   # 두 글자 한글 이름은 다른 낱말의 앞부분일 수 있어 뒤가 끊기거나 조사일 때만
            right = f"(?:(?![{HANGUL}])|{PARTICLE})"
        else:
            right = ""
        parts.append(left + re.escape(n) + right)
    return re.compile("|".join(parts)) if parts else None


def mark_names(text):
    text = str(text if text is not None else "")
    if not NAME_RE:
        return e(text)
    out, pos = "", 0
    for m in NAME_RE.finditer(text):
        out += e(text[pos:m.start()]) + f'<mark class="who">{e(m.group())}</mark>'
        pos = m.end()
    return out + e(text[pos:])


def rich(v):
    """글 한 덩이를 이스케이프하면서 인용(큰따옴표 안)은 회색, 사람·회사 이름은 굵게+연보라로 표시한다."""
    text = str(v if v is not None else "")
    out, pos = "", 0
    for m in QUOTE_RE.finditer(text):
        out += mark_names(text[pos:m.start()]) + f'<span class="said">{mark_names(m.group())}</span>'
        pos = m.end()
    return out + mark_names(text[pos:])


def link(url, label="원문"):
    url = str(url or "").strip()
    if not re.match(r"^https?://", url):
        return ""
    return f'<a class="src" href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(label)}</a>'


def empty(text="없음"):
    return f'<p class="none">{e(text)}</p>'


def weather_block(w):
    if not w:
        return ""
    if w.get("error"):
        return f'<aside class="wx"><p class="wx-label">날씨</p><p class="none">{e(w["error"])}</p></aside>'
    hours = [h for h in w.get("hours") or [] if isinstance(h.get("temp"), (int, float))]
    bars = ""
    if hours:
        lo, hi = min(h["temp"] for h in hours), max(h["temp"] for h in hours)
        span = (hi - lo) or 1
        for h in hours:  # 막대 높이는 표시한 시간대의 기온 범위(최저 8px ~ 최고 48px)에 비례한다
            px = 8 + round((h["temp"] - lo) / span * 40)
            rain = f'<span class="wx-pop">{e(h.get("pop"))}%</span>' if (h.get("pop") or 0) >= 30 else ""
            bars += (f'<li title="{e(h.get("sky"))}"><span class="wx-t">{e(h["temp"])}°</span>'
                     f'<span class="wx-bar" style="height:{px}px"></span>'
                     f'<span class="wx-h">{e(h.get("hour"))}시</span>{rain}</li>')
        bars = f'<ol class="wx-hours" aria-label="시간대별 기온">{bars}</ol>'
    facts = [f'{e(w.get("low"))} / {e(w.get("high"))}°C', f'강수 {e(w.get("rain"))}']
    if w.get("dust"):
        facts.append(e(w["dust"]))
    tomorrow = f'<p class="wx-tom">내일 {e(w["tomorrow"])}</p>' if w.get("tomorrow") else ""
    return f'''<aside class="wx">
<p class="wx-label">날씨 · {e(w.get("place"))} <span>{e(w.get("asof"))} 기준</span></p>
<div class="wx-row"><p class="wx-now"><strong>{e(w.get("now"))}</strong> {e(w.get("sky"))}</p>
<p class="wx-facts">{" · ".join(facts)}</p></div>
{bars}
<div class="wx-row"><p class="wx-tip">{e(w.get("tip"))}</p>
{tomorrow}</div>
</aside>'''


def split_lead(it, limit=60):
    """항목의 굵은 머리말과 본문. title이 있으면 그것을 머리말로, 없으면 text를 첫 ' — '에서 나눈다.
    나눌 곳이 없으면 짧은 글은 머리말만, 긴 글은 본문만 된다."""
    text = str(it.get("text") or "").strip()
    if it.get("title"):
        return str(it["title"]).strip(), text
    head, sep, rest = text.partition(" — ")
    if sep and len(head) <= limit:
        return head.strip(), rest.strip()
    if len(text) <= limit:
        return text, ""
    return "", text


def row(lead="", body="", meta="", url="", label="원문", extra=""):
    """모든 목록이 같이 쓰는 한 행: 왼쪽에 머리말(굵게)과 본문, 오른쪽에 날짜·며칠째와 원문 링크."""
    main = (f'<p class="lead">{rich(lead)}</p>' if lead else "") + (f'<p class="body">{rich(body)}</p>' if body else "") + extra
    side = " ".join(x for x in (f'<span>{e(meta)}</span>' if meta else "", link(url, label)) if x)
    side = f'<div class="side">{side}</div>' if side else ""
    return f'<li class="row"><div class="main">{main}</div>{side}</li>'


def rows(items, none="없음", lead_key=None):
    """lead_key가 있으면 그 키(예: source)가 머리말이고 text 전체가 본문이다."""
    if not items:
        return empty(none)
    out = ""
    for it in items:
        if lead_key and it.get(lead_key):
            lead, body = str(it[lead_key]), str(it.get("text") or "")
        else:
            lead, body = split_lead(it)
        pages = [page_ref(n) for n in ([it.get("page")] if it.get("page") else []) + list(it.get("pages") or [])]
        pages = [x for x in pages if x]
        extra = f'<p class="aux refs">{" · ".join(pages)}</p>' if pages else ""
        out += row(lead, body, it.get("meta"), it.get("url"), extra=extra)
    return f'<ul class="rows">{out}</ul>'


def fold(summary_html, body_html, open_=False, cls=""):
    return (f'<details class="fold {cls}"{" open" if open_ else ""}><summary>{summary_html}</summary>'
            f'{body_html}</details>')


def glance_block(d):
    """맨 위 건수 띠. 숫자를 누르면 그 절로 간다."""
    n = lambda k: len(d.get(k) or [])
    cells = [("챙길 것", "focus", n("focus")), ("일정", "schedule", n("schedule")), ("답할 것", "reply", n("reply")),
             ("알아둘 것", "fyi", n("fyi")), ("약속", "promised", n("promised")), ("기다림", "waiting", n("waiting")),
             ("이월", "carried", n("carried")), ("해결", "resolved", n("resolved")),
             ("위키 점검", "wiki", n("wiki")), ("제안", "sugg", n("suggestions"))]
    out = "".join(f'<a href="#{sid}" class="{"zero" if not c else ""}"><b>{c}</b><span>{label}</span></a>'
                  for label, sid, c in cells)
    return f'<nav class="glance" aria-label="한눈에 보기">{out}</nav>'


def focus_block(items, date):
    if not items:
        return empty("오늘 꼭 챙길 것은 없습니다.")
    out = ""
    for n, it in enumerate(items, 1):
        tag = it.get("tag") or ""
        pill = f'<span class="pill {TAG_CLASS.get(tag, "check")}">{e(tag)}</span>' if tag else ""
        src = " · ".join(x for x in (e(it.get("source")) if it.get("source") else "", link(it.get("url"))) if x)
        detail = f'<p class="body">{rich(it["detail"])}</p>' if it.get("detail") else ""
        src = f'<p class="aux">{src}</p>' if src else ""
        out += f'''<li>
<input type="checkbox" id="focus-{e(date)}-{n}" aria-label="{n}번 끝냄">
<div class="main"><p class="lead"><span class="num">{n}</span>{pill}<label for="focus-{e(date)}-{n}">{rich(it.get("title"))}</label></p>
{detail}{src}</div>
</li>'''
    return f'<ol class="focus">{out}</ol>'


def schedule_block(items, note):
    body = ""
    for it in items or []:
        people = f'<p class="aux">{mark_names(it["people"])}</p>' if it.get("people") else ""
        prep = f'<p class="body"><span class="k">준비</span>{rich(it["prep"])}</p>' if it.get("prep") else ""
        body += (f'<li><span class="time">{e(it.get("time"))}</span><div class="main"><p class="lead">{rich(it.get("title"))} '
                 f'{link(it.get("url"), "일정")}</p>{people}{prep}</div></li>')
    body = f'<ul class="sched">{body}</ul>' if body else empty("오늘 일정이 없습니다.")
    return body + (f'<p class="aux note">{rich(note)}</p>' if note else "")


def reply_block(items):
    if not items:
        return empty("답을 기다리는 것이 없습니다.")
    out = ""
    for it in items:
        side = " ".join(x for x in (f'<span>{e(it["when"])}</span>' if it.get("when") else "", link(it.get("url"))) if x)
        src = f'<p class="aux">{e(it["source"])}</p>' if it.get("source") else ""
        quote_ = f'<blockquote>{mark_names(it["quote"])}</blockquote>' if it.get("quote") else ""
        ask = f'<p class="body"><span class="k">할 일</span>{rich(it["ask"])}</p>' if it.get("ask") else ""
        out += (f'<li class="card"><div class="row"><div class="main"><p class="lead">{rich(it.get("from"))}</p>{src}</div>'
                f'<div class="side">{side}</div></div>{quote_}{ask}</li>')
    return f'<ul class="cards">{out}</ul>'


def loops_block(d):
    """약속·기다림·이월은 펼쳐 두고, 할 일이 없는 '해결'은 접는다."""
    groups = [("내가 한 약속", "promised"), ("내가 기다리는 답", "waiting"), ("이월", "carried")]
    out = ""
    for title, key in groups:
        if d.get(key):
            out += (f'<div class="group" id="{key}"><h3>{title} <span class="count">{len(d[key])}건</span></h3>'
                    f'{rows(d[key])}</div>')
    if d.get("resolved"):
        out += ('<div class="group" id="resolved">'
                + fold(f'해결 <span class="count">{len(d["resolved"])}건</span>', rows(d["resolved"]), cls="as-h3")
                + '</div>')
    return out or empty("약속도, 기다리는 답도 없습니다.")


def page_ref(name):
    """위키 페이지 이름 → 이름 표시 + Obsidian에서 여는 링크. 파일이 없으면 이름만."""
    name = str(name or "").strip()
    if not name:
        return ""
    hit = next(iter(sorted(WIKI.rglob(name + ".md"))), None) if WIKI.is_dir() else None
    if not hit:
        return f'<span class="wpage">{e(name)}</span>'
    rel = hit.relative_to(WIKI.parent).as_posix()
    href = "obsidian://open?path=" + quote(str(hit))
    return f'<a class="src wpage" href="{e(href)}" title="Obsidian에서 열기 · {e(rel)}">{e(name)}</a>'


def refs(it):
    """항목에 붙는 근거 한 줄: 위키 페이지(page, pages)와 원문 링크(url, links). 문장 안에 섞지 않고 따로 둔다."""
    out = [page_ref(n) for n in ([it.get("page")] if it.get("page") else []) + list(it.get("pages") or [])]
    if it.get("url"):
        out.append(link(it["url"]))
    out += [link(l.get("url"), l.get("label") or "원문") for l in it.get("links") or []]
    out = [x for x in out if x]
    return f'<p class="aux refs">{" · ".join(out)}</p>' if out else ""


def sub_rows(items):
    out = ""
    for sub in items or []:
        lead, body = split_lead(sub)
        out += row(lead, body, extra=refs(sub))
    return f'<ul class="rows">{out}</ul>' if out else ""


def wiki_block(items, ok_note):
    if not items and not ok_note:
        return empty()
    out = ""
    for it in items or []:
        num = f'<span class="wiki-n">{e(it["count"])}</span>' if it.get("count") is not None else ""
        text = f'<p class="body">{rich(it["text"])}</p>' if it.get("text") else ""
        action = f'<p class="body"><span class="k">할 일</span>{rich(it["action"])}</p>' if it.get("action") else ""
        subs = it.get("items") or []
        subs = fold(f'항목 {len(subs)}개 보기', sub_rows(subs)) if subs else ""
        out += f'<li class="entry"><p class="lead">{num}{rich(it.get("label"))}</p>{text}{action}{refs(it)}{subs}</li>'
    out = f'<ul class="entries">{out}</ul>' if out else ""
    return out + (f'<p class="aux note">{rich(ok_note)}</p>' if ok_note else "")


def status_block(items):
    """수집 상태는 참고용이라 접어 둔다. 실패·잘림이 있으면 펼친다."""
    if not items:
        return empty()
    trs, tally = "", {}
    for it in items:
        state = it.get("state") or ""
        tally[state] = tally.get(state, 0) + 1
        note = f'<span class="aux">{e(it["note"])}</span>' if it.get("note") else ""
        trs += (f'<tr><th scope="row">{e(it.get("source"))}</th>'
                f'<td><span class="state {STATE_CLASS.get(state, "warn")}">{e(state)}</span> {note}</td>'
                f'<td class="n">{e(it.get("read", "-"))}</td><td class="n">{e(it.get("shown", "-"))}</td></tr>')
    table = (f'<div class="scroll"><table><thead><tr><th scope="col">소스</th><th scope="col">상태</th>'
             f'<th scope="col" class="n">읽음</th><th scope="col" class="n">올림</th></tr></thead><tbody>{trs}</tbody></table></div>')
    summary = " · ".join(f'{e(k)} {v}' for k, v in tally.items())
    return fold(f'소스 {len(items)}곳 — {summary}', table, open_=any(k in ("실패", "잘림") for k in tally))


def suggestions_block(items):
    if not items:
        return empty("제안할 것이 없습니다.")
    out = ""
    for n, it in enumerate(items, 1):
        why = f'<p class="body">{rich(it["why"])}</p>' if it.get("why") else ""
        say = ""
        if it.get("say"):
            hint = f'<p class="aux note">{rich(it["say_note"])}</p>' if it.get("say_note") else ""
            say = (f'<div class="say"><code id="say-{n}">{e(it["say"])}</code>'
                   f'<button type="button" class="copy" data-copy="say-{n}">복사</button></div>{hint}')
        how = f'<p class="body"><span class="k">방법</span>{rich(it["how"])}</p>' if it.get("how") else ""
        out += (f'<li class="entry"><p class="lead"><span class="pill tidy">{e(it.get("kind"))}</span>{rich(it.get("title"))}</p>'
                f'{why}{sub_rows(it.get("items"))}{say}{how}{refs(it)}</li>')
    note = '<p class="aux note">색 칸의 문장을 복사해 대화창에 붙여넣으면 됩니다. ___ 자리는 채워서 보냅니다.</p>'
    return note + f'<ul class="entries">{out}</ul>'


STYLE = """
/* 레이아웃: 한 단 720px. 맨 위 건수 띠로 전체를 먼저 보고, 아래는 모든 목록이 같은 행 모양(왼쪽 머리말·본문, 오른쪽 날짜·링크)이다.
   글자는 세 단계뿐이다: 제목 15 / 본문 14 / 보조 12.5. 줄 높이는 본문 22px, 보조 줄 18px로 고정하고 한 줄 안의 조각은 그 값을 물려받는다.
   간격은 4·8·16·32 네 값만 쓴다. 할 일이 없는 것(해결, 하위 항목, 수집 상태)은 접어 둔다. */
:root {
  --bg: #eef1f4; --surface: #ffffff; --ink: #18222d; --muted: #5d6b79; --line: #d5dbe2;
  --accent: #c2570c; --accent-soft: #fbe9d9;
  --reply: #b3261e; --reply-soft: #fbe3e1; --promise: #1f5fa8; --promise-soft: #e0ebf8;
  --ok: #1d7044; --ok-soft: #dff1e6; --warn: #8a5a00; --warn-soft: #f8ecd0; --off: #5d6b79; --off-soft: #e4e8ec; --who: rgba(226, 217, 251, .5);
  --sans: "IBM Plex Sans KR", "Apple SD Gothic Neo", "Malgun Gothic", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, "SF Mono", Menlo, monospace;
  --t1: 15px; --t2: 14px; --t3: 12.5px; --lh: 22px; --lh-aux: 18px;
  --s1: 4px; --s2: 8px; --s3: 16px; --s4: 32px;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #12171d; --surface: #1b222b; --ink: #e6ebf0; --muted: #9aa7b4; --line: #303a46;
  --accent: #f0a05a; --accent-soft: #3a2a1c;
  --reply: #ff8f86; --reply-soft: #3d1f1d; --promise: #8dbaf0; --promise-soft: #1c2c40;
  --ok: #7dcea0; --ok-soft: #1a3226; --warn: #e5bd62; --warn-soft: #382d14; --off: #9aa7b4; --off-soft: #262e38; --who: rgba(58, 47, 102, .5);
  color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #12171d; --surface: #1b222b; --ink: #e6ebf0; --muted: #9aa7b4; --line: #303a46;
  --accent: #f0a05a; --accent-soft: #3a2a1c;
  --reply: #ff8f86; --reply-soft: #3d1f1d; --promise: #8dbaf0; --promise-soft: #1c2c40;
  --ok: #7dcea0; --ok-soft: #1a3226; --warn: #e5bd62; --warn-soft: #382d14; --off: #9aa7b4; --off-soft: #262e38; --who: rgba(58, 47, 102, .5);
  color-scheme: dark }
body { background: var(--bg); color: var(--ink); font-family: var(--sans); font-size: var(--t2); line-height: var(--lh);
  padding-block: 28px 56px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
.page { max-width: 720px; margin: 0 auto; display: flex; flex-direction: column; gap: var(--s4); }
.page p, .page h1, .page h2, .page h3, .page ul, .page ol, .page blockquote { margin: 0; }
.page ul, .page ol { padding: 0; list-style: none; }

/* 글자 세 단계. 글의 역할은 네 가지 모양으로만 구분한다:
   주제 = 굵게(.lead, h2, h3, .k) / 일반 안내 = 본문색(.body, .note) / 남의 말 인용 = 회색(.said, blockquote) / 사람·회사 = 굵게+연보라(.who).
   작은 회색(.aux, .side)은 날짜·출처·참석자·링크 같은 부가 정보에만 쓴다. */
.lead { font-size: var(--t1); font-weight: 600; text-wrap: pretty; overflow-wrap: anywhere; }
.body { overflow-wrap: anywhere; }
.said, blockquote { color: var(--muted); }
.who { font-weight: 600; background: var(--who); color: var(--ink); padding: 0 3px; border-radius: 3px; -webkit-box-decoration-break: clone; box-decoration-break: clone; }
.aux, .side, .none { font-size: var(--t3); color: var(--muted); }
.aux { line-height: var(--lh-aux); overflow-wrap: anywhere; }
.aux.note { color: var(--ink); }
.k { font-size: var(--t3); font-weight: 600; color: var(--ink); margin-right: var(--s2); }
.count { font-family: var(--mono); font-size: var(--t3); font-weight: 400; color: var(--muted); }
a.src { color: var(--promise); font-size: var(--t3); text-decoration: underline; text-underline-offset: 2px; white-space: nowrap; }
a.src:focus-visible, input:focus-visible, summary:focus-visible, .copy:focus-visible, .glance a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
a.wpage, span.wpage { background: var(--off-soft); color: var(--ink); padding: 0 6px; border-radius: 4px; text-decoration: none; white-space: normal; font-size: var(--t3); }
a.wpage:hover { text-decoration: underline; }
.pill { font-size: var(--t3); font-weight: 600; padding: 1px 8px; border-radius: 99px; margin-right: var(--s2); white-space: nowrap; }
.pill.reply { background: var(--reply-soft); color: var(--reply); }
.pill.promise { background: var(--promise-soft); color: var(--promise); }
.pill.due { background: var(--accent-soft); color: var(--accent); }
.pill.check { background: var(--warn-soft); color: var(--warn); }
.pill.tidy { background: var(--off-soft); color: var(--off); }

/* 머리 */
.top { display: flex; flex-direction: column; gap: var(--s3); }
.head { min-width: 0; display: flex; flex-direction: column; gap: var(--s2); }
.eyebrow { font-family: var(--mono); font-size: var(--t3); letter-spacing: .08em; color: var(--muted); }
h1 { font-size: clamp(30px, 6vw, 44px); line-height: 1.1; font-weight: 700; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
h1 span { color: var(--accent); }
.summary { font-size: var(--t1); text-wrap: pretty; }

.wx { min-width: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 6px; padding: var(--s3); display: flex; flex-direction: column; gap: var(--s1); }
.wx-row { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--s1) var(--s3); }
.wx-label, .wx-facts, .wx-tom { font-size: var(--t3); color: var(--muted); }
.wx-label span { font-family: var(--mono); }
.wx-now strong { font-size: 26px; line-height: 32px; font-weight: 600; font-variant-numeric: tabular-nums; margin-right: 6px; }
.wx-hours { display: flex; gap: var(--s2); align-items: flex-end; height: 92px; margin-block: var(--s2) var(--s1); }
.wx-hours li { flex: 1; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; gap: 2px; font-family: var(--mono); font-size: var(--t3); line-height: var(--lh-aux); color: var(--muted); position: relative; }
.wx-bar { width: 100%; background: var(--accent-soft); border-top: 2px solid var(--accent); min-height: 4px; flex: 0 0 auto; }
.wx-t { color: var(--ink); }
.wx-pop { position: absolute; top: 0; right: 0; color: var(--promise); }

/* 건수 띠 */
.glance { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 1px; background: var(--line); border: 1px solid var(--line); border-radius: 6px; overflow: hidden; }
.glance a { background: var(--surface); padding: var(--s2); display: flex; flex-direction: column; text-decoration: none; color: var(--muted); font-size: var(--t3); line-height: var(--lh-aux); min-width: 0; }
.glance b { font-family: var(--mono); font-size: var(--t1); line-height: var(--lh); font-weight: 600; color: var(--accent); font-variant-numeric: tabular-nums; }
.glance a.zero b { color: var(--muted); font-weight: 400; }
.glance a:hover span { color: var(--ink); text-decoration: underline; }

/* 절 */
section { display: flex; flex-direction: column; gap: var(--s3); min-width: 0; scroll-margin-top: var(--s3); }
h2 { font-size: var(--t1); line-height: var(--lh); font-weight: 700; display: flex; align-items: baseline; gap: var(--s2); padding-bottom: var(--s2); border-bottom: 2px solid var(--ink); }
h3, .fold.as-h3 > summary { font-size: var(--t2); line-height: var(--lh); font-weight: 700; color: var(--ink); }
.group { display: flex; flex-direction: column; gap: var(--s2); scroll-margin-top: var(--s3); }
.main { min-width: 0; display: flex; flex-direction: column; }

/* 공통 행: 왼쪽 머리말·본문, 오른쪽 날짜·링크 */
.rows { display: flex; flex-direction: column; }
.row { display: grid; grid-template-columns: minmax(0, 1fr) auto; column-gap: var(--s3); align-items: start; }
.rows > .row { padding-block: var(--s2); border-top: 1px solid var(--line); }
.side { text-align: right; max-width: 9.5rem; font-variant-numeric: tabular-nums; }
.side span { white-space: normal; }

.focus { background: var(--surface); border: 1px solid var(--line); border-radius: 6px; }
.focus li { display: flex; gap: var(--s3); padding: var(--s3); align-items: flex-start; }
.focus li + li { border-top: 1px solid var(--line); }
.focus input { margin: 3px 0 0; width: 16px; height: 16px; accent-color: var(--accent); flex: none; }
.focus .main { gap: var(--s1); }
.num { font-family: var(--mono); font-weight: 400; color: var(--muted); margin-right: var(--s2); }
.focus li:has(input:checked) .lead label, .focus li:has(input:checked) .body { color: var(--muted); text-decoration: line-through; }
.focus li:has(input:checked) .who { background: none; color: inherit; }

.sched li { display: grid; grid-template-columns: 6.5rem minmax(0, 1fr); column-gap: var(--s3); padding-block: var(--s2); }
.sched li + li { border-top: 1px solid var(--line); }
.time { font-family: var(--mono); font-size: var(--t3); color: var(--accent); font-variant-numeric: tabular-nums; }
.sched .main { gap: var(--s1); }

.cards { display: flex; flex-direction: column; gap: var(--s3); }
.card { border-left: 3px solid var(--reply); padding-left: var(--s3); display: flex; flex-direction: column; gap: var(--s1); min-width: 0; }
blockquote { white-space: pre-line; overflow-wrap: anywhere; }

.entries { display: flex; flex-direction: column; }
.entry { display: flex; flex-direction: column; gap: var(--s1); padding-block: var(--s3); min-width: 0; }
.entry + .entry { border-top: 1px solid var(--line); }
.entry:first-child { padding-top: 0; }
.wiki-n { font-family: var(--mono); color: var(--accent); margin-right: var(--s2); font-variant-numeric: tabular-nums; }
.entry .rows { margin-top: var(--s1); }

/* 접는 블록 */
.fold > summary { cursor: pointer; list-style: none; font-size: var(--t3); line-height: var(--lh); color: var(--promise); width: fit-content; }
.fold > summary::-webkit-details-marker { display: none; }
.fold > summary::before { content: "▸"; display: inline-block; width: 1.1em; color: var(--muted); }
.fold[open] > summary::before { content: "▾"; }
.fold[open] > summary { margin-bottom: var(--s2); }
.fold.as-h3 > summary .count { margin-left: 2px; }

.say { display: flex; gap: var(--s2); align-items: flex-start; }
.say code { flex: 1; min-width: 0; font-family: var(--mono); font-size: var(--t3); line-height: var(--lh); background: var(--accent-soft); color: var(--ink); padding: var(--s1) var(--s2); border-radius: 4px; overflow-wrap: anywhere; user-select: all; }
.copy { font: inherit; font-size: var(--t3); line-height: var(--lh); color: var(--muted); background: var(--surface); border: 1px solid var(--line); border-radius: 4px; padding: 3px var(--s2); cursor: pointer; flex: none; }
.copy:hover { color: var(--ink); border-color: var(--muted); }

.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: var(--s2) var(--s2) var(--s2) 0; border-bottom: 1px solid var(--line); vertical-align: top; }
thead th { font-size: var(--t3); color: var(--muted); font-weight: 600; }
tbody th { font-weight: 600; white-space: nowrap; }
.n { text-align: right; font-family: var(--mono); font-size: var(--t3); font-variant-numeric: tabular-nums; white-space: nowrap; }
.state { font-size: var(--t3); font-weight: 600; padding: 1px 8px; border-radius: 99px; white-space: nowrap; }
.state.ok { background: var(--ok-soft); color: var(--ok); }
.state.off { background: var(--off-soft); color: var(--off); }
.state.bad { background: var(--reply-soft); color: var(--reply); }
.state.warn { background: var(--warn-soft); color: var(--warn); }
footer { font-size: var(--t3); line-height: var(--lh-aux); color: var(--muted); border-top: 1px solid var(--line); padding-top: var(--s3); }

@media (max-width: 520px) {
  .row { grid-template-columns: minmax(0, 1fr); }
  .side { text-align: left; max-width: none; }
  .sched li { grid-template-columns: minmax(0, 1fr); }
}
@media (prefers-reduced-motion: no-preference) { html { scroll-behavior: smooth; } }
"""

SCRIPT = """
(function () {
  var boxes = document.querySelectorAll('.focus input[type=checkbox]');
  boxes.forEach(function (box) {
    try { if (localStorage.getItem(box.id) === '1') box.checked = true; } catch (err) {}
    box.addEventListener('change', function () {
      try { box.checked ? localStorage.setItem(box.id, '1') : localStorage.removeItem(box.id); } catch (err) {}
    });
  });
  document.querySelectorAll('.copy').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var el = document.getElementById(btn.dataset.copy);
      var done = function () { btn.textContent = '복사됨'; setTimeout(function () { btn.textContent = '복사'; }, 1500); };
      var select = function () { var r = document.createRange(); r.selectNodeContents(el); var sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); btn.textContent = '선택됨'; };
      try { navigator.clipboard.writeText(el.textContent).then(done, select); } catch (err) { select(); }
    });
  });
  document.querySelectorAll('.glance a').forEach(function (a) {
    a.addEventListener('click', function (ev) {
      var el = document.getElementById(a.getAttribute('href').slice(1));
      if (!el) return;
      ev.preventDefault();
      var fold = el.querySelector('details.as-h3');
      if (fold) fold.open = true;
      el.scrollIntoView();
    });
  });
})();
"""


def render(d):
    global NAME_RE
    NAME_RE = name_pattern(collect_names(d.get("names")))
    date = d.get("date", "")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", date)
    big = f'{int(m.group(2))}월 {int(m.group(3))}일' if m else e(date)
    weekday = f' <span>{e(d["weekday"])}요일</span>' if d.get("weekday") else ""
    reply, fyi = d.get("reply") or [], d.get("fyi") or []
    written = f'위키: {e(d["written"])} · ' if d.get("written") else ""
    return f'''<title>모닝 브리핑</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans+KR:wght@400;600;700&display=swap">
<style>{STYLE}</style>
<main class="page">
<div class="top">
<header class="head">
<p class="eyebrow">모닝 브리핑 · {e(date)}</p>
<h1>{big}{weekday}</h1>
<p class="summary">{rich(d.get("summary"))}</p>
<p class="aux">구간 {e(d.get("window"))}</p>
</header>
{weather_block(d.get("weather"))}
{glance_block(d)}
</div>
<section id="focus"><h2>오늘 챙길 것 <span class="count">{len(d.get("focus") or [])}건</span></h2>{focus_block(d.get("focus"), date)}</section>
<section id="schedule"><h2>오늘 일정 <span class="count">{len(d.get("schedule") or [])}건</span></h2>{schedule_block(d.get("schedule"), d.get("schedule_note"))}</section>
<section id="reply"><h2>놓친 것 · 답할 것 <span class="count">{len(reply)}건</span></h2>{reply_block(reply)}</section>
<section id="fyi"><h2>놓친 것 · 알아둘 것 <span class="count">{len(fyi)}건</span></h2>{rows(fyi, none="알아둘 변화가 없습니다.", lead_key="source")}</section>
<section id="loops"><h2>약속과 대기</h2>{loops_block(d)}</section>
<section id="wiki"><h2>위키 점검 <span class="count">{len(d.get("wiki") or [])}건</span></h2>{wiki_block(d.get("wiki"), d.get("wiki_ok"))}</section>
<section id="sugg"><h2>제안 <span class="count">{len(d.get("suggestions") or [])}건</span></h2>{suggestions_block(d.get("suggestions"))}</section>
<section id="status"><h2>수집 상태</h2>{status_block(d.get("status"))}</section>
<footer>{written}밖의 도구는 읽기만 했습니다. 체크 표시는 이 브라우저에만 남습니다.</footer>
</main>
<script>{SCRIPT}</script>
'''


def check(d):
    """약속·기다리는 답·이월의 행을 점검해 경고 문장을 돌려준다. 보고서는 그대로 만들고, 고칠지는 에이전트가 정한다.
    같은 대화가 두 묶음에 올라가면 할 일이 둘로 보이고, 확인할 곳이 없는 행은 무슨 일인지 되짚을 수 없다."""
    names = {"promised": "내가 한 약속", "waiting": "내가 기다리는 답", "carried": "이월"}
    warns, seen = [], {}
    for key, title in names.items():
        for i, it in enumerate(d.get(key) or [], 1):
            head = str(it.get("title") or it.get("text") or "")[:30]
            url = str(it.get("url") or "").strip()
            if not url and not it.get("page") and not it.get("pages"):
                warns.append(f'{title} {i}번째 행에 확인할 곳(url, page)이 없다: {head}')
            if url:
                if url in seen and seen[url][0] != key:
                    warns.append(f'같은 링크가 {names[seen[url][0]]} {seen[url][1]}번째와 {title} {i}번째에 있다: {head}')
                seen.setdefault(url, (key, i))
    return warns


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit("사용법: morning-report.py DATA.json OUT.html [--standalone]")
    try:
        data = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        sys.exit(f"보고서 실패: 데이터를 읽지 못했습니다 ({err})")
    page = render(data)
    if "--standalone" in sys.argv:
        page = ('<!doctype html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
                '<style>body{margin:0}img{max-width:100%}</style>\n</head>\n<body>\n' + page + '</body>\n</html>\n')
    out = Path(args[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    for w in check(data):
        print("경고: " + w)
    print(f"보고서: {out} ({len(page.encode('utf-8')) // 1024 + 1}KB)")


if __name__ == "__main__":
    main()
