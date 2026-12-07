"""Build docs/final/deck/deck_final.html from the midterm v6 deck: same design system and viewer,
final-run content, real line clips. py -3 -X utf8 assemble.py"""
import re, pathlib

ROOT = pathlib.Path(r"C:\Users\yehyu\dev\digital-twin-a\docs")
src = (ROOT / "midterm/deck/deck_v6.html").read_text(encoding="utf-8")
OUT = ROOT / "final/deck/deck_final.html"

head = src[:src.index('<div id="stage">') + len('<div id="stage">')]
tail = src[src.index('<div id="notes"></div>'):]
secs = re.findall(r"<section class=\"slide[^\"]*\">.*?</section>", src, re.S)
assert len(secs) == 18, len(secs)
V6 = {i + 1: s for i, s in enumerate(secs)}

FOOT = "2A 배터리 셀 디지털 트윈 · 최종 발표 (12/8)"

head = head.replace("<title>2A 중간보고 v0.6 — 배터리 셀 디지털 트윈</title>", "<title>2A 최종 발표 — 배터리 셀 디지털 트윈</title>")
head = head.replace("</style>", """
.media video { display: block; width: 100%; height: 100%; object-fit: cover; }
.media.fit video { object-fit: contain; background: #0B1628; }
.media-cap.r { left: auto; right: 12px; }
.speed { position: absolute; right: 12px; top: 12px; background: rgba(11,31,58,0.92); color: #FDE68A; font-size: 13px; font-weight: 700; padding: 4px 10px; border-radius: 5px; font-family: 'Barlow Semi Condensed', sans-serif; }
.verdict { font-weight: 700; }
.verdict.ok { color: var(--good); } .verdict.ng { color: var(--ng); } .verdict.na { color: var(--g2); }
table.tb td.num { font-family: 'Barlow Semi Condensed', 'IBM Plex Sans KR', sans-serif; font-size: 16px; font-weight: 600; }
</style>""")


def fix(s):
    """Midterm footers and wording that no longer hold."""
    s = s.replace("2A 배터리 셀 디지털 트윈 · 중간보고 (12/6 기준)", FOOT)
    return s


def hd(no, h1):
    return f'<div class="hd">\n    <div class="hd-top"><div class="no">{no}</div><div class="pg-top"></div></div>\n    <h1>{h1}</h1>\n  </div>'


def fo(right):
    return f'<div class="fo"><span>{FOOT}</span><span>{right}</span></div>'


def vid(name, cap, h=None, speed=None, cls="", d=1, extra=""):
    style = f"--d:{d};" + (f"height:{h}px;" if h else "")
    sp = f'<div class="speed">{speed}</div>' if speed else ""
    return (f'<div class="media {cls} a" style="{style}">'
            f'<video src="media/{name}.mp4" poster="media/{name}.jpg" muted loop playsinline preload="auto"></video>'
            f'<div class="media-cap"><i></i>{cap}</div>{sp}{extra}</div>')


def kpi(v, unit, label, d, color="var(--nv)"):
    u = f'<small style="font-family:\'IBM Plex Sans KR\';font-size:15px;color:var(--g2);margin-left:3px">{unit}</small>' if unit else ""
    return (f'<div style="flex:1;padding:0 16px"><div class="scale-v" style="font-size:36px;font-weight:700;color:{color};line-height:1">{v}{u}</div>'
            f'<div class="mut" style="font-size:13px;margin-top:4px">{label}</div></div>')


def strip(items, d):
    inner = '<div class="vl"></div>'.join(kpi(*it, d) for it in items)
    return f'<div class="card pad-sm a" style="--d:{d};display:flex;align-items:center;justify-content:space-between;gap:0">{inner}</div>'


S, NOTES = [], []
def add(html, note):
    S.append(html); NOTES.append(note)


# ---------- 01 cover ----------
cover = V6[1]
cover = cover.replace('<div class="cv-k">[인텔] AI 융합 DX 마스터 클래스 · 디지털 트윈 2A</div>',
                      '<div class="cv-k">[인텔] AI 융합 DX 마스터 클래스 · 디지털 트윈 2A</div>')
cover = cover.replace('<p class="cv-sub">PLC 3대 · 3D 라인 · 공용 DB를 브리지 하나로 연결</p>',
                      '<p class="cv-sub">단일 CPU PLC · 3D 라인 · 공용 DB를 브리지 하나로 연결</p>')
cover = cover.replace('<span class="cv-pill">중간보고 v0.6</span>', '<span class="cv-pill">최종 발표</span>')
cover = cover.replace('<span class="cv-pill">GX Simulator2 × 3</span>', '<span class="cv-pill">GX Simulator2 · Q03UDE</span>')
cover = re.sub(r'<div class="cv-meta">.*?</div>\s*</div>\s*<div class="cv-r">',
               '<div class="cv-meta">\n      <b>2026. 12. 08 (화)</b> · 최종 발표<br>\n      기준 운전: run 16 (12/7 · 89분 연속)\n    </div>\n  </div>\n  <div class="cv-r">', cover, flags=re.S)
cover = re.sub(r'<div class="media a" style="--d:1;height:445px">.*?</div>\s*</div>',
               vid("line_overview", "Factory I/O 통합 라인 · 운전 화면 (12/7)", h=445), cover, count=1, flags=re.S)
cover = re.sub(r'<table class="cv-info a" style="--d:2">.*?</table>', '''<table class="cv-info a" style="--d:2">
      <tr><th>프로젝트</th><td><b>B 프로젝트 전공정 (2A)</b> — 2A 셀 전공정 → 팩 조립(실물) → 2B 후공정 · 공용 DB 연동</td></tr>
      <tr><th>규모</th><td>PLC 래더 <b>2,037스텝</b>(단일 CPU) · I/O <b>209점</b> · HMI <b>8화면</b> · Grafana 관제 화면</td></tr>
      <tr><th>결과</th><td>89분 연속 운전 · 검사 <b>473셀</b> · 팔레트 <b>104개</b> · 셀 ID 추적 <b>100%</b></td></tr>
    </table>''', cover, flags=re.S)
cover = re.sub(r'<div class="tm-scope">603스텝 · 합류</div>', '<div class="tm-scope">투입 · 측정 · 합류</div>', cover)
cover = re.sub(r'<div class="tm-scope">231스텝 · 재측정</div>', '<div class="tm-scope">분류 · 재측정</div>', cover)
cover = re.sub(r'<div class="tm-scope">3레인 · 로봇 3대</div>', '<div class="tm-scope">3레인 포장 · 로봇 3대</div>', cover)
cover = re.sub(r'<div class="tm-scope">8화면 · 10대시보드</div>', '<div class="tm-scope">HMI 8화면 · Grafana</div>', cover)
add(cover, "표지: 디지털 트윈 2A팀 최종 발표입니다. 배터리 셀을 측정하고 등급별로 나눠 4셀 팔레트로 포장하는 전공정을 가상 라인으로 만들고, 12월 7일 89분 연속 운전 결과로 말씀드리겠습니다.")

# ---------- 02 agenda ----------
ag = V6[2].replace("중간보고 <em>목차</em>", "최종 발표 <em>목차</em>").replace("PART 2A · 이번 보고", "PART 2A · 이번 발표")
ag = ag.replace('<h3>라인 소개</h3><span class="tag-chip">P.03 – 04</span>', '<h3>라인 소개</h3><span class="tag-chip">P.03 – 05</span>')
ag = ag.replace("5단계 공정 흐름 · 3개 팀 병합 배치 · 실제 운전 화면과 시스템 규모", "팀 구성 · 5단계 공정 흐름 · 실제 운전 화면")
ag = ag.replace('<h3>동작 원리</h3><span class="tag-chip">P.05 – 09</span>', '<h3>동작 원리</h3><span class="tag-chip">P.06 – 10</span>')
ag = ag.replace("시스템 구조 · 0.2초 신호 흐름 · 합류 제어(순서도/래더) · 데이터 파이프라인", "단일 CPU 시스템 구조 · 신호 흐름 · 합류 제어(순서도/래더) · 데이터 파이프라인")
ag = ag.replace('<h3>진척 현황</h3><span class="tag-chip">P.10 – 14</span>', '<h3>운전 결과</h3><span class="tag-chip">P.11 – 17</span>')
ag = ag.replace("공정별 검증 요약 · 측정·합류 · 재측정·포장 · SCADA 실데이터 · HMI", "run 16 요약 · 검사 · 분류 · 재측정·포장 · SCADA · HMI · 비정상")
ag = ag.replace('<h3>문제와 남은 일</h3><span class="tag-chip">P.15 – 18</span>', '<h3>검증과 남은 과제</h3><span class="tag-chip">P.18 – 21</span>')
ag = ag.replace("해결한 문제 7건 · 합류부 잔여 이슈 · 12/6~8 일정 · 요약", "기준 대비 결과 · 중간보고 이후 해결 · 남은 문제 · 정리")
ag = re.sub(r'<span>연결과 셀 ID 기록은 구현 완료 · 3레인 포장 실행과 셀 연속 이송 확인이 남음</span>',
            '<span>89분 연속 운전 · 적재한 413셀 모두 DB로 추적 · 검증 기준 5개는 모두 미달</span>', ag)
ag = re.sub(r'<div class="fo">.*?</div>', fo("공정 설계 · 운전 결과 · 검증 (2026-12-07 run 16 기준)"), ag, flags=re.S)
add(fix(ag), "목차: 라인 소개, 동작 원리, 운전 결과, 검증과 남은 과제 순서입니다. 결론부터 말씀드리면 라인은 89분 연속 운전했고 적재한 셀은 모두 DB로 추적됩니다. 계획서 검증 기준 다섯 개는 모두 미달입니다.")

# ---------- 03 team ----------
team = [("#2563EB", "PLC ①", "박해준", "투입 · 측정 · 합류", ["측정기 4대 투입·배출", "합류 인터록 M2450"]),
        ("#15803D", "PLC ②", "김동혁", "분류 · 재측정", ["ID 판독 · A/B/C 분류", "재측정 RT 복귀"]),
        ("#6D28D9", "PLC ③", "이순필", "포장", ["3레인 갠트리 · 로봇 3대", "4셀 팔레트 출고"]),
        ("#0F766E", "HMI · SCADA", "정연우", "운전 · 관제 화면", ["GP-Pro EX 8화면", "Grafana 관제 화면"]),
        ("#0B1F3A", "DB · 브리지", "최예현", "통합 중계 · 공용 DB", ["Python 브리지 · 셀 ID 추적", "공용 DB 기록 · 검증 쿼리"])]
cards = ""
for i, (c, role, name, scope, outs) in enumerate(team):
    li = "".join(f"<li>{o}</li>" for o in outs)
    cards += f'''<div class="card pad a" style="--d:{i + 1};flex:1;border-top:5px solid {c};display:flex;flex-direction:column;gap:10px">
        <div class="k" style="color:{c}">{role}</div>
        <div style="font-size:30px;font-weight:700;color:var(--nv)">{name}</div>
        <div style="font-size:16px;font-weight:700;color:var(--g)">{scope}</div>
        <ul class="b sm" style="--c:{c};margin-top:6px;padding-top:12px;border-top:1px solid var(--ln)">{li}</ul>
      </div>'''
add(f'''<section class="slide">
  {hd("01 라인 소개", "팀 구성 — <em>PLC 3명 · 화면 1명 · 데이터 1명</em>")}
  <div class="bd">
    <div class="row grow" style="gap:16px;align-items:stretch">{cards}</div>
    {strip([("2,037", "스텝", "단일 CPU 래더 (MAIN 624 · SORTER 328 · PACKOUT 1,085)"), ("209", "점", "Factory I/O 입출력"), ("8", "화면", "HMI 작화"), ("1,398", "건", "run 16 DB 이벤트")], 6)}
    <div class="key a" style="--d:7"><b>통합</b><span>세 명이 따로 만든 PLC 프로젝트를 12/7 <strong>단일 CPU 프로젝트 하나</strong>(Team_2A.gxw)로 합쳐 운전했습니다.</span></div>
  </div>
  {fo("역할은 중간보고 분담 기준")}
</section>''', "팀 구성입니다. PLC는 공정별로 세 명이 나눠 맡았고, 정연우님이 HMI와 Grafana, 제가 브리지와 공용 DB를 맡았습니다. 세 PLC 프로젝트는 12월 7일 단일 CPU 프로젝트 하나로 합쳐 2,037스텝입니다.")

# ---------- 04 process flow ----------
pf = V6[3]
pf = pf.replace("PLC ① 박해준 · 투입 · 측정 · 합류 (603스텝)", "PLC ① 박해준 · 투입 · 측정 · 합류")
pf = pf.replace("PLC ② 김동혁 (231스텝)", "PLC ② 김동혁 · 분류")
pf = pf.replace("PLC ③ 이순필 (1,094스텝)", "PLC ③ 이순필 · 포장")
pf = pf.replace("재측정 루프 (MC5) · 본선 복귀", "재측정 RT · 본선 복귀")
pf = re.sub(r'<div class="fo">.*?</div>', fo("세 공정 모두 단일 CPU 프로젝트 Team_2A.gxw 안에서 동작"), pf, flags=re.S)
add(fix(pf), "공정 흐름: 셀은 투입, 측정기 4대 병렬 측정, 판정·합류, 등급별 분류, 로봇 포장 순서로 흐릅니다. 재측정 대상은 RT에서 다시 측정한 뒤 본선으로 돌아가고, NG는 따로 배출합니다.")

# ---------- 05 real line (video) ----------
pins = ('<div class="pin-tag pn" style="--d:2;--pc:#2563EB;left:20%;top:44%"><span class="pn-num">2</span>측정기 4대</div>'
        '<div class="pin-tag pn" style="--d:3;--pc:#6D28D9;left:54%;top:30%"><span class="pn-num">5</span>A/B/C 포장 레인</div>'
        '<div class="pin-tag pn" style="--d:4;--pc:#DC2626;left:78%;top:58%"><span class="pn-num">6</span>재측정 RT</div>')
rl = V6[4]
rl = rl.replace("3개 공정을 <em>Factory I/O 씬 하나</em>로 병합", "이것이 우리가 만든 <em>라인</em> — Factory I/O 실제 운전")
rl = re.sub(r'<div class="media a" style="--d:1;width:960px;height:520px">.*?</div>\s*\n\s*<div class="col grow"',
            vid("line_overview", "line_2a_packout3 · 12/7 운전 화면", d=1, extra=pins).replace('style="--d:1;"', 'style="--d:1;width:960px;height:520px"') + '\n\n      <div class="col grow"',
            rl, count=1, flags=re.S)
rl = rl.replace('<h4>재측정 (MC5)</h4><span class="tag-chip">PLC ②</span></div><div class="mut" style="font-size:14.5px;margin-top:2px">재측정 후 본선 복귀 · FIFO로 원래 ID 연결</div>',
                '<h4>재측정 (RT)</h4><span class="tag-chip">PLC ②</span></div><div class="mut" style="font-size:14.5px;margin-top:2px">재측정 후 본선 복귀 · 처음 셀 ID 유지</div>')
rl = re.sub(r'<!-- Bottom quantitative spec strip \(2B style\) -->\s*<div class="card pad-sm a".*?</div>\s*</div>\s*</div>\s*<div class="fo">',
            '<!-- spec strip -->\n    ' + strip([("89", "분", "run 16 연속 운전"), ("473", "셀", "검사"), ("467", "셀", "분류"), ("413", "셀", "팔레트 적재"), ("104", "개", "출고 팔레트"), ("100", "%", "적재 셀 ID 추적")], 8) + '\n  </div>\n  <div class="fo">',
            rl, count=1, flags=re.S)
rl = re.sub(r'<div class="fo">.*?</div>', fo("I/O: line_2a_packout3 · 디지털 입력 68 · 출력 113 · 아날로그 입력 16 · 출력 12"), rl, flags=re.S)
add(fix(rl), "이것이 저희가 만든 라인입니다. 왼쪽에 측정기 4대, 가운데 A·B·C 세 포장 레인, 오른쪽 아래가 재측정 RT입니다. 12월 7일 run 16에서 89분 동안 473셀을 검사해 팔레트 104개를 출고했습니다.")

# ---------- 06 system structure ----------
st = V6[5]
st = st.replace("시스템 구조 — <em>브리지 하나</em>가 6종을 연결", "시스템 구조 — <em>브리지 하나</em>가 라인 · 단일 CPU · HMI · DB를 연결")
st = st.replace('<span class="code-pill dark">Python · ~0.2s</span>', '<span class="code-pill dark">Python · 50 ms 주기</span>')
st = st.replace("제어 (가상 PLC 3대 · Q CPU)", "제어 (GX Simulator2 · Q03UDE 단일 CPU)")
st = st.replace('<span style="color:var(--sky)" class="num-font">02</span>PLC 간 등급 인계', '<span style="color:var(--sky)" class="num-font">02</span>셀 ID · 등급 추적')
st = st.replace('<h4 style="font-size:18px">PLC A · ① 측정</h4><span class="code-pill">603스텝</span>', '<h4 style="font-size:18px">MAIN · ① 투입·측정</h4><span class="code-pill">624스텝</span>')
st = st.replace('<div class="mut" style="font-size:13.5px;margin-top:6px">X1000~ · Y1000~ · M2000~2499</div>', '<div class="mut" style="font-size:13.5px;margin-top:6px">측정기 4대 · 합류 인터록 M2450</div>')
st = st.replace('<h4 style="font-size:18px">PLC B · ② 분류</h4><span class="code-pill">231스텝</span>', '<h4 style="font-size:18px">SORTER · ② 분류</h4><span class="code-pill">328스텝</span>')
st = st.replace('<div class="mut" style="font-size:13.5px;margin-top:6px">X1100~ · Y1100~ · M2500~2699</div>', '<div class="mut" style="font-size:13.5px;margin-top:6px">ID 판독 · A/B/C 피벗 · 재측정</div>')
st = st.replace('<h4 style="font-size:18px">PLC C · ③ 포장</h4><span class="code-pill">1,094스텝</span>', '<h4 style="font-size:18px">PACKOUT · ③ 포장</h4><span class="code-pill">1,085스텝</span>')
st = re.sub(r'<!-- PLC A -> B handoff curve -->\s*<path[^>]*/>', '', st)
st = re.sub(r'<div style="position:absolute;left:970px;top:156px[^>]*>등급 인계 \(D2561\)</div>', '', st)
st = st.replace('<span class="code-pill">입력 36</span><span class="code-pill">출력 87</span>', '<span class="code-pill">디지털 입력 68</span><span class="code-pill">출력 113</span>')
st = st.replace('<span class="code-pill">8화면 · 알람 22종</span>', '<span class="code-pill">8화면 · 실연결 미검증</span>')
st = st.replace('<div class="mono mut" style="font-size:12.5px;margin-top:4px">PostgreSQL · 뷰 14개</div>', '<div class="mono mut" style="font-size:12.5px;margin-top:4px">PostgreSQL · 회차(run)별</div>')
st = st.replace('<div class="mono mut" style="font-size:12.5px;margin-top:4px">Grafana · 10개 · 알림 4</div>', '<div class="mono mut" style="font-size:12.5px;margin-top:4px">Grafana · 관제 화면</div>')
st = re.sub(r'<div class="k">브리지 실측 성능 \(12/1\)</div>.*?</div>\s*</div>',
            '<div class="k">run 16 기록 (12/7 · 89분)</div>\n        <div style="font-size:14.5px;font-weight:700;color:var(--nv);margin-top:4px">DB 이벤트 <span style="color:var(--ac)">1,398건</span> (event_log)</div>\n        <div class="mut" style="font-size:12.5px;margin-top:2px">outbox 경유 · 같은 셀 ID로 측정→적재 연결</div>\n      </div>',
            st, count=1, flags=re.S)
st = re.sub(r'<div class="fo">.*?</div>', fo("실행 환경: GX Simulator2 (Q03UDE) · Python 브리지 · 라이브 API (:8765) · 설정 주기 50 ms"), st, flags=re.S)
add(fix(st), "시스템 구조: 가운데 Python 브리지가 Factory I/O(Modbus), HMI(MC 3E), GX Simulator2의 단일 CPU(MX Component), 공용 DB API를 연결합니다. 중간보고 때 PLC 3대였던 것을 단일 CPU 한 프로젝트로 합쳤고, run 16에서 이벤트 1,398건이 DB에 기록됐습니다.")

# ---------- 07 signal flow ----------
sg = V6[6].replace("신호 흐름 — <em>0.2초마다</em> 반복되는 제어 루프", "신호 흐름 — 브리지 주기마다 반복되는 <em>제어 루프</em>")
sg = sg.replace("다음 주기 (실측 170~250 ms) · 다시 01번부터 반복", "다음 주기 (설정 50 ms) · 다시 01번부터 반복")
sg = sg.replace("3D 라인 · PLC 3대 · HMI가 브리지의 <strong>0.2초 단일 루프</strong>로 동기화되어, 어떤 입력·출력도 충돌 없이 순서대로 처리됩니다.",
                "3D 라인 · 단일 CPU · HMI가 브리지의 <strong>단일 루프</strong>로 동기화되어, 입력·출력이 충돌 없이 순서대로 처리됩니다.")
sg = re.sub(r'<div class="fo">.*?</div>', fo("설정 주기 50 ms · 쓰기는 단일 큐로 직렬화"), sg, flags=re.S)
add(fix(sg), "신호 흐름: 센서 감지, PLC 입력, 래더 판단, 출력, 3D 구동을 브리지 주기마다 반복합니다. 예시는 측정기 1 출구입니다.")

# ---------- 08 merge why ----------
add(fix(V6[7]), "합류 제어 이유: 측정기 4대가 합류 벨트 1개를 공유하므로 동시 배출 시 충돌합니다. 철도 단선 통표처럼 공용 플래그 M2450 하나를 잡은 측정기만 진입하도록 설계했습니다.")

# ---------- 09 ladder + live monitor ----------
ld = V6[8]
ld = ld.replace("합류 제어 · <em>PLC 래더</em> 구현", "합류 제어 · <em>PLC 래더</em>와 실제 동작")
ld = ld.replace("GX WORKS2 LADDER · ROLE 1 (603 STEPS 중 합류부)", "GX WORKS2 LADDER · MAIN (합류부)")
ld = re.sub(r'<div class="card pad grow a" style="--d:3;display:flex;flex-direction:column;justify-content:space-between">.*?</svg>\s*<div style="display:flex;justify-content:space-between;align-items:center;font-size:13.5px;padding-top:8px;border-top:1px solid var\(--ln\)">.*?</div>\s*</div>',
            vid("plc_monitor", "GX Works2 모니터 + Factory I/O · 같은 신호", cls="grow fit", d=3),
            ld, count=1, flags=re.S)
ld = re.sub(r'<div class="fo">.*?</div>', fo("파란색 = ON · 측정기 2~4: M2413 / M2423 / M2433"), ld, flags=re.S)
add(fix(ld), "합류 제어 래더: 앞 장 순서도를 4개 렁으로 옮긴 실제 코드입니다. 오른쪽은 운전 중 GX Works2 모니터와 Factory I/O를 나란히 찍은 화면으로, 래더 비트가 켜지는 순간 벨트가 같이 움직입니다.")

# ---------- 10 data flow ----------
df = V6[9]
df = df.replace("1. PLC A (측정)", "1. PLC (측정)")
df = df.replace('<text x="997" y="384" font-size="16.5" font-weight="700" fill="#0B1F3A">조회용 뷰 14개</text>', '<text x="997" y="384" font-size="16.5" font-weight="700" fill="#0B1F3A">조회용 뷰</text>')
df = df.replace('<text x="1286" y="384" font-size="16.5" font-weight="700" fill="#14532D">대시보드 10개</text>', '<text x="1286" y="384" font-size="16.5" font-weight="700" fill="#14532D">관제 대시보드</text>')
df = df.replace('<text x="1286" y="432" font-size="12.5" fill="#15803D">알림 규칙 4종 (health ok)</text>', '<text x="1286" y="432" font-size="12.5" fill="#15803D">회차(run) 선택 · 10초 갱신</text>')
df = df.replace('<text x="274" y="132" font-size="12" font-weight="700" fill="#13325A">0.2s</text>', '')
df = re.sub(r'<div class="key a" style="--d:4">.*?</div>',
            '<div class="key a" style="--d:4">\n      <b>run 16</b>\n      <span>측정 · 판정 · 분류 · 레인 진입 · 팔레트 적재 이벤트 <strong>1,398건</strong> (event_log) · 적재 셀 <strong>413개 모두</strong> 측정 기록까지 연결</span>\n    </div>',
            df, count=1, flags=re.S)
df = re.sub(r'<div class="fo">.*?</div>', fo("검증 쿼리: docs/final/acceptance.sql · 결과 docs/final/run-16.txt"), df, flags=re.S)
add(fix(df), "데이터 흐름: 측정값과 판정, 분류, 적재 이벤트를 브리지가 셀 ID와 회차 번호로 묶어 outbox를 거쳐 공용 API로 보냅니다. run 16에서 1,398건이 기록됐고, 적재한 413셀 모두 측정 기록까지 이어집니다.")

# ---------- 11 run 16 summary ----------
add(f'''<section class="slide">
  {hd("03 운전 결과", "run 16 — <em>89분 연속 운전</em>, 검사 473 → 팔레트 104")}
  <div class="bd">
    <div class="row grow" style="gap:22px;align-items:stretch">
      {vid("line_overview", "run 16 운전 중 Factory I/O", d=1).replace('style="--d:1;"', 'style="--d:1;width:880px"')}
      <div class="col grow" style="gap:14px">
        <div class="card nv kpi a" style="--d:2;flex:1"><div class="v">473 <small>셀</small> → 104 <small>팔레트</small></div><div class="l">검사 → 출고 (12/7 · 89.2분)</div></div>
        <div class="row" style="gap:14px;flex:1">
          <div class="card kpi a" style="--d:3;flex:1"><div class="v">467</div><div class="l">분류 셀</div></div>
          <div class="card kpi a" style="--d:4;flex:1"><div class="v">413</div><div class="l">팔레트 적재 셀</div></div>
        </div>
        <div class="row" style="gap:14px;flex:1">
          <div class="card kpi a" style="--d:5;flex:1"><div class="v" style="color:var(--good)">100<small>%</small></div><div class="l">적재 셀 ID ↔ 측정 기록</div></div>
          <div class="card kpi a" style="--d:6;flex:1"><div class="v">17</div><div class="l">재측정 셀</div></div>
        </div>
      </div>
    </div>
    <div class="key a" style="--d:7"><b>중간보고 대비</b><span>12/1 <strong>1셀 적재</strong> → 12/7 <strong>3레인 · 팔레트 104개 출고</strong>, 측정부터 적재까지 같은 셀 ID로 DB 기록</span></div>
  </div>
  {fo("run 19 (21분 · 검사 114 · 팔레트 27)로 재현 확인")}
</section>''', "운전 결과 요약입니다. 12월 7일 run 16에서 89분 동안 알람 없이 473셀을 검사해 팔레트 104개를 출고했습니다. 중간보고 때 1셀 적재였던 것이 3레인 팔레트 출고까지 왔고, 적재한 413셀 모두 측정 기록까지 추적됩니다.")

# ---------- 12 testers ----------
rows = [("2A-T1", 113, "4.4", "3,653", "39.2"), ("2A-T2", 125, "3.2", "3,645", "38.2"), ("2A-T3", 112, "3.6", "3,642", "37.9"), ("2A-T4", 123, "0.8", "3,649", "36.7"), ("2A-RT (재측정)", 17, "0.0", "—", "—")]
trs = "".join(f'<tr><td><b>{a}</b></td><td class="num">{b}</td><td class="num">{c}</td><td class="num">{d}</td><td class="num">{e}</td></tr>' for a, b, c, d, e in rows)
add(f'''<section class="slide">
  {hd("03 운전 결과", "검사 — 측정기 4대가 <em>고르게 나눠</em> 측정")}
  <div class="bd">
    <div class="row grow" style="gap:22px;align-items:stretch">
      {vid("testers", "로봇 투입 → OCV · IR 측정", d=1).replace('style="--d:1;"', 'style="--d:1;width:820px"')}
      <div class="col grow" style="gap:14px">
        <div class="card a" style="--d:2;overflow:hidden"><table class="tb"><tr><th>측정기</th><th>검사 수</th><th>NG %</th><th>평균 OCV (mV)</th><th>평균 IR (mΩ)</th></tr>{trs}</table></div>
        <div class="card pad grow a" style="--d:3">
          <h4>측정기별 편향</h4>
          <ul class="b sm" style="margin-top:8px">
            <li>검사 수 <b>112 ~ 125</b> · 한 대에 몰리지 않음</li>
            <li>평균 OCV 차이 최대 <b>11 mV</b> · 평균 IR 차이 최대 <b>2.5 mΩ</b></li>
            <li>측정값 · 판정은 배출 시점에 셀 ID와 함께 DB 기록</li>
          </ul>
        </div>
      </div>
    </div>
  </div>
  {fo("run 16 · acceptance.sql '측정기별' 집계")}
</section>''', "검사입니다. run 16에서 측정기 네 대가 112~125셀씩 고르게 나눠 검사했고, 측정기별 평균 OCV 차이는 최대 11 mV, IR 차이는 최대 2.5 mΩ입니다. RT는 재측정 전용으로 17셀을 다시 측정했습니다.")

# ---------- 13 sorting ----------
add(f'''<section class="slide">
  {hd("03 운전 결과", "분류 — 비전이 <em>셀 ID</em>를 읽고 등급 레인으로")}
  <div class="bd">
    <div class="row grow" style="gap:22px;align-items:stretch">
      {vid("sorter", "빨간 상자 = 비전 ID 판독", speed="×1.5", d=1).replace('style="--d:1;"', 'style="--d:1;width:960px"')}
      <div class="col grow" style="gap:14px">
        <div class="card kpi a" style="--d:2;flex:1"><div class="v">467</div><div class="l">분류 셀 (run 16)</div></div>
        <div class="card kpi a" style="--d:3;flex:1"><div class="v" style="color:var(--good)">464</div><div class="l">판정 등급 = 분류 요청 레인</div></div>
        <div class="card kpi a" style="--d:4;flex:1"><div class="v" style="color:var(--ng)">3</div><div class="l">오류 · 재측정 합격 셀이 NG 레인으로</div></div>
      </div>
    </div>
    <div class="key warn a" style="--d:5"><b>확인된 문제</b><span>요청 오류 3건 = <strong>2A-RT 재측정 합격 셀</strong>이 NG 요청 · 적재 레인 불일치 <strong>9건</strong> (B 요청 7 · 요청 없음 1 · NG 요청 1이 C 팔레트)</span></div>
  </div>
  {fo("acceptance.sql 2 · 판정 등급과 분류 요청 레인 대조")}
</section>''', "분류입니다. 빨간 상자가 비전 판독 위치로, 셀 ID를 읽어 DB의 판정 등급대로 A·B·C 레인에 넣습니다. 467셀 중 464셀은 판정 등급과 분류 요청 레인이 일치했고, 틀린 3건은 모두 재측정에서 합격한 셀이 NG로 요청된 경우입니다. 또 B 레인 정체 때문에 9셀이 요청과 다른 C 팔레트에 적재됐습니다.")

# ---------- 14 rework + pack ----------
add(f'''<section class="slide">
  {hd("03 운전 결과", "재측정 · 포장 — 복귀 셀을 따라가 <em>4셀 팔레트</em>까지")}
  <div class="bd">
    <div class="row grow" style="gap:18px;align-items:stretch">
      <div class="col" style="flex:1;gap:14px">
        {vid("rt_birdseye", "재측정 RT (노란 상자)", speed="×2", cls="grow", d=1)}
        {vid("rework_track", "셀 추적 · 컨베이어 → 비전 → 포장 레인", speed="×2", cls="grow", d=2)}
      </div>
      <div class="col" style="flex:1;gap:14px">
        {vid("pack", "레인별 갠트리 · 4셀 적재 → 출고", speed="×2", cls="grow", d=3)}
        {strip([("104", "개", "출고 팔레트"), ("17", "셀", "재측정 셀"), ("6", "개", "등급 혼합 팔레트")], 4)}
      </div>
    </div>
  </div>
  {fo("혼합 팔레트 원인: B 레인 픽업 정체 (남은 문제 참고)")}
</section>''', "재측정과 포장입니다. 재측정 대상 셀은 RT에서 다시 측정한 뒤 본선으로 돌아가고, 아래 영상은 한 셀을 따라 비전 판독을 거쳐 포장 레인까지 가는 모습입니다. 레인마다 갠트리가 같은 등급 셀 네 개를 팔레트에 올려 출고합니다. 등급이 섞인 팔레트 6개가 나왔고, 원인은 B 레인 픽업 정체입니다.")

# ---------- 15 SCADA ----------
graf = [("graf_main", "회차 총괄"), ("graf_process", "공정 평면도"), ("graf_quality", "품질 · 설비"), ("graf_alarm", "알람")]
gimgs = "".join(f'<div class="media a" style="--d:{i + 3};flex:1"><img src="img/{f}.jpg" alt="{t}" style="object-fit:cover;object-position:top"><div class="media-cap"><i></i>{t}</div></div>' for i, (f, t) in enumerate(graf))
add(f'''<section class="slide">
  {hd("03 운전 결과", "SCADA — 팔레트가 나가면 <em>DB · 관제 화면</em>이 같이 움직임")}
  <div class="bd">
    {vid("grafana_live", "왼쪽 Factory I/O · 오른쪽 Grafana (노란 상자: 팔레트 출고 → 완료 Kit 95 → 96)", cls="grow", d=1)}
    <div class="row a" style="--d:2;gap:14px;height:190px">{gimgs}</div>
  </div>
  {fo("Grafana · 회차(run) 선택 · 10초 갱신 · 공용 PostgreSQL 조회")}
</section>''', "SCADA입니다. 왼쪽 라인에서 팔레트가 출고되면 DB에 적재 이벤트가 기록되고, 10초 안에 오른쪽 관제 화면의 완료 Kit 숫자가 95에서 96으로 올라갑니다. 아래는 회차 총괄, 공정 평면도, 품질·설비, 알람 화면입니다.")

# ---------- 16 HMI ----------
hm = V6[14].replace("03 진척 현황", "03 운전 결과").replace("HMI — <em>8장 작화 완료</em>, 실신호 연결 대기", "HMI — <em>8장 작화</em>, WinGP 실연결은 미검증")
hm = hm.replace('<b style="color:var(--nv)">현재 상태:</b> 위 4장은 작화 시안, PLC 미연동. 태그 연결 · WinGP 실접속 남음.',
                '<b style="color:var(--nv)">현재 상태:</b> 작화 완료 · 브리지 MC 3E 서버 준비 · 발표 PC WinGP 실접속은 확인 못 함.')
hm = re.sub(r'<div class="fo">.*?</div>', fo("GP-Pro EX · B100~B510 · 브리지 MC 3E :5010"), hm, flags=re.S)
add(fix(hm), "HMI입니다. GP-Pro EX로 운전 화면 8장을 작화했고 브리지 쪽 MC 3E 서버는 준비돼 있습니다. 발표 PC에서 WinGP로 실제 접속해 기동·정지하는 것은 확인하지 못했습니다.")

# ---------- 17 abnormal ----------
cases = [("센서 신호 안 들어옴", "타임아웃 알람, 구역 정지"), ("센서 계속 켜짐", "잔류 감지 알람, 투입 금지"), ("셀 걸림(잼)", "구역 정지, 상류 대기"),
         ("비상정지", "전 구역 정지 → 리셋 → 재기동"), ("레인 가득 참", "그 구간 투입 대기"), ("LOT 불량 반복", "LOT 보류, 공급 차단"),
         ("조립 설비 미준비", "세트 공급 대기"), ("통신 끊김", "전 구역 정지, 재연결 후 복구")]
ctr = "".join(f'<tr><td class="num">{i + 1}</td><td>{c}</td><td class="txt">{e}</td><td>{"<span class=\"pill ok\">알람 20 발생·해제</span>" if i == 7 else "<span class=\"verdict na\">미시험</span>"}</td></tr>' for i, (c, e) in enumerate(cases))
add(f'''<section class="slide">
  {hd("03 운전 결과", "비정상 상황 — <em>통신 끊김</em> 1건 시험, 7건 미시험")}
  <div class="bd">
    <div class="row grow" style="gap:22px;align-items:stretch">
      {vid("alarm", "run 17 · Factory I/O 연결 끊김 → 알람 배너 (빨간 상자)", cls="fit", d=1).replace('style="--d:1;"', 'style="--d:1;width:760px"')}
      <div class="card a" style="--d:2;flex:1;overflow:hidden"><table class="tb"><tr><th>No</th><th>상황</th><th>기대 동작</th><th>결과</th></tr>{ctr}</table></div>
    </div>
    <div class="key warn a" style="--d:3"><b>범위</b><span>run 17 알람 20 발생 22:47:20 → 해제 22:47:27 (run-17.txt) · 전 구역 정지·복구 동작은 기록 없음 · <strong>PLC 알람 워드(D2910~) 미구현</strong>으로 7건 미시험</span></div>
  </div>
  {fo("계획서 v0.18 비정상 8건 · DB alarm.raised / alarm.cleared")}
</section>''', "비정상 상황입니다. 계획서의 8건 중 통신 끊김 1건만 시험했습니다. Factory I/O 연결을 끊자 브리지 알람 20이 발생했고 7초 뒤 해제가 DB에 기록됐습니다. 전 구역 정지와 복구 동작은 따로 기록하지 못했습니다. PLC 쪽 알람 워드를 구현하지 못해 나머지 7건은 시험하지 못했습니다.")

# ---------- 18 criteria ----------
crit = [("세트 전압 편차 감소", "50% 이상", "15.1% (202.8 → 172.3 mV)", "13.9% (190.0 → 163.6 mV)", False),
        ("분류 오류", "0건", "3건 / 467셀", "1건 / 107셀", False),
        ("NG · 재측정 셀 유출", "0건", "NG 1 · 재측정 1", "재측정 1", False),
        ("셀 ID 추적 · 혼합 팔레트 0", "100% · 0개", "100% (413/413) · 혼합 6", "100% (102/102) · 혼합 1", False),
        ("비정상 8건", "8건 일치", "1건 시험 (run 17)", "—", False)]
crow = "".join(f'<tr><td><b>{a}</b></td><td>{b}</td><td class="verdict {"ok" if ok else "ng"}">{c}</td><td class="verdict {"ok" if ok else ("na" if d == "—" else "ng")}">{d}</td><td>{"<span class=\"pill ok\">달성</span>" if ok else "<span class=\"pill wip\">미달</span>"}</td></tr>' for a, b, c, d, ok in crit)
add(f'''<section class="slide">
  {hd("04 검증과 남은 과제", "검증 기준 대비 — ID 추적은 100%, <em>기준 5개는 모두 미달</em>")}
  <div class="bd">
    <div class="card a" style="--d:1;overflow:hidden"><table class="tb" style="font-size:16px">
      <tr><th>기준 (계획서 v0.18)</th><th>목표</th><th>run 16 · 89분 · 473셀</th><th>run 19 · 21분 · 114셀</th><th>판정</th></tr>{crow}
    </table></div>
    {strip([("0", "/ 5", "기준 달성"), ("6", "개", "등급 혼합 팔레트 (run 16)"), ("2", "개", "4셀 아닌 팔레트 (run 16)"), ("0", "건", "운전 중 알람 (run 16 · 19)")], 2)}
    <div class="key a" style="--d:3"><b>계산</b><span>공용 DB에서 <strong>같은 쿼리</strong>(acceptance.sql)로 두 회차 계산 · 편차는 같은 셀을 투입 순서 4개 묶음과 실제 팔레트 4개 묶음으로 비교</span></div>
  </div>
  {fo("docs/final/run-16.txt · run-19.txt")}
</section>''', "검증 기준 대비 결과입니다. 셀 ID 추적은 두 회차 모두 100%지만, 등급이 섞인 팔레트가 있어 기준 4도 미달입니다. 전압 편차 감소는 15.1%와 13.9%로 목표 50%에 못 미쳤고, 분류 오류와 재측정 셀 유출이 남았습니다. 두 회차 모두 같은 쿼리로 DB에서 계산했습니다.")

# ---------- 19 solved since midterm ----------
solved = [("재측정 복귀 셀이 검사기 배출 셀과 합류부에서 충돌", "복귀 셀과 배출 셀이 같은 합류 구간에 동시 진입", "합류부 대기 스토퍼", "ok", "해결"),
          ("포장 픽업 정체 · 팔레트가 차지 않음", "픽업 비전이 갠트리 안쪽에 있었음", "비전을 레인 벨트로 이동", "ok", "해결"),
          ("분류 · 적재가 DB에 남지 않음", "브리지에 레인 진입 · 팔레트 적재 이벤트 규칙 없음", "규칙 2개 추가", "ok", "해결"),
          ("재측정 셀이 DB에 다른 셀로 기록", "측정마다 새 셀 번호 생성", "처음 셀 ID 유지", "ok", "해결"),
          ("PLC 3대 · 시뮬레이터 3개 동시 운전", "시뮬레이터 3개를 A → B → C 순서로 띄워야 함", "단일 CPU 프로젝트로 통합", "ok", "해결")]
rws = ""
for i, (p, c, f, k, lab) in enumerate(solved):
    rws += f'''<div class="pcr-row a" style="--d:{i + 1}"><div class="pcr-cell pcr-p">{p}</div><div class="ba-arw">→</div><div class="pcr-cell pcr-c">{c}</div><div class="ba-arw">→</div><div class="pcr-cell pcr-f {k}"><span>{f}</span><span class="pill {k}">{lab}</span></div></div>'''
add(f'''<section class="slide">
  {hd("04 검증과 남은 과제", "중간보고 이후 해결 — <em>1셀 적재</em>에서 <em>3레인 연속 운전</em>까지")}
  <div class="bd">
    <div class="grow" style="display:flex;flex-direction:column;justify-content:center">
      <div class="pcr-row pcr-head"><div>증상</div><div></div><div>원인</div><div></div><div>조치</div></div>
      {rws}
    </div>
  </div>
  {fo("12/1 중간보고 → 12/7 run 16")}
</section>''', "중간보고 이후 해결한 문제입니다. 재측정 복귀 셀 충돌은 대기 스토퍼로, 포장 픽업 정체는 비전을 레인 벨트로 옮겨 해결했고, 분류와 적재 이벤트 규칙을 추가해 DB 추적이 가능해졌습니다. PLC 세 개는 단일 CPU 프로젝트로 합쳤습니다.")

# ---------- 20 remaining problems ----------
rem = [("B 레인 픽업 정체 → 혼합 팔레트 6 · 적재 레인 불일치 9", "픽업 센서가 비었을 때 1 (active-low) · 셀이 붙어 오면 센서가 계속 막혀 픽업 신호(상승 에지)가 안 나옴", "두 번째 센서 또는 타이머", "wip", "미해결"),
       ("재측정 합격 셀이 NG 레인으로", "run 16 3건 · run 19 1건 · 모두 2A-RT 합격 판정 셀", "재측정 결과 → 분류 요청 경로 추적", "wip", "원인 미확인"),
       ("세트 전압 편차 감소 15%", "목표 50% · run 16에 혼합 팔레트 6개 포함", "등급 폭 재검토 · 혼합 해소 후 재측정", "part", "미달"),
       ("PLC 알람 · HMI 연동", "알람은 브리지 통신 알람만 · PLC 알람 워드 미구현 · WinGP 실접속 미확인", "알람 워드 구현 후 비정상 7건 시험", "part", "미완")]
rws = ""
for i, (p, c, f, k, lab) in enumerate(rem):
    rws += f'''<div class="pcr-row a" style="--d:{i + 1}"><div class="pcr-cell pcr-p">{p}</div><div class="ba-arw">→</div><div class="pcr-cell pcr-c">{c}</div><div class="ba-arw">→</div><div class="pcr-cell pcr-f {k}"><span>{f}</span><span class="pill {k}">{lab}</span></div></div>'''
add(f'''<section class="slide">
  {hd("04 검증과 남은 과제", "남은 문제 — <em>원인</em>과 다음 조치")}
  <div class="bd">
    <div class="grow" style="display:flex;flex-direction:column;justify-content:center">
      <div class="pcr-row pcr-head"><div>증상</div><div></div><div>원인 · 근거</div><div></div><div>다음 조치</div></div>
      {rws}
    </div>
    <div class="key warn a" style="--d:5"><b>시도</b><span>픽업 조건을 에지 → 레벨로 바꾼 패치는 <strong>모든 레인을 멈추게 해서 되돌림</strong> · 센서가 비었을 때 켜지는 구조라 레벨 조건은 항상 참</span></div>
  </div>
  {fo("근거: run 16 · run 19 acceptance 결과, 12/7 래더 시험")}
</section>''', "남은 문제입니다. 가장 큰 것은 B 레인 픽업 정체입니다. 픽업 센서가 비었을 때 켜지는 방식이라 셀이 붙어 들어오면 픽업 신호가 나오지 않습니다. 레벨 조건으로 바꾼 패치는 모든 레인을 멈추게 해서 되돌렸고, 두 번째 센서나 타이머가 필요합니다. 재측정 합격 셀이 NG로 가는 문제는 원인을 아직 찾지 못했습니다.")

# ---------- 21 summary ----------
sm = V6[18]
sm = sm.replace("정리 — 연결·기록은 <em>구현</em>, 남은 것은 <em>실행 확인</em>", "정리 — 라인과 추적은 <em>동작</em>, 품질 기준은 <em>미달</em>")
sm = re.sub(r'<ul class="b g".*?</ul>', '''<ul class="b g" style="font-size:18.5px;line-height:1.95;margin-top:6px">
          <li>89분 연속 운전 <span class="mut" style="font-size:14px">(run 16 · 알람 0)</span></li>
          <li>검사 473 → 팔레트 104 <span class="mut" style="font-size:14px">(3레인)</span></li>
          <li>적재 셀 ID 추적 <span class="mut" style="font-size:14px">(100% · 413/413)</span></li>
          <li>DB 이벤트 기록 <span class="mut" style="font-size:14px">(1,398건)</span></li>
          <li>통신 끊김 알람 발생·해제 <span class="mut" style="font-size:14px">(run 17)</span></li>
        </ul>''', sm, count=1, flags=re.S)
sm = sm.replace('<div><div class="k">VERIFIED</div><h3 style="font-size:24px;color:var(--good);margin-top:2px">확인 완료</h3></div>', '<div><div class="k">VERIFIED</div><h3 style="font-size:24px;color:var(--good);margin-top:2px">확인한 것</h3></div>')
sm = sm.replace("실제 GX · Factory I/O에서 확인", "공용 DB acceptance 쿼리로 확인")
sm = sm.replace('<div><div class="k">BUILT</div><h3 style="font-size:24px;color:var(--warn);margin-top:2px">구현 · 실행 전</h3></div>', '<div><div class="k">MISSED</div><h3 style="font-size:24px;color:var(--warn);margin-top:2px">미달 · 미완</h3></div>')
sm = sm.replace('<span class="pill part">12/6</span>', '<span class="pill part">미달 5/5</span>')
sm = re.sub(r'<ul class="b a-st".*?</ul>', '''<ul class="b a-st" style="font-size:18.5px;line-height:1.95;margin-top:6px">
          <li>세트 전압 편차 감소 15% <span class="mut" style="font-size:14px">(목표 50%)</span></li>
          <li>분류 오류 3 · 유출 2 · 혼합 팔레트 6 <span class="mut" style="font-size:14px">(목표 0)</span></li>
          <li>비정상 8건 중 1건 시험</li>
          <li>HMI WinGP 실접속 미확인</li>
        </ul>''', sm, count=1, flags=re.S)
sm = sm.replace("코드 · 자동 시험까지 · 라인 PC 실행 전", "run 16 · 19 같은 결과")
sm = sm.replace('<div><div class="k">NEXT</div><h3 style="font-size:24px;color:var(--ac);margin-top:2px">12/6 ~ 12/8</h3></div>', '<div><div class="k">NEXT</div><h3 style="font-size:24px;color:var(--ac);margin-top:2px">다음 조치</h3></div>')
sm = sm.replace('<span class="pill info">Target</span>', '<span class="pill info">Next</span>')
sm = re.sub(r'<ul class="b sk".*?</ul>', '''<ul class="b sk" style="font-size:18.5px;line-height:1.95;margin-top:6px">
          <li>B 레인 픽업 조건 보완 (센서 · 타이머)</li>
          <li>재측정 결과 → 분류 요청 경로 수정</li>
          <li>등급 폭 재검토 후 편차 재측정</li>
          <li>PLC 알람 워드 · 비정상 7건 · WinGP</li>
        </ul>''', sm, count=1, flags=re.S)
sm = sm.replace("12/8 최종 발표", "같은 acceptance 쿼리로 재검증")
sm = re.sub(r'<div class="key a" style="--d:4;padding:20px 28px;font-size:19px">.*?</div>',
            '<div class="key a" style="--d:4;padding:20px 28px;font-size:19px">\n      <b>한 줄 요약</b>\n      <span>가상 라인이 <strong>89분 동안 알람 없이</strong> 셀을 팔레트까지 보냈고, 적재한 셀은 모두 DB로 추적합니다. 다음은 <strong>품질 기준</strong>입니다.</span>\n    </div>',
            sm, count=1, flags=re.S)
sm = re.sub(r'<div class="fo">.*?</div>', f'<div class="fo"><span>{FOOT}</span><b>감사합니다 · Q &amp; A</b></div>', sm, flags=re.S)
add(fix(sm), "정리하면, 가상 라인이 89분 동안 알람 없이 셀을 팔레트까지 보냈고 적재한 셀은 모두 DB에서 측정 기록까지 추적합니다. 검증 기준 다섯 개는 모두 미달이며, 다음 조치는 B 레인 픽업 보완, 재측정 결과 반영 경로 수정, 비정상 시험입니다. 감사합니다.")

# ---------- tail: notes, slide count, video play/pause ----------
import json
tail = re.sub(r"const NOTES = \[.*?\];", "const NOTES = " + json.dumps(NOTES, ensure_ascii=False, indent=2) + ";", tail, count=1, flags=re.S)
tail = tail.replace('<span id="hud-pg">1 / 18</span>', f'<span id="hud-pg">1 / {len(S)}</span>')
tail = tail.replace("    s.classList.add('on');\n    animateCounts(s);",
                    "    s.classList.add('on');\n    document.querySelectorAll('#stage video').forEach(v => { if (!s.contains(v)) v.pause(); });\n    s.querySelectorAll('video').forEach(v => { v.currentTime = 0; v.play().catch(() => {}); });\n    animateCounts(s);")
assert "v.play()" in tail

html = head + "\n\n" + "\n\n".join(S) + "\n\n</div>\n\n" + tail
OUT.write_text(html, encoding="utf-8")
print(OUT, len(S), "slides")
leftover = [w for w in ("중간보고 (12/6", "603스텝", "PLC 3대", "MC5", "1,094") if w in html]
print("leftover:", leftover)
