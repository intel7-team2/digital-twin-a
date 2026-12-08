"""Render 1280x720 card PNGs (title, HMI, DB, results, issues) from HTML with headless Edge.

py -3 -X utf8 cards.py r16.json
"""
import json, os, pathlib, subprocess, sys

HERE = pathlib.Path(__file__).parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
ASSETS = HERE.parents[1] / "assets"
HMI = pathlib.Path(os.environ.get("CELLECT_HMI", HERE.parents[1] / "hmi" / "gp-pro-ex" / "2A-HMI-gray"))

BASE = """<!doctype html><meta charset="utf-8"><style>
*{margin:0;box-sizing:border-box}
html,body{width:1280px;height:720px;overflow:hidden}
body{font-family:'Malgun Gothic','Noto Sans KR',sans-serif;background:#0b1220;color:#e5e7eb;
     background-image:radial-gradient(circle at 85% 10%,#1e3a8a55,transparent 45%),radial-gradient(circle at 0% 100%,#0f766e33,transparent 40%)}
.wrap{padding:72px 88px;height:100%;display:flex;flex-direction:column}
.kick{color:#60a5fa;font-size:20px;font-weight:700;letter-spacing:.08em}
h1{font-size:58px;font-weight:800;line-height:1.15;margin-top:18px;color:#f8fafc}
h2{font-size:34px;font-weight:700;color:#f8fafc}
.sub{font-size:24px;color:#94a3b8;margin-top:18px}
.chips{display:flex;gap:12px;flex-wrap:wrap;margin-top:auto}
.chip{border:1px solid #334155;background:#111a2e;border-radius:999px;padding:9px 18px;font-size:19px;color:#cbd5e1}
.flow{display:flex;align-items:center;gap:10px;margin-top:40px;font-size:21px;color:#cbd5e1}
.flow b{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:10px 14px;color:#f1f5f9;font-weight:700}
.flow i{color:#475569;font-style:normal}
.kpi{background:#111a2e;border:1px solid #1f2a44;border-radius:16px;padding:20px 22px}
.kpi .v{font-size:44px;font-weight:800;color:#f8fafc;line-height:1}
.kpi .l{font-size:18px;color:#94a3b8;margin-top:10px}
.kpi.ok .v{color:#34d399}
</style>"""


TEAM = [  # (name, role, lead) — plan v0.16 팀 구성, deck 역할
    ("최예현", "브리지 · 공용 DB·API · 프로젝트 관리", True),
    ("박해준", "PLC ① 투입 · 측정 · 합류", False),
    ("김동혁", "PLC ② 분류 · 재측정", False),
    ("이순필", "PLC ③ 포장", False),
    ("정연우", "HMI 작화 · SCADA (Grafana)", False),
]


def title():
    """Opening card in the MANUX demo layout: course line, logos, project / topic / team, member cards."""
    logo = (ASSETS / "cellect-wordmark-white.svg").as_uri()
    inst = (ASSETS / "institution-logo.png").as_uri()
    members = "".join(
        f'<div class="m{" lead" if lead else ""}"><b>{n}{"<i>팀장</i>" if lead else ""}</b><span>{r}</span></div>'
        for n, r, lead in TEAM)
    return BASE + f"""<style>
.t{{padding:84px 80px 0;height:100%;display:flex;flex-direction:column;position:relative}}
.course{{color:#5eead4;font-size:15px;font-weight:700}}
.inst{{position:absolute;right:80px;top:76px;background:#fff;border-radius:8px;padding:8px 12px}} .inst img{{height:34px;display:block}}
.brand{{display:flex;align-items:center;gap:22px;margin-top:40px}} .brand img{{height:58px}}
.brand span{{font-size:20px;color:#94a3b8;border-left:1px solid #334155;padding-left:20px}}
.tag{{font-size:27px;color:#e2e8f0;margin-top:30px}} .tag em{{font-style:normal;color:#5eead4}}
.kv{{display:grid;grid-template-columns:110px 1fr;row-gap:18px;margin-top:34px;font-size:19px;align-items:start}}
.kv dt{{color:#5eead4;font-weight:700}} .kv dd{{color:#e2e8f0;margin:0}}
.ms{{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}}
.m{{background:#111a2e;border:1px solid #1f2a44;border-radius:10px;padding:12px 14px;min-height:84px}}
.m.lead{{border-color:#2dd4bf}} .m b{{display:flex;align-items:center;gap:8px;font-size:19px;color:#f8fafc}}
.m b i{{font-style:normal;font-size:12px;background:#2dd4bf;color:#0b1220;border-radius:999px;padding:1px 8px}}
.m span{{display:block;font-size:13.5px;color:#94a3b8;margin-top:6px;line-height:1.4}}
.foot{{position:absolute;left:0;right:0;bottom:40px;text-align:center;font-size:21px;font-weight:700;color:#f1f5f9}}
</style><div class="t">
<div class="course">인텔 7기 [AI 융합 DX 마스터클래스] · 디지털 트윈 프로젝트</div>
<div class="inst"><img src="{inst}"></div>
<div class="brand"><img src="{logo}"><span>Cell + Select</span></div>
<div class="tag">배터리 셀을 측정하고, 등급대로 골라, 4셀씩 담는 <em>가상 공정 라인</em></div>
<dl class="kv">
<dt>프로젝트명</dt><dd>Cellect · 디지털 트윈 2A (배터리 셀 전공정)</dd>
<dt>주제</dt><dd>Factory I/O 가상 라인 · Q03UDE PLC · Python 브리지 · 클라우드 DB · SCADA · HMI</dd>
<dt>팀명</dt><dd>2A · Team Cellect</dd>
<dt>팀원</dt><dd class="ms">{members}</dd>
</dl>
<div class="foot">시연 영상 · 2026-12-07 시뮬레이션 run 16 (89분 연속 운전)</div>
</div>"""


def hmi():
    p = lambda n: (HMI / f"{n}.png").as_uri()
    return BASE + f"""<div class="wrap" style="padding:56px 72px">
<div class="kick">8 · HMI</div><h2 style="margin-top:10px">GP-Pro EX 운전 화면 · 8화면 작화</h2>
<div style="display:flex;gap:22px;margin-top:26px;align-items:flex-start">
<img src="{p('B100')}" style="width:720px;border-radius:10px;border:1px solid #334155">
<div style="display:flex;flex-direction:column;gap:16px">
<img src="{p('B200')}" style="width:330px;border-radius:8px;border:1px solid #334155">
<img src="{p('B400')}" style="width:330px;border-radius:8px;border:1px solid #334155"></div></div>
<div class="sub" style="margin-top:20px;font-size:21px">메인 운전 · 설비 · 검사·분류 · 포장·인계 · 알람 &nbsp;|&nbsp; <span style="color:#fbbf24">WinGP 실연결 미검증</span></div>
</div>"""


def db(r):
    """Shared cloud DB: 2A → C → 2B on one PostgreSQL, with the 2A control/monitor paths around it."""
    return BASE + f"""<style>
.stage{{position:relative;height:560px;margin-top:18px}}
.n{{position:absolute;border-radius:14px;padding:12px 16px;background:#111a2e;border:1px solid #1f2a44}}
.n b{{display:block;font-size:20px;color:#f8fafc}} .n span:not(.tag){{display:block;font-size:15px;color:#94a3b8;margin-top:4px;line-height:1.35}}
.n.me{{border:2px solid #3b82f6;background:#10204a}} .n.cloud{{border:2px solid #34d399;background:#0d2a24}}
.n.dim{{border-style:dashed}}
.tag{{display:inline-block;font-size:13px;font-weight:700;padding:2px 8px;border-radius:999px;margin-bottom:6px}}
.t2a{{background:#3b82f6;color:#fff}} .tc{{background:#f59e0b;color:#0b1220}} .t2b{{background:#a78bfa;color:#0b1220}} .tcl{{background:#34d399;color:#0b1220}}
svg{{position:absolute;inset:0;overflow:visible}}
.lab{{position:absolute;font-size:14px;color:#cbd5e1;background:#0b1220;padding:1px 6px;border-radius:6px}}
</style>
<div class="wrap" style="padding:44px 64px">
<div class="kick">10 · 공용 DB · 클라우드 운영</div>
<h2 style="margin-top:8px">전공정 2A → C → 후공정 2B, 셀 ID 하나로 클라우드 DB 한 곳에 기록</h2>
<div class="stage">
<svg viewBox="0 0 1152 560">
 <defs><marker id="a" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#64748b"/></marker>
 <marker id="g" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#34d399"/></marker></defs>
 <line x1="330" y1="50" x2="414" y2="50" stroke="#64748b" stroke-width="3" marker-end="url(#a)"/>
 <line x1="738" y1="50" x2="822" y2="50" stroke="#64748b" stroke-width="3" marker-end="url(#a)"/>
 <path d="M200,104 L200,150 L452,196" stroke="#34d399" stroke-width="4" fill="none" marker-end="url(#g)"/>
 <line x1="578" y1="104" x2="578" y2="186" stroke="#64748b" stroke-width="3" stroke-dasharray="7 6" marker-end="url(#a)"/>
 <path d="M986,104 L986,150 L706,196" stroke="#64748b" stroke-width="3" stroke-dasharray="7 6" fill="none" marker-end="url(#a)"/>
 <line x1="60" y1="106" x2="60" y2="404" stroke="#3b82f6" stroke-width="3" stroke-dasharray="3 7"/>
 <line x1="540" y1="318" x2="566" y2="402" stroke="#34d399" stroke-width="4" marker-end="url(#g)"/>
 <line x1="690" y1="318" x2="900" y2="402" stroke="#34d399" stroke-width="4" marker-end="url(#g)"/>
</svg>
<div class="n me" style="left:10px;top:0;width:320px"><span class="tag t2a">2A · 우리 공정</span><b>셀 검사 · 등급 분류 · 포장</b><span>OCV·IR 검사 → ID 판독 → A/B/C → 4셀 팔레트</span></div>
<div class="n" style="left:418px;top:0;width:320px"><span class="tag tc">C</span><b>팩 조립</b><span>등급별 팔레트를 받아 팩으로 조립·검사</span></div>
<div class="n dim" style="left:826px;top:0;width:320px"><span class="tag t2b">2B · 후공정</span><b>에이징 · 특성검사 · 출하</b><span>같은 셀·팩 ID로 이력 조회</span></div>
<div class="lab" style="left:334px;top:58px">팔레트 인계</div>
<div class="lab" style="left:752px;top:58px">팩 인계</div>
<div class="lab" style="left:214px;top:118px;color:#34d399">브리지 → API · run {r['run']} 이벤트 {r['events']}건</div>
<div class="lab" style="left:592px;top:132px">팩·슬롯 기록</div>
<div class="lab" style="left:1000px;top:118px">이력 조회</div>
<div class="n cloud" style="left:396px;top:192px;width:364px;text-align:center"><span class="tag tcl">Oracle Cloud · 오사카 VM · 상시 운영</span>
<b style="font-size:24px">PostgreSQL 16 &nbsp;+&nbsp; FastAPI</b><span>HTTPS + API 키로만 쓰기 · 각 공정은 자기 테이블만 쓰고 나머지는 읽기</span></div>
<div class="n me" style="left:10px;top:408px;width:330px"><span class="tag t2a">2A 현장 제어</span><b>HMI ↔ PLC ↔ Factory I/O</b><span>운전·정지는 PLC로 직접, DB를 거치지 않음 → DB가 멈춰도 라인은 돌아감</span></div>
<div class="n" style="left:411px;top:408px;width:330px"><span class="tag tcl">SCADA</span><b>Grafana 관제</b><span>읽기 전용 계정 · SSH 터널 · 10초 갱신 (영상 6·7)</span></div>
<div class="n" style="left:812px;top:408px;width:330px"><span class="tag tcl">MES</span><b>셀 이력 조회</b><span>셀 ID 하나로 검사 → 분기 → 팔레트 칸까지</span></div>
</div></div>"""


def results(r):
    flow = lambda v, l, c="#f8fafc": f'<div class="kpi" style="flex:1"><div class="v" style="color:{c}">{v}</div><div class="l">{l}</div></div>'
    arrow = '<div style="align-self:center;color:#475569;font-size:28px">→</div>'
    short = {"cell.test_end": "검사 결과", "cell.sorted": "레인 분기", "cell.packed": "팔레트 칸 적재",
             "cell.pick_missed": "픽업 실패", "hmi.command": "HMI 정지"}
    ev = "".join(f'<tr><td class="e">{a}</td><td class="w">{short[a]}</td><td class="c">{b}</td></tr>' for a, b, _ in r["ev"])
    return BASE + f"""<style>
table{{width:100%;border-collapse:collapse;font-size:19px}}
td{{padding:8px 10px;border-bottom:1px solid #1f2a44}}
.e{{font-family:Consolas,monospace;color:#93c5fd}} .c{{color:#f8fafc;font-weight:800;text-align:right}} .w{{color:#cbd5e1}}
.tl{{font-size:19px;color:#cbd5e1;line-height:2}} .tl i{{font-style:normal;color:#64748b;font-family:Consolas,monospace;margin-right:12px}} .tl b{{color:#f8fafc}}
.cap{{font-size:17px;color:#94a3b8;margin-bottom:8px}}
</style><div class="wrap" style="padding:52px 72px">
<div class="kick">결과 · run {r['run']} · 89.2분 연속 운전 · 알람 0</div>
<div style="display:flex;gap:12px;margin-top:22px">
{flow(r['tested'], '검사')}{arrow}{flow(r['sorted'], '분기')}{arrow}{flow(r['packed'], '적재')}{arrow}{flow(r['pallets'], '팔레트')}{arrow}{flow(r['traced'], 'ID 추적', '#34d399')}
</div>
<div style="display:flex;gap:40px;margin-top:34px">
<div style="flex:1.1"><div class="cap">DB 이벤트 {r['events']}건</div><table>{ev}</table></div>
<div style="flex:1"><div class="cap">셀 하나의 이력 · R0016-001170</div>
<div class="tl"><i>21:57:37</i>검사 → <b>재검</b><br><i>21:58:51</i>재측정 → <b>C 등급</b><br>
<i>22:01:57</i>비전 → <b>C 레인</b><br><i>22:02:35</i><b>C-26 · 4번 칸</b></div></div>
</div></div>"""


def issues(r):
    """Same verdicts as the deck's 검증 결과 / NEXT slides: 5 criteria, 달성 2 · 조정 2 · 미달 1."""
    col = {"달성": "#34d399", "조정": "#fbbf24", "미달": "#f87171"}
    row = lambda st, no, item, val, note: f"""<tr><td><span class="st" style="background:{col[st]}">{st}</span></td>
<td class="no">{no}</td><td class="it">{item}</td><td class="v">{val}</td><td class="n">{note}</td></tr>"""
    return BASE + f"""<style>
table{{width:100%;border-collapse:collapse;margin-top:22px}}
td{{padding:15px 12px;border-bottom:1px solid #1f2a44;font-size:21px;vertical-align:middle}}
.st{{font-size:15px;font-weight:800;color:#0b1220;padding:4px 12px;border-radius:999px}}
.no{{color:#64748b;font-weight:800;width:30px}} .it{{color:#f8fafc;font-weight:700}} .v{{color:#fde68a;font-weight:800;font-size:23px}} .n{{color:#94a3b8;font-size:17px}}
.next{{margin-top:auto;display:flex;gap:10px;align-items:center;font-size:17px;color:#cbd5e1}}
.next b{{color:#60a5fa;letter-spacing:.06em;margin-right:6px}} .next span{{background:#111a2e;border:1px solid #1f2a44;border-radius:999px;padding:6px 14px}}
</style><div class="wrap" style="padding:52px 72px">
<div class="kick">검증 · 기준 5개 · 달성 2 · 조정 2 · 미달 1</div>
<table>
{row("조정", "①", "세트 전압 편차 50%↓", "−15% → −69%", "전압 3구간으로 다시 묶으면 통과")}
{row("달성", "②", "분류 오류 0", "467 / 467", "")}
{row("조정", "③", "NG·재측정 유출", "3셀 모두 찾음", "셀 ID로 팔레트 위치 확인 · run 16 · 19")}
{row("달성", "④", "셀 ID 추적 100%", "413 / 413", "")}
{row("미달", "⑤", "비정상 시나리오 8건", "1건 시험", "통신 끊김")}
</table>
<div class="next"><b>NEXT</b><span>B 레인 픽업 보완</span><span>C 레인 ID · 판정 확인</span><span>전압 3구간 Kit</span><span>알람 7건</span></div>
</div>"""


def render(name, html):
    f = HERE / f"{name}.html"; f.write_text(html, encoding="utf-8")
    out = HERE / f"{name}.png"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    "--window-size=1280,720", f"--screenshot={out}", f.as_uri()], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(out)


if __name__ == "__main__":
    r = json.loads(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "r16.json").read_text(encoding="utf-8"))
    render("title", title()); render("hmi", hmi()); render("db", db(r))
    render("results", results(r)); render("issues", issues(r))
